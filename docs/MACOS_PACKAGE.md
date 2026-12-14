# Local macOS package

From the standalone checkout, use Python 3.11+, Rust with the native macOS
standard library, and Apple command-line developer tools:

```sh
python3 -B scripts/package-macos.py /path/to/existing-directory/praxis-agent.tar.gz
```

The destination file must not exist. The script builds with the committed lockfile
in a temporary target directory; it checks the exact local compile inputs reported
by Cargo against an explicit allowlist. It checks the Mach-O architecture, strips
local symbols with Apple tooling, ad-hoc signs and strictly verifies the executable,
then publishes a complete archive without replacing an existing file. The JSON on
stdout reports the archive and packaged executable SHA-256 values. Capture it
separately if you need to check transfer integrity.

The archive contains only the executable and a build receipt. The receipt includes
SHA-256 values for the reported local sources, Cargo manifest and lockfile, and
license declarations from Cargo's non-development dependency metadata. That list
is not an inventory of linked code or a substitute for third-party notices. The
checks do not establish reproducible builds, developer identity, notarization,
release licensing, or support beyond the tested macOS toolchain. Only arm64 has
been exercised. Neither packaging nor verification installs anything, changes a
client profile, or publishes a release.

For a locally produced archive, verify its SHA-256 against the JSON output, extract
it into a new private directory, verify the receipt's executable SHA-256 and run
`codesign --verify --strict` on the extracted binary. Run the [MCP stdio suite](<../tests/mcp_stdio.py>)
and [lifecycle stress suite](<../tests/mcp_lifecycle_stress.py>) against that exact
binary with `--binary`. Passing the source-build checks alone is not evidence that
the packaged binary passed.

On macOS, add `--audit-fds --rounds 256` to the lifecycle suite for sustained
checking. Four concurrent servers recycle sessions, run batches and manage
spill artifacts. The test compares numeric descriptor sets reported by
`/usr/sbin/lsof` at idle checkpoints and verifies clean shutdown with an active
session and unreleased spill. It detects retained descriptors across those
checkpoints, not transient peaks or leaks outside the tested workload.

## Local selection and rollback

For an archive you trust, take `ARCHIVE_SHA` from a trusted build receipt or
channel (not from the candidate archive itself). An ad-hoc signature checks
integrity, not publisher identity. Use a pre-existing, canonical absolute path
owned by your user with mode `0700`, reserved for this selector:

```sh
python3 -B scripts/select-macos.py --prefix "$PREFIX" status
python3 -B scripts/select-macos.py --prefix "$PREFIX" select "$ARCHIVE" \
  --archive-sha256 "$ARCHIVE_SHA" --expect none
python3 -B scripts/select-macos.py --prefix "$PREFIX" select "$NEW_ARCHIVE" \
  --archive-sha256 "$NEW_ARCHIVE_SHA" --expect "$OLD_BINARY_SHA"
python3 -B scripts/select-macos.py --prefix "$PREFIX" rollback "$OLD_BINARY_SHA" \
  --expect "$NEW_BINARY_SHA"
python3 -B scripts/select-macos.py --prefix "$PREFIX" clear --expect "$OLD_BINARY_SHA"
```

The JSON `selected` field is the binary SHA-256, distinct from the archive hash.
Each change requires an expectation, with one winner among concurrent cooperating
writers using the same stale expectation for a selector change. The script reads
bounded regular files, never extracts archive paths, and checks the archive hash,
receipt, binary hash, native Mach-O slice and signature. It stores digest-named
executables and changes the relative `praxis-next` symlink atomically. `clear`
removes only the symlink. Stored executables are retained for explicit rollback;
there is no automatic garbage collection. The prefix and its parents must not
be modified by other tools during selection. This does not promise persistence
through power loss, migrate running processes, or edit agent profiles or `PATH`.

This local selector is **not** a drop-in replacement for legacy `install` or
`uninstall`, which discovered installed agents and edited their configuration.
Configuration staging is a separate workflow; see [client configuration](<CLIENT_CONFIG.md>).
No registry download, discovery, live profile mutation or hook installation is
performed here.
