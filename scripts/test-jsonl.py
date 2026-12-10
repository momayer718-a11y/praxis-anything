#!/usr/bin/env python3
"""Black-box JSONL preview checks; stdlib only, no business data or network."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--binary', type=Path, default=Path('target/release/fastsh'))
    ap.add_argument('--output', type=Path, default=Path('jsonl-results.json'))
    ap.add_argument('--repeats', type=int, default=15)
    args = ap.parse_args()
    if args.repeats < 1:
        ap.error('repeats must be positive')
    binary = args.binary.resolve(strict=True)
    report = {'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
              'platform': platform.platform(), 'python': sys.version,
              'tests': [], 'benchmarks': [],
              'scope': 'CLI correctness and fresh-process benchmark, not Agent quality or end-to-end acceleration.'}
    env = dict(os.environ, FASTSH_NO_METRICS='1', FASTSH_QUIET='1')
    with tempfile.TemporaryDirectory(prefix='fastsh-jsonl-check-') as temp:
        root = Path(temp)
        def run(cmd):
            return subprocess.run([str(binary), 'run', cmd, '--quiet', '--cwd', str(root)],
                                  env=env, capture_output=True, timeout=20)
        def check(name, fn):
            try:
                fn()
                report['tests'].append({'name': name, 'passed': True})
            except Exception as exc:
                report['tests'].append({'name': name, 'passed': False, 'error': str(exc)})
        def expect(cmd, output=None, error=False):
            p = run(cmd)
            assert (p.returncode != 0) == error, (p.returncode, p.stdout, p.stderr)
            if output is not None:
                assert p.stdout == output, (p.stdout, output, p.stderr)
            return p
        (root / 'rows.jsonl').write_text('{"id":1,"text":"中文"}\n{"id":2,"text":"b"}\n', encoding='utf-8')
        (root / 'empty.jsonl').write_bytes(b'')
        (root / 'crlf.jsonl').write_bytes(b'1\r\n2')
        (root / 'bad.jsonl').write_bytes(b'1\n{bad}\n')
        (root / 'blank.jsonl').write_bytes(b'1\n\n')
        (root / 'utf8.jsonl').write_bytes(b'"\xff"\n')
        (root / 'dupes.jsonl').write_bytes(b'{"b":2,"a":1}\n{"a":1,"b":2}\nnull\nnull\n')
        check('validate_summary', lambda: expect('jsonl validate rows.jsonl', b'{"valid":true,"records":2}\n'))
        check('select_pointer', lambda: expect('jsonl select --pointer /id rows.jsonl', b'1\n2\n'))
        check('select_missing', lambda: expect('jsonl select --pointer /missing rows.jsonl', error=True))
        check('line_limit', lambda: expect('jsonl count --max-line-bytes 4 rows.jsonl', error=True))
        check('unique_limit', lambda: expect('jsonl unique --max-unique 1 rows.jsonl', error=True))
        check('describe_json', lambda: json.loads(expect('jsonl describe').stdout))
        check('count_file', lambda: expect('jsonl count rows.jsonl', b'2\n'))
        check('count_empty', lambda: expect('jsonl count empty.jsonl', b'0\n'))
        check('crlf_no_final_lf', lambda: expect('jsonl count crlf.jsonl', b'2\n'))
        check('stdin_pipeline', lambda: expect('cat rows.jsonl | jsonl count', b'2\n'))
        check('invalid_json', lambda: expect('jsonl validate bad.jsonl', error=True))
        check('blank_line', lambda: expect('jsonl validate blank.jsonl', error=True))
        check('invalid_utf8', lambda: expect('jsonl validate utf8.jsonl', error=True))
        check('missing_file', lambda: expect('jsonl count absent.jsonl', error=True))
        check('unknown_operation', lambda: expect('jsonl unknown rows.jsonl', error=True))
        check('unknown_flag', lambda: expect('jsonl count --unknown rows.jsonl', error=True))
        (root / 'numbers.jsonl').write_bytes(b'1\n1.0\n1e0\n9007199254740993.0\n9007199254740992.0\n')
        check('numeric_lexeme_preservation', lambda: expect('jsonl unique numbers.jsonl', (root / 'numbers.jsonl').read_bytes()))
        (root / 'strings.jsonl').write_bytes(b'"a"\n"\\u0061"\n{"a":1,"\\u0061":2}\n{"a":2}\n')
        check('decoded_strings_and_duplicate_keys', lambda: expect('jsonl unique strings.jsonl', b'"a"\n{"a":1,"\\u0061":2}\n'))
        check('stable_object_unique', lambda: expect('jsonl unique dupes.jsonl', b'{"b":2,"a":1}\nnull\n'))
        # Exercise the unchanged MCP transport and selected-builtin opt-out as well.
        spec = importlib.util.spec_from_file_location('macos_checks', Path(__file__).with_name('test-macos.py'))
        support = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(support)
        client = support.MCP(binary, root)
        try:
            check('mcp_jsonl_count', lambda: support.success(client.run('jsonl count rows.jsonl'), '2'))
            check('mcp_jsonl_batch', lambda: support.success(client.tool('run_batch', cmds=['jsonl count rows.jsonl', 'jsonl validate rows.jsonl'], max_concurrency=2), 'records'))
            def blocked():
                result = client.run('jsonl count ../outside.jsonl')
                assert result.get('isError'), support.text(result)
            check('mcp_root_reject', blocked)
        finally:
            client.close()
        def optout():
            p = subprocess.run([str(binary), 'run', 'jsonl describe', '--quiet', '--cwd', str(root)],
                               env=dict(env, FASTSH_NO_BUILTIN='jsonl', PATH=''), capture_output=True, timeout=20)
            assert p.returncode != 0, p.stdout
        check('builtin_optout', optout)
        # Equivalent count baseline parses every JSON record, rather than comparing to wc.
        n = 20000
        (root / 'bench.jsonl').write_text(''.join(json.dumps({'id': i, 'text': 'sample'})+'\n' for i in range(n)), encoding='utf-8')
        source = "import json,sys; f=open(sys.argv[1],encoding='utf-8'); n=0\nfor line in f:\n json.loads(line); n+=1\nprint(n)"
        def baseline():
            p = subprocess.run([sys.executable, '-c', source, str(root/'bench.jsonl')], capture_output=True, timeout=20)
            assert p.returncode == 0 and p.stdout == f'{n}\n'.encode(), (p.stdout,p.stderr)
        def fast():
            expect('jsonl count bench.jsonl', f'{n}\n'.encode())
        try:
            baseline(); fast()
            samples = {'python': [], 'fastsh': []}
            arms = [('python', baseline), ('fastsh', fast)]
            for i in range(args.repeats):
                for name, fn in (arms if i % 2 == 0 else arms[::-1]):
                    start = time.perf_counter_ns(); fn()
                    samples[name].append((time.perf_counter_ns()-start)/1e6)
            medians = {k: statistics.median(v) for k,v in samples.items()}
            report['benchmarks'].append({'name':'strict_parse_count_20000_fresh_process', 'samples_ms':samples,
                                        'median_ms':medians, 'speedup':medians['python']/medians['fastsh'],
                                        'note':'Both fresh processes; warm filesystem; differing parsers; not a persistent-Python comparison. Fixtures contain objects only.'})
        except Exception as exc:
            report['tests'].append({'name':'benchmark_correctness','passed':False,'error':str(exc)})
    report['passed'] = sum(x['passed'] for x in report['tests'])
    report['failed'] = len(report['tests'])-report['passed']
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return bool(report['failed'])

if __name__ == '__main__':
    raise SystemExit(main())
