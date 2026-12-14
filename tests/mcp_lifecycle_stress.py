#!/usr/bin/env python3
"""Bounded concurrent stdio lifecycle acceptance against a packaged binary."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from mcp_stdio import MCP, exact_stream, exited


PEERS = 4
ROUNDS = 12


def call(client, name, **arguments):
    result = client.result('tools/call', {'name': name, 'arguments': arguments})
    assert result.get('isError') is not True, result
    (content,) = result['content']
    assert content['type'] == 'text', content
    return json.loads(content['text'])


def descriptors(pid):
    # Only inspect our own spawned server, using lsof's machine-readable fields.
    output = subprocess.run(['/usr/sbin/lsof', '-nP', '-a', '-p', str(pid), '-Fpf'],
                            capture_output=True, text=True, check=True, timeout=5).stdout
    lines = output.splitlines()
    assert [line for line in lines if line.startswith('p')] == [f'p{pid}'], lines
    numbers = {int(line[1:]) for line in lines if re.fullmatch(r'f[0-9]+', line)}
    assert {0, 1, 2} <= numbers, lines
    return numbers


def recycle_session(client, marker):
    session = call(client, 'session', action='start', cmd=f'printf %s {marker}', timeout_ms=3000)
    deadline = time.monotonic() + 5
    output = bytearray()
    while True:
        result = call(client, 'session', action='read', id=session['id'], wait_ms=100)
        output.extend(result['stdout']['text'].encode('utf-8'))
        assert len(output) <= len(marker), result
        if result['info']['state'] == 'exited':
            assert result['info']['exit_code'] == 0, result
            break
        assert time.monotonic() < deadline, result
    assert output == marker.encode('ascii'), output
    assert call(client, 'session', action='remove', id=session['id']) == {
        'id': session['id'], 'removed': True}


def worker(binary, directory, peer, rounds, audit_fds):
    tmp = directory / 'tmp'
    tmp.mkdir(parents=True)
    client = MCP(binary, directory, tmpdir=tmp)
    try:
        client.result('initialize', {
            'protocolVersion': '2024-11-05', 'capabilities': {},
            'clientInfo': {'name': 'praxis-lifecycle-stress', 'version': '1'},
        })
        client.notify('notifications/initialized', {})
        baseline = None
        checks = 0
        for cycle in range(rounds):
            marker = f'peer-{peer}-round-{cycle}'
            rows = call(client, 'run_batch', max_concurrency=2, jobs=[
                {'id': 'a', 'cmd': f'printf %s {marker}-a'},
                {'id': 'b', 'cmd': f'printf %s {marker}-b'},
            ])
            assert [row['id'] for row in rows] == ['a', 'b'], rows
            for row in rows:
                assert row['state'] == 'completed', row
                exited(row['result'])
                exact_stream(row['result'], 'stdout', f'{marker}-{row["id"]}')

            spill = call(client, 'run', cmd=f'printf %s {marker}',
                         max_output_bytes=1, max_spill_bytes=64)
            exited(spill['run'])
            receipt = spill['stdout_spill']
            expected = marker.encode('ascii')
            assert receipt['state'] == 'stored' and receipt['bytes'] == len(expected), receipt
            assert receipt['sha256'] == hashlib.sha256(expected).hexdigest(), receipt
            read = call(client, 'artifact_read', id=receipt['id'])
            assert base64.b64decode(read['base64'], validate=True) == expected, read
            # Leave one owned spill per connection to exercise disconnect cleanup.
            if cycle < rounds - 1:
                assert call(client, 'artifact_release', id=receipt['id']) == {'released': True}
            if audit_fds:
                recycle_session(client, marker)
                if cycle == 0 or (cycle + 1) % 8 == 0 or cycle == rounds - 1:
                    # Cross an MCP response boundary after session removal before sampling.
                    assert call(client, 'session', action='list') == []
                    current = descriptors(client.proc.pid)
                    if baseline is None:
                        baseline = current
                    assert current == baseline, (peer, cycle, sorted(baseline), sorted(current))
                    checks += 1

        session = call(client, 'session', action='start', cmd='exec /bin/sleep 30', timeout_ms=30000)
        info = call(client, 'session', action='read', id=session['id'], wait_ms=100)['info']
        assert info['state'] == 'running' and type(info['pid']) is int and info['pid'] > 0, info
        # Require graceful EOF shutdown rather than allowing client.close's fallback kill.
        client.proc.stdin.close()
        assert client.proc.wait(timeout=5) == 0
        try:
            os.kill(info['pid'], 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError('session child survived disconnect')
        assert not list(tmp.iterdir()), list(tmp.iterdir())
        result = {'peer': peer, 'cycles': rounds, 'clean_disconnect': True}
        if audit_fds:
            result.update(descriptor_snapshots=checks, stable_descriptor_count=len(baseline))
        return result
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--rounds', type=int, default=ROUNDS, help='cycles per connection (1–256)')
    parser.add_argument('--audit-fds', action='store_true',
                        help='recycle sessions and compare idle macOS descriptor snapshots')
    args = parser.parse_args()
    if not 1 <= args.rounds <= 256:
        parser.error('--rounds must be between 1 and 256')
    if args.audit_fds and (sys.platform != 'darwin' or args.rounds < 2):
        parser.error('--audit-fds requires macOS and at least two rounds')
    if not __debug__:
        parser.error('do not use python -O: checks require assertions')
    binary = args.binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='praxis-lifecycle-stress-') as temp:
        with ThreadPoolExecutor(max_workers=PEERS) as pool:
            runs = [pool.submit(worker, binary, Path(temp) / str(i), i, args.rounds, args.audit_fds)
                    for i in range(PEERS)]
            results = [item.result() for item in runs]
    print(json.dumps({'connections': results, 'total_cycles': PEERS * args.rounds,
                      'descriptor_audit': args.audit_fds}, indent=2))


if __name__ == '__main__':
    main()
