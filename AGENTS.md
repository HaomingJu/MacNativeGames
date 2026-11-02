# Splatoon 3 Mac port handoff

This worktree is an experimental Splatoon 3 port. The user wants a real,
verifiable upstream contribution, with picture corruption fixed first. Treat
online/lobby support as later work. Do not claim the game is playable or build
a release package until the relevant graphics, gameplay and save behavior have
been verified. Do not submit a PR or contact anyone on the user's behalf.

## Workspace and data

- Work in `/Users/haoming/Documents/Codex/splatoon3-port` on the existing
  `codex/splatoon3-port` branch. Preserve the separate main repository at
  `/Users/haoming/code/MacNativeGames` and existing applications.
- Private material and diagnostics are under
  `/Users/haoming/Downloads/switch/Splatoon3_private`. Never commit or publish
  game data, keys, generated game shaders, save files, raw captures or logs.
  Logs may contain personal information, addresses and game identifiers;
  report only sanitized aggregates.
- Run offline tests with copies of existing saves. The launcher documented in
  `games/splatoon3/DIAGNOSTIC_TESTING.md` supports `--save-test`, which creates
  a separate scratch namespace. Do not overwrite the user's save or original
  game files. Check running processes and free disk space before starting a
  capture or build; free space was approximately 10 GiB at handoff.
- Commit completed and tested changes locally with conventional commit
  messages. Do not include private work products in the worktree.

## Current issue and evidence

- The user reports normal colors in the opening tutorial and severe black and
  white corruption in the Crater. The user also reports that the program turns
  black when it loses focus. The focus report is new and has not yet been
  independently reproduced or linked to the rendering corruption. Investigate
  focus loss and regain explicitly with paired captures and logs. Earlier
  focus changes preceded some command-memory exhaustion reports, but no causal
  relationship was established; see `HOSTSEG_INVESTIGATION.md`.
- A same-host, same-configuration comparison captured three tutorial and
  three Crater frames. The tutorial recorded 43 passes per frame; the Crater
  recorded 53 and used additional half-resolution stages and a 3D input to
  final processing. Both scenes shared major post-processing stages. These are
  recorded host events, not proof of GPU execution or a cause. Viewpoint and
  game state differed, and screenshots were not synchronized to the pass log.
- In an instrumented black Crater run, the full-resolution floating-point
  target already contained NaNs before final processing. A same-frame ordered
  capture verified propagation through a half-resolution feedback texture.
  A private single-frame experiment cleaned only two temporary input copies;
  the subsequent draws did not add NaNs, but roughly 1.4 million invalid
  pixels already remained in the full-resolution target. This is evidence of
  propagation, not a root-cause fix. Extra GPU copies, pass splits and waits
  can change timing. Do not ship the diagnostic NaN replacement as a fix.
- A transition probe observed NaNs after one draw into a cleared target;
  captured floating-point texture inputs were finite, but several inputs and
  execution paths were not established. A shorter nominal constant-buffer
  binding is a hypothesis, not proof of an executed out-of-range access or
  Switch behavior. An automated safety check flagged further sampling and
  instrumentation of that path as a possible cybersecurity risk and stopped
  it; do not bypass that check. Continue with permitted source review,
  synthetic tests and non-sensitive rendering diagnostics.
- The 2 GiB diagnostic command-memory limit helped some sessions but did not
  guarantee stability: at least one earlier session still exhausted it. Do
  not equate this limit with the Mac's total memory or assume it explains the
  image corruption.
- The private full shader build reported success for 27,275 entries, but has
  unresolved default queries and translation concerns. Compilation success is
  not proof of visual correctness or complete support.

## Existing work and next steps

- Start with `games/splatoon3/BRINGUP.md` for chronology, scope and limitations;
  read `DIAGNOSTIC_TESTING.md` and `HOSTSEG_INVESTIGATION.md` as needed.
  Independent fixes already committed include attachment preservation
  (`6a456965`), attachment bookkeeping capacity (`6c5676e1`), and texture
  pool invalidation (`50d7eb6a`). None has been proven to fix the black scene.
- `games/splatoon3/tools/pass_compare.py` compares selected private pass logs
  and prints only aggregate attachment/draw and fragment-set counts. It does
  not establish GPU output, synchronized screenshots or causation. The recent
  same-host comparison and tool were committed as `cad951a7` and `e6d06792`.
- Suggested next experiment: from the same host, configuration and copied
  save, observe foreground, focus loss and focus regain separately. Record
  whether the window, UI and 3D scene turn black, whether it recovers, and
  correlate with host logs and presentation events. Compare equivalent passes
  by frame-local resource relationships, format and dimensions, not by raw
  resource IDs across runs. Use isolated output directories and bounded
  captures; avoid collecting constant buffers or private input values.
- One existing offline entry point, run from this worktree, is:

  ```sh
  python3 games/splatoon3/diagnostic_launch.py --config /Users/haoming/Downloads/switch/Splatoon3_private/manual_test_launcher_01/config-render-lifecycle-19-compare.json --save-test --hostseg-diag --cmdstat --timeout 900
  ```

  Verify the config and active processes first. Tutorial progress is not a
  proven restartable checkpoint; prior input recordings were not accurate, so
  verify game state instead of assuming a timed replay reaches the scene.
- For GPU render-target snapshots, verify the selected frame, attachment,
  Store and resource identity. Existing snapshots perturb timing and the raw
  readback path does not check every copy command's error status. A later
  screenshot is not automatically the same frame. Report these limits rather
  than treating one normal frame as proof of a repair.

## Validation

- The project uses Python dependencies from `games/splatoon3/requirements.txt`
  and `games/splatoon3/runtime/requirements.txt`. Run
  `python -m unittest discover -s games/splatoon3/tests` in an environment
  containing those dependencies. At handoff, 103 tests passed with 2 skipped.
- Relevant Metal regression tests are run with
  `make -C games/splatoon3/runtime/gfx/tests check` on a suitable Mac. These
  tests use synthetic data and do not prove game visuals or online behavior.
- The currently built private diagnostic host and configuration are described
  in the bring-up documentation. Preserve them and user-facing installations;
  treat any diagnostic host or shader library as experimental.
