# Experimental manual testing

`diagnostic_launch.py` supervises an existing experimental host for local,
offline testing. It is not an installer and does not establish that the game,
graphics, or saving work correctly. The private configuration points at
already-built host, rewritten modules, RomFS image and shader library; it does
not contain keys. Keep the configuration, game-derived files, saves and logs
outside Git.

The user-specific `.command` entry point invokes the launcher with that private
configuration. Connect a controller with two sticks if available: the host
maps the controller's sticks and buttons, but the keyboard does not emulate the
right stick. Keyboard controls are WASD for movement, J=A, K=B, U=X, I=Y,
Z=ZL, C=ZR, Q=L, E=R, Return=+, Tab=−, and arrows for the D-pad.

A separate private memory-diagnostic entry point may invoke a separately
instrumented host with `--hostseg-diag`. It records aggregate command-segment
ownership and reuse counters in the private host log; it uses the same isolated
save and locking policy. The instrumentation does not fix the observed command
memory exhaustion and can change timing. The uninstrumented entry point remains
available; do not run the two at the same time.
An optional `--cmdstat` switch enables the host's command recording and grant
statistics. It is off by default and can affect performance, so diagnostic
frame timings must not be used as a normal-play performance measurement.

Each launch uses an independently marked persistent save namespace and a new
private report directory. No existing game save is migrated. Only explicit
environment variables are passed to the host, and cloud save sync is not set.
The launcher requests Simplified Chinese with `DM_LANG=zh-Hans`. Whether the
game actually presents Chinese in a given scene is not yet verified; the
setting does not reset or migrate a save.
An OS sandbox denies network connections; a local control test confirmed that
the same reachable TCP listener is denied under that policy. A lock prevents
another test from using that namespace concurrently, and a check rejects an
already-running copy of the same diagnostic host. The launcher does not set a
gameplay time limit.

To request the host's SIGTERM shutdown, switch back to the Terminal window and
press Control-C; wait for the launcher to report that it has finished. The game
window's Command-Q also exits, but that path is not proven to have the same
shutdown behavior. An exit or a logged save commit does not itself prove that
progress is restored after reopening the game.

For each exit the launcher closes and flushes `host.log`, records its exit code
and aggregate diagnostic counts in `summary.json`, and saves a separate
`host-crash.log` if the host itself printed a crash marker. A system-level
crash or forced termination may not produce a host crash report, and killing
the launcher can prevent `summary.json` from being written. Raw logs may include
game-derived identifiers, private paths and crash-time memory values. Leave
them in their private directory; do not attach or publish them. On the same
Mac, tell Codex the test time or the report folder so it can inspect them
locally. No save files or keys are placed in the report folder.

Synthetic tests need no game files:

```sh
python3 -m unittest discover -s tests -p test_diagnostic_launch.py -v
```

These tests cover the private namespace, isolated environment, network policy,
synthetic crash and interrupted shutdown. They do not launch the real game or
verify Mac window interactions, GPU correctness, actual game saves, or the
system crash reporter. Manual testing is still needed before any release.
