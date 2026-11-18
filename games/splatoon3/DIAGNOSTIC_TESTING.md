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

`--conservative-attachments` sets `DM_NVN_UNWRITTEN_DC=0` for older diagnostic
hosts that implement the unwritten-attachment discard optimization; the choice
is recorded in the summary. The current source no longer uses this optimization
in store decisions, so the switch does not change those decisions in a host
built from it. A limited offline comparison using an older host in the same
post-tutorial area showed normal color when the option was disabled and severe
black-and-white rendering in a default run; a later same-process toggle did not
reproduce the issue immediately. These observations do not establish graphics
correctness in other scenes, and disabling the optimization can affect performance.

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

The summary also records the UTC start time, elapsed duration, requested
diagnostics, save-commit failure messages, and the last available aggregate
host-segment sample (including known/unknown busy segments, free segments,
reclaims and origin categories). Missing samples are `null`, not zero. The
origin categories describe host diagnostic bookkeeping, not a proven root
cause; the underlying counters and command-statistics lines remain in the
private log. Sample and category lines are emitted separately and can
interleave between threads; do not assume they are an atomic pair. Diagnostic
collection can alter timing and does not fix the crash.

Synthetic tests need no game files:

```sh
python3 -m unittest discover -s tests -p test_diagnostic_launch.py -v
```

These tests cover the private namespace, isolated environment, network policy,
synthetic crash and interrupted shutdown. They do not launch the real game or
verify Mac window interactions, GPU correctness, actual game saves, or the
system crash reporter. Manual testing is still needed before any release.

## Opt-in conservative-render build

`-DDM_NVN_CONSERVATIVE_RENDER=1` disables inline/across-pass uniform deferral
and deferred pass merging at compile time. Normal builds retain their previous
defaults. This is an unverified compatibility experiment, not a shader NaN
repair; an earlier uniform-deferral-only experiment did not remove corruption.
It may increase pass count and lower performance. `HOSTSEG_CAP` can also be
overridden for a separate diagnostic build; it is command-segment capacity,
not total host memory, and does not guarantee stability.
Build to a new private host path, preserve existing hosts and use `--save-test`
for manual testing. Do not publish a release or commit this experiment as a
tested repair before picture behavior has been checked.

## Recording and replay

For one manual recording, start the diagnostic launcher with `--record`. Under
the exclusive test lock it copies the current isolated save into a private
recording directory before starting the game, then records player 1's physical
buttons, sticks and touch input to that directory. The game continues to use
the existing isolated save. The recording and snapshot are private and must
never be committed or publicly shared. A host crash can leave the final input
state incomplete; its result is marked accordingly.

Use `--replay RECORDING` or `--replay-latest` to play a completed recording.
The launcher compares the image's filesystem identity and timestamps, hashes
the rewritten modules and shader map, then creates a new scratch save from the
pre-recording snapshot for each run. It denies networking and records the
outcome in the scratch report directory. These checks do not hash the full
game image or validate every shader library file.
The existing test save and recording are not changed. Replay defaults to a
20-minute limit; `--timeout` accepts 1–3600 seconds. A timeout requests host
shutdown and only forcibly stops it if that fails. The summary notes whether
the host reported finishing all recorded input; this does not prove that the
game reached the same scene, that saving works, or that the crash was fixed.

For a direct test from the current isolated save, `--save-test` copies that
save into a fresh scratch namespace under the same lock, starts without a
recorded input route, and creates a private input-control file in the scratch
directory for interactive diagnostics. The original save is not modified. Its
default time limit is three minutes; `--timeout` accepts 1–3600 seconds. A
successful launch or normal shutdown does not prove that the copied save
contains a post-tutorial checkpoint.

Input replay is frame-based but gameplay can diverge with timing, randomness,
state and other differences. The recorder does not capture controller gyro
motion, system text-entry interactions or arbitrary external activity. If the
game uses motion aiming, use stick aiming during the recording where possible.
Compare the private logs and game state before treating a replay as reproducing
the original failure. Replays remain experimental and are not a substitute for
gameplay, save restoration, graphics and release testing.

## Mac application focus comparison

New hosts support the profile key `mac_focus_loss` (`notify` by default,
`keep` for this Splatoon profile). `keep` maintains guest application focus
when only the Mac window loses key focus; window input is still released,
physical focus still reaches the presentation watchdog, and background state
3 and library applets still change guest focus. iOS is unaffected.

For a config pointing at a newly built host, use `--save-test` together with
`--mac-focus-loss notify` or `--mac-focus-loss keep` to override the profile for
one comparison. The choice is recorded in `summary.json`. The launcher does
not inherit an ambient `DM_MAC_FOCUS_LOSS` variable. An old binary ignores the
new host policy and is not upgraded by passing this flag.

See `notes/FOCUS_POLICY_VALIDATION.md` for the actual runtime evidence and the
separate, unresolved intermittent Crater rendering issue.
