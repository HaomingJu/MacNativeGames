# Mac focus policy and separate Crater rendering follow-up — 2026-11-04

## Scope and source comparison

The user reports both intermittent Crater color/black corruption at startup and
black 3D rendering after the Mac window loses focus. A currently normal Crater
is a regression baseline, not evidence that either intermittent issue is fixed.

The repository's Zelda desktop host, `games/totk/runtime/frontend.m`, returns 1
from `runtime_front_focus()` even while the Mac window is not key. Its window
delegate separately releases window input. Its iOS implementation follows
application activation instead. Splatoon uses an independent imported host:
`runtime/host/front_mac.m` calls `dm_focus_set(2)` on key loss and
`runtime/host/hle_oe.c` previously exposed that state directly to the guest.
This is a concrete implementation difference; the Zelda games were not launched
or modified during this investigation.

## Focus correction

`mac_focus_loss=keep` opts Splatoon's profile into keeping **guest application**
focus when only Mac key focus changes. All other profiles default to `notify`.
`DM_MAC_FOCUS_LOSS=keep|notify` permits a same-binary diagnostic comparison.
The allowlisted launcher exposes it as `--mac-focus-loss keep|notify` and records
the requested override in its private summary. A config must point at a newly
built host; the old private host does not acquire this behavior from a CLI flag.

The physical state remains 2 for `dm_focus_now()` and the presentation watchdog;
the existing window input release/resume handlers remain in place. State 3
(minimized/background), nested library applets and iOS retain their existing
semantics. This is a desktop application-focus adaptation, not NaN replacement
or a shader patch. Real minimize/audio/clock behavior still needs separate
runtime validation; the existing Mac minimize clock discrepancy is unchanged.

## Runtime comparison

An unchanged private host first showed normal city and normal Crater output in
the scratch session. The user also supplied a normal Crater screenshot during
that session. Neither observation establishes reliable cold-start rendering.

For the controlled focus comparison, the host was built from this worktree to a
new temporary path with the existing diagnostic 2 GiB command-segment cap and
conservative-render experiment disabled. Existing hosts/apps were preserved.
Each run copied the same scratch save again, denied network access, used the
same existing modules/shader library and kept the window visible with
`DM_WINDOW_TOP=1`. No raw uniforms, vertex streams, shader inputs or GPU frame
capture were collected. Only bounded final-presentation PNGs and ordinary host
logs were retained privately. This changes timing and is not an FPS comparison.

The copied save reloaded into the city, **not the Crater**. Scripted physical
focus changes 2 -> 1 were repeated three times. Final screenshots are not
synchronized to render-pass instrumentation and do not measure NaNs.

| Policy | Lost-focus observations | Regain observations | Result |
| --- | --- | --- | --- |
| notify | 3/3 black 3D scene, HUD retained | 3/3 normal 3D returns | Independently reproduced |
| keep | 3/3 normal 3D scene, HUD retained | 3/3 remains normal | Same-binary correction verified in city |

In the notify run, a fixed 16-pixel sampling grid found about 94.8–95.4% exact
black samples in the lost-focus images, versus about 0.02% in foreground/regained
images. These are aggregate presentation measurements, not a root-cause test
for the Crater's earlier black-and-white corruption. Both runs exited normally
at their requested timeouts without host crash markers, forced shutdown or
reported save-commit failures. The keep run recorded all six physical changes
and no guest application-focus changes. The corresponding lost-focus sampled
black fraction remained about 0.02%.

## Independent layered-clear correction

Upstream [nxnative ffdf67de / #808](https://github.com/seedds/nxnative/commit/ffdf67de29886de054f3daa3db87117e36faeaa3)
fixes a non-layered Metal load-action clear affecting only the first layer of
a layered NVN render-target view. Three rendering hunks and its literal GPU
fixture were adapted; the upstream raw texture-dump extension was not imported.
The source/license attribution is recorded in `third_party/COPIES.md`.

On the unchanged renderer, the fixture failed 4 of 30 checks (uncleared cube
faces/array layers). With the correction all 30 passed. It covers cube depth,
array color, bounded/open-ended views and a single-layer control. It does not
prove a Crater repair; 3D-volume, mixed layer counts, full game regression and
Switch hardware equivalence are not established by this fixture. Preserve the
earlier attachment-store fix: ordinary loaded/unwritten targets still Store.

## Checks and remaining work

- Python: 109 tests, 2 skipped, no failures in the dependency environment.
- Host focus/notification test: 65 checks, zero failures, including applet and
  background transitions and unchanged notify behavior.
- Full project Metal regression target: passed under API Validation, including
  the new layered-clear test. Classic HDR/interpolation tests do not establish
  every Metal 4 pipeline path or game correctness.
- New experimental host compiled; existing compiler warnings remain.
- Crater cold-start/intermittent color corruption remains unresolved. A typed
  texture binding warning remains in the ordinary runtime diagnostics; no
  executed sampling path or causation has been established from that warning.
- No gameplay/save/online/release acceptance, PR, push or publication follows
  from these checks. Original saves and existing user installations are intact.

The pre-existing conservative-render experiment, command-cap guard and focus
code-map notes were preserved. No local commit was made in this delegated task.

## Additional Crater controls

Each entry below used a fresh copy of the same seed save, network denied,
`mac_focus_loss=keep`, and visually verified city/menu/Crater state. Only final
presentation PNGs and ordinary logs were retained privately. No raw shader
inputs or constant buffers were sampled. Separate runs change timing and do
not constitute a statistical exclusion of an intermittent fault.

| Host/configuration | Settled Crater presentation |
| --- | --- |
| Focus policy + layered-clear correction | Severe black/white corruption |
| Above + image-only store candidate | Severe black/white corruption; candidate path aggregate 0 |
| Image candidate, cross-pass deferral/reordering/merging disabled | Severe black/white corruption |
| Image candidate, classic pipeline compiler (`DM_PSO_MTL4=0`) | Severe black/white corruption |
| Focus/layer host, attachment diagnostic bookkeeping off | Severe black/white corruption |

The ordered control explicitly set `DM_NVN_SLICE_MERGE`, `DM_NVN_CS_HOIST`,
`DM_NVN_GEO_HOIST`, `DM_NVN_LAZY_CLEAR`, `DM_NVN_UB_DEFER`,
`DM_NVN_UB_LAZY`, `DM_NVN_ENC_THREAD`, and `DM_NVN_TBDR` to 0. Existing
full barriers remained enabled. It was not a Switch-equivalence reference.

The image-only store fixture passes 106 checks (4 pixel failures on the
baseline), and the expanded store-decision fixture passes 56. The complete
Metal target passed after those changes. The image-only correction was never
observed activating in the corresponding game run, so its synthetic result
cannot explain the observed Crater failure.

A further upstream CPU-written 3D texture initialization candidate has a
literal 17-check regression: the original renderer failed the first-use rule
and all-slice content checks; the candidate passes all checks. IMAGE and
COMPRESSIBLE controls remain GPU textures. Its game test is pending; neither
this result nor the earlier layered-clear fix establishes a Crater repair.

## Repeat observations after the 3D candidate

Two cold processes of the 3D candidate showed normal Crater frames; the second
also retained normal presentation through two captured physical-focus loss/
regain pairs. A third same-binary run with `DM_NVN_STORAGE_FIRST_USE=0` also
showed normal Crater output. Ordinary logs contained no CPU-written first-use
markers in those runs, so the new nonzero first-use path was not observed
activating. These normal results therefore do not establish this candidate as
the repair. They reinforce the need for repeatable controls rather than calling
a single normal run fixed. The first focus-loss capture was missed; only two
complete Crater pairs are counted. The three complete city pairs remain the
same-binary notify/keep A/B evidence.

The full Metal regression target passed again after the 3D candidate, including
17 initial-3D checks, 106 image-store checks, 30 layered-clear checks and the
existing fixtures. A temporary profile enabling the existing
`tex_flush_upload`/`tex_dirty_upload` policies is being tested separately;
these profile keys have not been added to the active game profile.

The temporary late-upload profile passed a 12-check literal late-write test
(the default profile fails the one expected content check), but the subsequent
Crater presentation was still corrupted. CPU-written texture markers did occur;
this is an exercised negative candidate, not a demonstrated repair. The active
profile remains unchanged.

## Static control-flow audit of FMZ

A read-only audit used the existing Ryujinx decoder on 27,275 original static
shader records, each verified against its package key. It decoded 20,012,507
instructions, with zero decode exceptions and zero missing static c1-table
reads, and found zero decoded FMUL/FFMA FMZ operations. A literal reachable
FMZ control counted one; the same literal after unconditional EXIT counted
zero. This replaces the earlier linear candidate-word census for this decoder
and these packages. It is static reachability under that decoder, not an
executed-instruction trace or proof that the decoder handles every hardware
path. No runtime constant buffers, vertex streams or private input values
were collected. The utility and game-derived input/output remain outside Git.

## Cross-submission conditional timestamp correction

Source review found `rc_value` forwarded pending timestamp reports only within
the current submission. `mtl_sub_begin` discarded that list while an earlier
submission could still be queued, so a condition could read the pre-report CPU
value and run a clear that queue-ordered GPU evaluation would skip. A literal
Metal 4 shared-event gate holds one timestamp report pending; the next
submission then evaluates a condition. The baseline failed 2 of 11 checks.
Retaining timestamp addresses with their owning completion fence makes all 11
pass, including the CPU reset after completion. Existing conditional controls
pass all 15 checks. Completed metadata is retired at submission start; current
report forwarding and conservative unknown-occlusion behavior remain in place.
No GPU wait or private input-value diagnostic is added. Game verification is
pending and is required before attributing the Crater corruption to this defect.

The first game run of the pending-timestamp correction still showed severe
Crater corruption. Its prior-submission forwarding marker count was zero in
both city and Crater. The correction repairs the synthetic ordering defect,
but this run does not connect that defect to the reported Crater symptom.

## Further controls: compiler modes and prediction

A fully relaxed base-shader overlay produced one settled normal Crater frame.
The original fast library also produces occasional normal frames, so this is
not a verified correction. A separate safe-math overlay rebuilt all 782
retained source variants observed in prior pipeline manifests, with zero
compile failures; unobserved/no-source variants remained linked to their
original libraries. Its verified settled Crater frame was severely corrupted.
This is a negative partial-overlay control, not proof that every shader
executed in safe math mode. A shorter earlier relaxed run never reached a
verified settled Crater state and is not counted as a Crater result.

Source review also examined the 64-slot composite-program ring during pipeline
prediction. A literal stream replayed 69 distinct future fragment bindings,
wrapped the ring, and restored the initial stages. All five lifetime/identity
checks passed on the unchanged renderer: deferred release keeps the evicted
program alive through the current submission. No lifetime patch was made.
An original-library run with `DM_NVN_PREDICT=0` produced one normal settled
Crater presentation; repeat controls are still needed.

The static shader with five unresolved-write translation notes appears in five
render-pipeline manifest records in each of several normal and corrupted runs.
Such records indicate demand for a pipeline, not successful GPU execution or
proof of the unsupported instruction's executed operands. Its presence alone
does not distinguish the normal and corrupted cases. No runtime shader input
values were sampled.

## Bounded repeat controls and a separate translation gap

After two normal prediction-off observations, restoring prediction also gave
one normal frame. Six further cold processes then used the original library
and the same host: prediction on/off twice each, and uniform-copy worker off
twice. Every process reached the selected Crater HUD and showed severe
black/white corruption in its presentation PNG, confirmed by visual review.
Their scene-region near-black fractions were approximately 81–86%, retained
15 seconds later. All six launchers exited cleanly. These coarse image metrics
are presentation classifications, not NaN counts or synchronized pass evidence.
The tests use copies of the same seed and deny network; the menu is checked
before entering. Prediction and copy-thread switches are not reliable fixes.

Static source review of the vertex program with five unresolved global-store
notes found a distinct translation gap: it loads one 64-bit address per vertex
from a storage buffer and issues five 32-bit stores. The translated store
helper is empty, and reflection marks the only storage binding read-only, so
a rasterizer-discard entry is absent. The store pattern is consistent with
resetting an indirect command, but its intended object and executed game path
are not proven by the static listing or pipeline manifest. No private runtime
address list, constant block or vertex input was sampled.

An experimental bounded mapping supplies exact registered NVN pool ranges to
the GPU and permits only aligned, complete 32-bit stores within those ranges.
It also marks unknown GPU destinations for ordering, shadow refusal and
indirect-conversion invalidation. A literal compute probe passed 73 checks;
a production-map and real Metal 4 vertex-discard/argument-binding fixture
passed 8,280 checks under API Validation, including page-padding canaries.
The fixture initially lacked an explicit empty render-target binding; that
precondition was corrected before counting the successful real-draw test.
A single private shader overlay repairs only the recognized empty 32-bit
store helper and supplies a discard entry; it retains the original translator
warnings and is explicitly not a regenerated distribution chain. Game testing
is pending. No Crater repair is claimed from these synthetic results.

The first global-store overlay run reached Crater and emitted four bounded-map
binding messages, with zero ordinary GPU-error messages, but its settled
presentation still had severe black/white corruption. Binding messages alone
do not establish that a dynamically addressed store passed the GPU range
check. A further probe is limited to four GPU-written aggregate headers
(attempted/accepted counts only); it collects no destination addresses or
shader inputs. Its independent synthetic counter test passes 75 checks. An
empty-store-helper negative control fails 12 of 73 checks, as expected.

## GPU execution and further negative controls

In one normal Crater observation the bounded store probe reported four
aggregate headers, each with five attempted and five accepted stores. A
further four-process on/off counter alternation (same new host and overlay)
classified all four Crater presentations as corrupted. Both counter-on runs
also reported four 5/5 headers, and all four launchers exited cleanly. Thus
actual accepted stores do not by themselves repair the Crater image. Probe
headers contain counts only; no destination address list was read back.

A following five-process original-library control used one unchanged default
run, two opt-in compatible-zero 2D placeholder runs for an otherwise unmatched
3D binding, one feedback-handler fence-wake run, and one CPU-deswizzle run.
Every scene-region presentation was classified corrupted (about 81–86% near
black, still present 15 seconds later). The fallback/CPU/wake markers confirmed
the requested paths; there were zero ordinary GPU execution-error messages
and all launchers exited cleanly. These are exercised negative diagnostics,
not proposed game defaults or proofs of original-platform mismatched-texture
semantics. The placeholder's synthetic checks passed in both default (2) and
diagnostic (5) modes. Python regression still passes 109 tests with 2 skips.

A separate opt-in diagnostic now tests retaining render-enable state across
submissions and queues. Its two literal policies each pass 11 synthetic
checks. The corresponding game boundary observation counts only draws/clears
that precede any new render-enable command; it reads no condition operands.
Game verification of that hypothesis is pending.

## Additional bounded controls (after midnight, 2026-11-05 local)

The render-enable persistence on/off pair both reproduced corrupted Crater
presentations. Neither run observed a disabled state crossing a submission
before a draw or clear. Two complete-submission-wait runs also remained
corrupted; both logged all four admitted completion waits and no GPU errors.
Neither experiment establishes a correction.

Upstream `733dff9de8beecf86c534ea1c856e6fa92672389` allows CPU-written plain
texels on textures carrying the COMPRESSIBLE memory hint. A new literal RGBA8 /
RGBA16F access-and-flush matrix failed 8 of 116 checks before the change and
passed all 116 afterwards under Metal API Validation. Two copied-save cold
starts remained corrupted (scene black fractions about 0.81–0.86).

Upstream `75e5ddd8046dc70f740780a14d336dc2f2cf1d7b` extends CPU first-use
recognition to uncompressed textures in pools not yet recorded as GPU-written,
and drops that classification at the pool's first GPU write. Its literal
storage test passes 32 checks; turning the feature off fails four. Two game
cold starts remained corrupted, with no new uncompressed first-use or drop
markers. This is not established as a Splatoon correction.

A remaining fixed-size occlusion-report address table silently loses reports
beyond 4,096 entries. The upstream Splatoon Raiders account describes a related
conditional-clear issue. An independent literal 10,000-address regression
failed 5,905 of 10,002 checks on the old table; a growing hash table passes all
10,002. The separate pending-timestamp fence map already handles reports past
the old 256-entry per-submission list. Game validation of query-table growth
is still in progress; a normal frame without the growth marker is not proof
that this change caused the improvement.

## Bounded host metadata and mip-view follow-up

A new independent `rendermeta N` diagnostic records at most eight frames of
host descriptors and draw state. It does not enable PASSDUMP, collect buffers,
read texture pixels, copy GPU data or wait on the GPU. Three copied-save runs
yielded two corrupted and one normal Crater state. All three had the same
attachment/conditional-clear metadata (including 82 suppressed and seven
allowed clear records in a complete selected frame); the normal frame had 16
fewer draw entries, which is not yet explained. No old `[pass]` rows were
emitted. These are host events, not proof of GPU execution.

Upstream mip-chain feedback isolation was adapted from
`a7bd05f4fbd7bce495045b9c2357167f58c4005c`, with the later sampler-pinned-level
rule: the sampled view excludes the attachment's mip, on either side when a
sampler pins a level, and otherwise takes the lower levels. The initial literal
fixture failed five of 14 checks before the change and passed all 14 after it.
Extended nonzero-base, 2D-array, 78-face cube-array and 3D fixtures pass 122
checks. However, the game alternation gave one normal and two corrupted enabled
runs; both disabled controls were corrupted. A bounded enabled-corrupted trace
shows all seven 480x272 R11G11B10F mip-chain reads narrowed to one level and
excluding their attachments. The view rule activates correctly there but is
not sufficient to fix the Crater symptom.

A separate same-storage feedback-alias extension passes 136 literal checks,
with five failures when its alias handling is disabled. The first enabled game
run remains corrupted and does not activate its alias marker. It is not a
verified game fix.

## Source-only Maxwell uniform extent experiment

The official devkitPro/deko3d `source/cmd_bind_common.cpp`, read 2026-11-05,
rounds nonzero graphics and compute uniform-buffer sizes up to 256 bytes before
programming Maxwell. This is source evidence from an NVN-derived implementation,
not a measurement of the game's Switch run. The local recorder keeps nominal
sizes. A bounded opt-in experiment rounds only aligned, nonzero bindings of at
most 64 KiB whose complete rounded range fits a registered physical pool.

The literal `t_uniform_alignment` fixture records an NVN binding, defers a
192-byte update and executes a handwritten fragment shader reading a known
float in the hardware-aligned tail. Baseline: two of 17 checks fail, including
the GPU result. Aligned extent: all 17 pass under API Validation; an already
aligned 256-byte binding is the control. All buffer data and shaders are literal;
no game constant buffers, vertices or other runtime input values are collected.
Game validation is still pending. The earlier safety stop on collecting those
private inputs remains binding.

Additional negative game controls: CPU vertex-format conversion twice, fresh
feedback snapshots on every draw once, and Metal API Validation once all still
showed corruption. Deliberately omitting the four model materials that differed
between the earlier normal/corrupted trace also left corruption in two runs;
missing-model diagnostics are not a correction. Both forced-alias-visibility
runs and their disabled control remained corrupted.

The aligned-extent game pair and its original-extent control all still showed
corruption. The separate bounded-uniform experiment stays off by default: when
a shader's static extent exceeds the binding's physically registered,
Maxwell-aligned range (or that extent is unknown), it lands prior updates and
copies only that valid range GPU-to-GPU into a zero-tailed 64 KiB declaration.
It never reads source bytes on the CPU or exports original buffer data, and
never tests/replaces NaN values. Its literal partial-update and adjacent-data
controls pass 27 checks; without the guard four fail, including the adjacent
literal value reaching the shader. This verifies the chosen host bounds policy,
not the Switch's out-of-range value or the game's executed access. Gameplay
validation remains necessary before any correction claim.


## Additional cold-start controls (2026-11-05, ongoing)

The Maxwell-size alignment control (two enabled, one disabled) remained
corrupted in all three verified Crater entries. The bounded uniform-tail
experiment also remained corrupted: two extent-based and two all-binding
trials. Its synthetic GPU cases passed, but it is not a Crater correction and
its zero-tail policy is not measured Switch behavior. No source uniform
values were read back or logged.

A five-run same-host, same-binary alternation used the complete relaxed base
library three times and the original library twice. Relaxed produced one
normal and two corrupted settled presentations; original produced one
corrupted and one normal. Neither mode is a stable correction. All 636 shader
base keys in the recent original trial had retained sources in the earlier
safe-mode set; generated no-source variants remain a separate limitation.

Three further bounded host-metadata trials were corrupted. Their metadata
includes texture-storage overlap relations (no addresses or contents in the
relation records), including scratch targets of different formats and sizes.
Overlap alone does not prove incorrect alias handling; their ordered use and
required inheritance must be established. A fourth repetition was deliberately
stopped gracefully before a settled Crater observation; it is excluded.

Actual AppKit frontmost activation of the standalone diagnostic executable
failed, so physical window-switch validation remains inconclusive. A private
temporary application wrapper is being tried to make a LaunchServices-owned
test process; it retains the explicit offline sandbox. Its first shell-entry
launch failed with LaunchServices error -10810 and did not run the game.
The earlier scripted physical focus-state comparison remains the only
completed focus regression evidence, not a native app-switch test.

An opt-in entire-view GPU snapshot experiment for layered/mip-base feedback
passed 71 literal synthetic checks under Metal API validation, including mip
and layer pixel preservation and a pending clear. Game trials are pending.
It has no readback of game textures or input buffers and is not a repair claim.

No commits, pushes, releases, user-save replacements, or installation updates
were performed. Experimental renderer changes are uncommitted and archived
privately for later removal unless their relevance is established.


## Reconnection and isolated controls (2026-11-05 local, ongoing)

The local execution connection was lost and subsequently restored. The orphaned
layered-feedback diagnostic host was found and stopped with SIGTERM. Its first
completed trial was visually normal; the second had no presentation observation
and is excluded. A new same-binary enabled trial was severely corrupted, so the
entire-view snapshot is not a verified correction. Its extended literal fixture
executes a real fragment draw through production argument binding after
overwriting the original source, and passes 209 checks under Metal validation.

Three cold entries with bounded metadata during the initial layered HDR passes
were normal; three earlier stable-scene-only metadata entries were corrupted.
This suggests testing startup ordering, but synchronous logging changes timing
and these small cohorts do not establish a cause. The two segment-timestamp
trials and the submission-timestamp control were all normal, so this comparison
does not establish a timestamp-mode repair. The original shader libraries have
not been modified since the start of this investigation.

A separate source archive was built from HEAD, preserving the worktree, with
only focus policy, the separately tested layered-clear correction, a bounded
upload-completion control, and first-use call metadata. Waiting for upload
completion yielded two normal entries. One-draw segmentation and whole-submit
controls both yielded corrupted entries. A six-run on/off comparison is in
progress. No first-use-off-submit-thread or CPU texture-read marker occurred
in the first completed upload trial, so that speculative path has no observed
activation. The upload wait is still a timing control, not a root-cause claim.

Temporary native diagnostic application launches failed with LaunchServices
error -10810, including a direct executable that enforces the offline sandbox
at startup. No game process remained after those failed launches. The native
UI inventory does not expose the standalone game host, so actual window-switch
validation is still incomplete. No security setting was weakened.


## Upload ordering and synchronization publication controls

The isolated baseline CPU-upload-completion on/off matrix completed six
cold entries, all normal (three enabled and three disabled). It does not
establish a correction. With one-draw segmentation, a second same-binary
matrix produced corrupted control, normal CPU-completion, normal GPU-only
event, corrupted control, and corrupted GPU-only-event repeat. A GPU-only
queue event therefore does not reliably correct the scene. These controls
recorded no off-submit-thread first-use or CPU texture-read marker.

Source review identified unsynchronized publication of the sync object's
mode and fence number. A literal test pauses the real HLE function while
obtaining its fence number: the original implementation prematurely reports
ready (7 checks, 1 failure); a mutex publication/snapshot candidate passes
all 7 checks. The opaque 16-byte object layout is preserved. This demonstrates
the concurrent publication failure in the synthetic scenario; it does not
establish the game's API-level ordering or causation. No private inputs or
GPU work are involved in the fixture.

The candidate stays in an isolated source archive, outside the worktree.
Its four game entries were enabled one-draw normal, disabled one-draw
corrupted, enabled one-draw corrupted, enabled default-segmentation corrupted.
Cross-thread synchronization observations occurred, but overlap with a
particular publication was not measured. It is not a Crater correction.

A buffered startup render-metadata comparison is in progress. Host metadata
is held in a bounded 8 MiB buffer during the selected frames and explicitly
flushed after the final presentation observation; this avoids synchronous
log writes during those frames. It still changes CPU work and is not an
unperturbed GPU trace. It collects no uniform, vertex or texture input bytes.

Per-host diagnostic lifetime protection was validated with a synthetic
process: a one-second timeout and loss of its parent both terminate it.
New hosts use a 600-second ceiling, and repeat scripts stop below 3 GiB free.
Native app-switch validation remains incomplete; a standalone minimal
LaunchServices probe also failed before its entry point ran. No user app or
security setting was changed.


## Buffered metadata and ABI controls (2026-11-05 Beijing)

Buffered startup metadata completed two normal entries and one corrupted entry.
The selected initial frames differed only in a sprite instance count that also
occurred in another normal entry. A follow-up pipeline-kind comparison yielded
one corrupted and one normal entry: its first two selected frames were equal
after frame-local identity normalization, including pipeline flags. These are
host records, not proof of identical GPU inputs or execution.

A new literal HDR fixture exercised production Metal 4 pipeline construction,
specialization, actual encoding, native HDR blending and texture sampling.
It passed 530 checks under Metal API validation with no classic fallback.
This closes a synthetic coverage gap but does not explain the game corruption.
Static C1 declaration isolation produced a corrupted entry; it is not a repair.
Image-alias enabled/disabled trials were normal with no candidate allocation
activation, so that comparison cannot establish causation.

The Zelda runtime reserves the NVN command-buffer inline cursor/end fields at
opaque offsets 0x20/0x28; this port's original layout places host bookkeeping
there. An isolated candidate reserves and initializes the fields to advertise
no raw GPU command space. A literal fixture of the actual HLE initialization
and an emulated inline header check passes all 5 checks; the original layout
fails 3 of 5. Static code-pattern matches are not proof that the game executes
this path. One candidate and one original-layout game entry were both normal;
a planned repeat stopped before launch at the 3 GiB free-disk bound. The
candidate remains outside the worktree and is not a verified Crater repair.

Existing atomic API counters observed frequent SetDepthBounds calls but no
CopyCommands, WaitEvent/WaitSync, event commands or QueueWaitSync in that run.
Call counts do not show whether depth bounds was enabled. A separate counter-only
host is prepared to distinguish enabled/disabled state without reading range
arguments. It still performs no depth-bounds implementation.

An app-bundled direct host launch through the offline scratch-save launcher
succeeded and appeared in the native UI inventory. Accessing the diagnostic
app then required explicit Computer Use permission. That request was aborted
after waiting without a recorded affirmative owner response; it is not retried.
No real app/window focus switching was completed. The 600-second diagnostic
guard terminated the host and no orphan remained. Prior scripted physical-focus
state tests remain the only completed focus regression evidence. No security
setting was changed. Crater corruption is still unresolved.

The later depth-bounds counter trial was severely corrupted while recording only
disabled-state calls (zero enabled markers). It also used the reserved inline
fields, ruling out that candidate as a reliable repair. An async-copy-worker-off
trial could not verify city state and lost presentation capture; it is
inconclusive, not a normal/corrupted Crater observation.

After the user's explicit request, diagnostic-app Computer Use access succeeded
and a real city screenshot was normal. Cmd+Tab produced no new recorded focus
transition, so it was not counted. Accessing Finder as a switch target raised an
additional app-specific prompt and eventually returned cgWindowNotFound. No
tests ran during that long tool wait. The diagnostic host exited under its
lifetime guard; process inspection found no orphan. Finder access has no
recorded affirmative owner response and is not retried. A separate same-app
window-key test is possible through the diagnostic search panel; full app
deactivation remains unverified.


## Real window-switch focus validation

The user manually switched away and back under the original notify policy and
reported that the unfocused scene became black. The host recorded real
out-of-focus/in-focus transitions; the post-regain presentation was preserved.
The initial bounded sampler ended before those transitions, so an automated
out-of-focus PNG is not claimed for that original-policy manual trial.

The same native diagnostic binary was restarted with keep policy and another
fresh copy of the same seed save. After the city HUD was verified, the user
repeated the real window switch and explicitly confirmed that it no longer
became black. A three-second bounded presentation sampler recorded numerous
physical-focus2 observations with the normal3D city still visible; a final
native screenshot also showed inactive window controls and normal3D. Physical
focus remains separate from the application's guest focus; the synthetic host
regressions additionally cover input release, background and applet behavior.
This validates the reported desktop key-focus symptom in the tested city
scenario. Crater startup corruption remains unresolved, and this does not
claim universal lifecycle, gameplay, save or release acceptance.


## Command lifetime and background testing follow-up

Further Zelda source review motivated separate recording storage, finished-body
copies tied to control memory, and call-time command copying. Literal fixtures
pass11 and8 checks; a real Metal-validation clear/readback fixture passes5
checks after recording storage growth, recorder finalization and overwriting
the original command storage. These tests demonstrate the candidate's synthetic
behavior, not the game's lifetime contract or Crater correctness.

Call-copy alone encountered an unavailable host list. Finished-copy variants
either failed to obtain presentation or hit a bounded memory ceiling. Combining
them while keeping the old segment allocator exhausted its2GiB segment limit.
An isolated per-recorder growable implementation avoids that allocator. New
contended locks were adjusted to the host's existing blocked-work protocol; the
existing native thread-handoff regression passes. The adjusted candidate reached
city and menu but did not obtain a Crater presentation in the windowed trial.
None of these experimental recording changes is in the worktree implementation.

At the user's request to keep using the Mac, later tests run without DM_WINDOW
or window-top policy and with real audio disabled. The existing renderer can
produce the final presentation into1920x1080 offscreen output. A baseline run
verified city/menu/Crater HUDs and reproduced severe black/white corruption,
including a later presentation, without a desktop window. Pacing and front-end
behavior differ from windowed mode; this is a background graphics control, not
a complete lifecycle or performance comparison. Crater remains unresolved.


## Silent headless controls and further negative results (2026-11-05)

To preserve normal desktop use, final-presentation tests now omit DM_WINDOW
and DM_WINDOW_TOP entirely, set DM_AUDIO=0 and DM_NVN_SHOT_OUT=1920x1080.
The ordinary presentation screenshot path is serviced before the layer check.
Both the unchanged focus/layer host and an isolated full command-lifetime
candidate reached verified city/menu/Crater states without desktop control.
The former was severely corrupted (about60% near-black); private recording,
call-time copying and control-lifetime command copies also remained corrupted
(about86%). Actual final PNGs were inspected. The command-lifetime candidate
is not a Crater repair and remains outside this worktree. Headless scheduling
is not asserted equivalent to windowed pacing or lifecycle behavior.

The existing storage-relation records had24 overlap edges in each selected
bad frame; none of those pairs had interleaved recorded resource-use intervals.
This is consistent with sequential scratch reuse and does not establish
required content inheritance or exclude unrecorded aliases.

A literal native packed-float conversion fixture passed42 checks under Metal
API validation: finite inputs did not become infinity or NaN. Another15
finite HDR additive-blending checks passed, including sums exceeding the
R11G11B10 representable range. These narrow checks do not establish every
Maxwell special-value/blending behavior or the game's operands.

Source review found sampler re-registration immediately releases the previous
sampler object while argument blocks can still contain its GPU resource ID.
An isolated retirement candidate retained it until a completion fence. Literal
ownership checks failed2/3 before and passed3/3 after; a hand-authored GPU
sampling test also used the preserved old sampler correctly. This candidate's
headless Crater entry was nevertheless corrupted (about81.4% near-black,
unchanged15seconds later); no built-sampler re-registration marker occurred.
It is not established as relevant to this game and has not been adopted.

An isolated whole-host AddressSanitizer attempt did not reach game validation.
Its initial reports came from sanitizer-added redzones between Mach-O section
registration entries. Excluding only those entries restored their required
contiguous layout, after which the sanitizer runtime itself failed a64KiB
memory deallocation during startup. These are diagnostic-compatibility limits,
not evidence of a production game heap error. No shader/input instrumentation,
GPU capture, user-save replacement, installation update or release was made.


The full current-worktree correction combination was also rebuilt as a bounded
standalone host. Its first headless copied-save entry was normal. A following
same-configuration matrix gave an existing-host normal control, combined-host
corruption, combined-host normal, combined-host normal. Each verified the
city/menu/Crater HUD and a later presentation; all launchers exited normally.
The combined host is therefore still intermittent, not a repair. In the first
normal run the pending-prior-timestamp, old4096-query-limit, same-storage
feedback-alias and image-family markers were absent. No causal attribution
follows from that normal presentation.

An additional15 literal finite-large-value/zero-source-alpha blending checks
also passed; no finite value became infinity or NaN. These tests leave actual
infinite/NaN inputs and original-hardware behavior unresolved. The OpenGL4.6
arithmetic requirements explicitly exclude non-finite x from the x*0 guarantee;
this does not establish an NVN requirement to replace non-finite products with0.
