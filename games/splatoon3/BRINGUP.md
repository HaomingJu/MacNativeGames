# Splatoon 3 11.2.0 Mac bring-up

Status: input and static survey, an experimental native host and rewriter, and
private offline host experiments. This directory does not build a playable app,
and there is no supported online service.

## Private input checks

- Base application ID `0100C2500FC20000`, CNMT version 0; update metadata ID
  `0100C2500FC20800`, CNMT version 2686976 (input labelled 11.2.0).
- Base and update ExeFS contain `rtld`, `main`, and `sdk`. Their ExeFS hash
  trees passed; NCA RSA signatures were not checked. NSO segment hashes passed
  where the files enabled them.
- The base RomFS passed all six IVFC levels (7,199 indexed files). A private
  BKTR merge of the update passed all six IVFC levels (22,837 indexed files).
  These checks do not claim the authenticity of the input or verify every NCA.
- The SDK reports NintendoSDK NVN 20.5.22. Two primary `.bfsha.zs` resources
  contain BNSH shaders. A static upstream-parser experiment read 2,583 and
  7,082 distinct shader keys within those packages; 37 and 71 respectively
  were geometry-stage keys. The sets can overlap. This exploratory parse used
  a Tears of the Kingdom profile to initialise the parser; it was not a
  Splatoon-specific configuration or proof of Metal compilation, completeness,
  or rendering correctness.

## Isolated host experiment

The independently licensed nxnative reference at commit
`bfc7088152cd509b80ae5df8eac2b5a0580c8214` was built outside this repository
with a provisional profile and rewritten private update modules. Its SDK-wide
rewriter rules matched two instruction sites after checking their original bytes;
the memory behavior they change has not been validated for this game. Some
SDK gates also alter allocation behavior, so this is not an unmodified run.

An initial run failed during SDK initialization when its requested heap plus
module image exceeded the reported application pool. Reporting the observed
module allocation as used memory allowed the next experimental run to enter
the NVN frame loop; the log reached frame 1500 before the intentional 30-second
time limit. This run used an empty shader map, logged missing shaders, and does
not establish visible or correct rendering, playable scenes, save safety, or
stability. The app-pool and address-space settings remain provisional.

The imported rewriter subsequently produced byte-identical private `main` and
`sdk` outputs from the same original update modules as the reference rewriter.
This checks reproducibility of that experiment, not the safety of its patches.

The experiment used a private save directory and an OS process sandbox that
denied network access. This is diagnostic evidence, not an online feature or
an endorsement of the provisional configuration for release.

The host also reported conditional rendering being treated as unconditional.
An optional reference implementation exists, but its correctness for this
game, including asynchronous GPU query results, has not been established.
Compare identical scenes with it enabled and disabled after shaders work;
the empty-map run cannot choose the right setting.

A separate small-sample experiment translated five shaders observed missing in
that boot (one vertex and four pixel shaders) with the reference toolchain;
all five translated and Metal compiled their base and variant libraries. Five
translation queries fell back to default answers. This does not establish
shader coverage, correct bindings, or correct images; the generated binaries
and game-derived mappings remain private.

Using a provisional Splatoon profile, a subsequent scan of the extracted update
RomFS and `main` produced 27,275 unique shader entries, including 120 geometry
and 86 compute shaders. Its map contains all 244 unique missing shader keys
reported by the time-limited boot. A scan is not proof that every runtime
shader has been found or that any shader's translation is correct.

A partial build of those 244 observed keys reported 244 successful translations
and no failed variant compilation. It also reported 241 unanswered queries
using default answers and additional unanswered texture-handle queries.
The partial output has no full-library stamp. It must not be treated as a
complete or validated shader library.

An isolated 30-second run of the imported host using the partial libraries
reached frame 900 and then stopped on the diagnostic time limit. It logged a
texture-type mismatch, unconditional conditional-render handling, an invalid
color clear target, and missing full-build metadata. There was no visual or
gameplay verification. These results must be investigated before release.

The local texture-view change passes a synthetic Metal API Validation test
covering GPU sampling, level and face offsets, swizzle, caching and rejection
of an incompatible backing texture. A later isolated run using the imported
rewriter and host did not report the earlier texture-type mismatch, but it
encountered a different shader absent from the partial library and retained
the conditional-render, clear-target and full-library metadata warnings. This
is not a visual comparison or proof that the game's rendering is correct.

An instrumented private host observed color clears for slots 0–2 while the
preceding render-target binding had only slots 3–7 populated. The recording
path received null texture pointers for the empty slots; this is not evidence
that replay lost those bindings. Whether these clears should be suppressed by
conditional rendering or are harmless for unbound attachments remains open.
With the experimental conditional-render implementation enabled, some of the
empty-slot clears were skipped but others still reached the invalid-target
path. This only records the host implementation's behavior, not Switch GPU
semantics; enabling that option is not established as a fix.

In a subsequent 75-second isolated run using the partial shader library, the
host logged frame 3300 before the intentional timeout, but screenshots at
frames 300, 600 and 900 and a later requested frame were black. Multiple shaders
were reported missing. This test did not reach a visually verifiable menu, so
it does not demonstrate working input or playable game content; the incomplete
shader library and other rendering warnings prevent attributing one cause to
the black output.

Three shaders reported missing in these runs were then translated in a separate
private experiment and added to a copy of the partial library. In a 50-second
offline rerun, those missing-library reports did not recur, but screenshots
at frames 300, 600, 900 and 1500 remained black. Conditional rendering, clear-target and
partial-library warnings remained. The full build and visual diagnosis are
still necessary; this is not a supported playable configuration.
An additional run capturing the host's presentation pass at 1280×720 also
produced black screenshots at frames 300 and 900; this does not by itself
identify which earlier rendering stage failed.

The subsequent full offline translation reported 27,275 of 27,275 shaders
successful, no failed variant compilations, and generated matching library,
`c1_full` and `cb_extent` stamps. The build also reported 27,069 successful
shader records without an answer-table entry, for which any queries use defaults,
plus separately counted unanswered texture-handle notes. These categories can
overlap, and the query summary prints only the eight most common categories.
An independent read-only pass over all 27,275 matching base reflections found
4,065 missing-texture-type notes that selected 2D, zero missing-image-format
notes, and five translator notes. These are note counts, can overlap with the
no-facts records, and do not include defaults that the translator did not log.
The build also reported 98
shaders whose c1 bounds were not proven, and five unresolved storage-write
translation warnings in one vertex shader. A reported success is therefore not
a correctness or coverage guarantee. A further isolated 50-second host run
using this full stamped library reached frame 1500, but its captured presentation
frames 600, 900 and 1500 were black; conditional-render and empty color-target
warnings remained. The time-limit signal was intentional. Gameplay and save
safety have not been established.
In a later offline windowed test with a new isolated save, character and
companion creation completed and the opening tutorial responded to camera
movement, camera reset and walking. The run remained at the swim-form tutorial
after several inputs and stopped at its 600-second diagnostic limit. A
subsequent launch using the committed isolated save returned to character
creation; it exited cleanly, but this does not establish whether a later
checkpoint would persist or whether tutorial progress was expected to save.
In a third offline run, the input script held ZL and forward while the
character appeared over ink; the image changed, but the swim instruction did
not advance. The control log confirms the script received ZL and forward,
not that the guest consumed those values or that the location had swimmable
ink. This is an unresolved test, not proof of a control defect.
A subsequent private, time-limited diagnostic logged actual guest Npad reads
with ZL and forward held, followed by zero values after release. A screenshot
captured during the hold showed the character submerged with an ink gauge;
the character was displaced after release. The view and position changed
during the test, so this is evidence of input and visible swim response, not
proof of collision correctness, tutorial completion or save persistence.
Continuing the isolated tutorial along the visible ink path later advanced the
on-screen instruction to the next objective. This shows the earlier persistent
swim instruction alone was not evidence of a stuck tutorial. A committed
gameplay checkpoint and reload remain to be tested.
The same isolated offline tutorial continued to a shooting exercise: firing
made two visible targets disappear and left ink on the ground; a third target
disappeared after jumping while firing. The game then continued to guide the
player along the route and displayed a wall-swimming instruction. This run
ended at the diagnostic time limit without a later observed save commit. These
observations do not establish visual equivalence, later gameplay stability, or
successful save and reload.
A longer isolated offline run recreated the tutorial, crossed two inked walls,
passed jump and grate traversal instructions, and visibly covered some enemy
ink with the player's ink. It continued responding to movement and shooting
through the observed scenes. The supervisor sent SIGTERM at its preset limit
and the host logged a graceful exit. Only the initial save commit was observed;
this does not establish that later tutorial progress is expected to be saved.
Another offline test started from a copy of the existing test save, completed
character and companion creation, and reached movement, shooting and wall
climbing exercises using live inputs. It ended at the 30-minute diagnostic
limit without a host crash marker. One save commit was logged; restarting from
a further copy of that run's committed save returned to character creation.
This does not establish whether the tutorial should have reached a persistent
checkpoint or rule out a game save integration problem. The original test save
was not replaced, and later gameplay and the previously reported crash remain
unverified by this run.
A source comparison for the private gameplay host found only disabled input
diagnostics and an unused screenshot command differing from the worktree's
runtime, aside from newly added test files. This is still an experiment using
private rewritten modules and the experimental conditional-render setting,
not verification of a release build.
A synthetic host regression using four fresh processes passed: a committed
value survived restart, an uncommitted change was discarded, a second commit
survived restart, and an injected write failure preserved the prior commit.
This exercises the host save mechanism on temporary data, not the game's own
save or a gameplay checkpoint.
A user-operated offline diagnostic run exited with status zero and no host
crash marker. Its log contained one early save commit, a missing pipeline
prewarm seed and an invalid color-clear target warning. A successful exit and
commit do not establish that the user's later progress was saved or reloads;
the visual effects of the clear warning are also not established.
Two later user-operated offline tests both ended in the host's explicit abort
when host-lent NVN command segments reached the 1 GiB safety cap. In one run
the allocation grew rapidly within a single frame; in the other it rose
quickly over multiple frames. Both logs showed a focus change shortly before
the rapid growth, but timing alone does not establish causality. The logs do
not establish whether the accumulation came from unknown segment origins,
known origins that were not reclaimed, or unusually high command production.
There is no evidence that the requested Chinese language directly caused this
failure; the preceding English run also borrowed host segments.
Three later user-operated tests with the private aggregate instrumentation also
reached the 1 GiB cap. In each final sample all 4,096 busy segments had known
origins and were classified as established-recording segments; 490, 561 and
915 reclamations had occurred respectively during those runs. These counters
show that some reclamation occurred, but not why the remaining segments stayed
busy or whether excessive production or incorrect lifetime tracking caused
the growth. No causal relationship with focus changes has been established.
In a later 2 GiB experiment one user-operated session reached the cap and
aborted; another exited without a host crash and committed twice. The player
reported severe black-and-white scene rendering. Restarting from an isolated
copy of that save restored post-tutorial progress, and an offline test
independently reproduced the visual corruption in the Crater. Captured
intermediate render targets were already abnormal before the final window
presentation; target reuse prevents identifying the first faulty pass from
end-of-frame captures alone. A texture-type mismatch logged elsewhere was not
observed in that frame's captured pass records and is not established as its
cause.
Across separate runs from the same save, one older host with the independent
unwritten-attachment optimization disabled produced a normal-looking Crater
view; its default mode produced severe corruption. A same-process toggle back
on did not immediately reproduce the issue. A host rebuilt with the invalid
unwritten DontCare decision removed still produced corruption by default,
while disabling the associated diagnostic branch produced a normal-looking
view. Disabling deferred uniform updates in a further default-branch run did
not eliminate corruption. These experiments show a timing- or state-sensitive
association, not a proven root cause or a graphics correctness guarantee.
The render-pass ledger also had an independent capacity error: eight color
attachments plus depth and stencil require ten records, but the array and
lookahead scratch space held only nine. The corrected capacity passed synthetic
initialization and lookahead checks, including an AddressSanitizer negative
control that detects the old nine-entry overflow. Two private runs of the fixed
host from the same copied save produced one normal-looking and one corrupted
Crater view; both logged a maximum of eight attachment records. The overflow
is therefore a real defect but was not observed in those runs and has not been
established as the cause of this graphics corruption.
In a separate paired diagnostic of the affected Crater view, the scene's
RG11B10 floating-point target contained NaNs in about 85% of pixels during a
corrupted run, versus none in one normal-looking run. A private GPU-ordered
copy immediately before a selected pass and another copy after it were
byte-identical in the corrupted run, with NaNs present in both. The same
paired capture also ran in a normal-looking session. This points to an earlier
writer or resource state in the captured run, but the extra copies and barriers
can affect timing and do not establish the original source of the invalid
values. The capture technique passed an independent synthetic order/preservation
test; it remains a private diagnostic, not a production change.
A second private diagnostic captured the same texture after a late pass and
before a later pass in the immediately following frame, checking object, serial,
format, extent and subresource. In an abnormal run both copies contained NaNs
in about 89% of pixels and were byte-identical; one normal-looking run had no
NaNs in either copy. The tool commits and waits for GPU work, so these results
show persistence across the observed interval but do not establish the first
writer or prove the behavior is independent of diagnostic synchronization.
An additional bounded private cold-start probe associated the affected scene
target with an observed texture instance. Its first observed Load-before and
pass-after snapshots were entirely zero in one normal-looking run and one
later corrupted run. In each case the two raw snapshots matched byte for byte.
This places the corrupted run's NaNs after the early observed point, but does
not identify the operation that produced them or rule out unobserved aliases;
the diagnostic adds copies and GPU synchronization.
A subsequent private temporal probe sampled the same target at 16-frame
intervals during the transition into the Crater. Two successive snapshots had
no NaNs and were byte-identical; the following snapshot contained NaNs in
about 53% of pixels. The window was still on a loading screen at the capture,
and a later view of the Crater looked normal. The observed invalid values can
therefore be transient and are not by themselves proof of the cause of the
visible corruption. Several draws could have written the target during the
interval, and diagnostic copies and synchronization can affect timing.
In a further private run a bounded GPU-ordered probe observed the same target
change from finite values before a single-draw pass to non-finite values in
about 97% of its pixels after the pass. A later screenshot in that run showed
the reported black-and-white Crater corruption. The probe's extra copies and
periodic waits affect execution timing; the source textures and other shader
inputs were not captured at the draw, so this observation neither identifies
the first invalid input nor proves that the draw alone caused the later image.
An independent synthetic Metal test showed that the default floating-point
mode used by this private full library can fold `x/x` to one even for zero,
infinity or NaN inputs, whereas the tested safe mode preserves the NaN. This
is a real semantic difference, not yet evidence that changing a game shader's
mode fixes the observed rendering.
An isolated A/B experiment rebuilt the two shaders used by that observed draw
with safe floating-point mode; the corresponding original-mode libraries were
first reproduced byte for byte. Both versions loaded and the draw appeared in
each sampled session. The baseline session looked normal, while the safe-mode
session still showed black-and-white corruption. Because the symptom is
intermittent and the experiment changed only two shaders, this neither proves
safe mode makes the output worse nor rules out issues in other shaders; it
does show that this limited change alone does not reliably fix the scene.
In another private run, a GPU-ordered capture tied to the same shader pair
recorded the actual RGBA16Float input, the target before and after a single
draw, and its bound index and vertex sources. About 41% of input pixels had a
NaN RGB component before the draw. The target already had 6,341 NaN pixels
before it and about 864,000 afterwards; a later screenshot in this run showed
the severe black-and-white scene. The input's invalid values predate this
draw and are consistent with propagation, but a single capture cannot prove
the origin or rule out other contributors. This diagnostic synchronizes and
copies resources and can alter timing.
In a later stable-scene run, the previously investigated transition shader
did not appear in 120 recorded frames. A different 21-draw pass cleared and
produced the half-resolution input for the same downstream shader. A private
GPU-ordered capture verified that the stored target and the downstream bound
input matched byte for byte and contained no RGB NaNs or infinities in one
frame. A later screenshot in the same session still showed black-and-white
corruption. The screenshot was not synchronized to the captured frame, but
the result shows why the earlier transition NaNs alone cannot establish the
cause of the persistent visual defect.
In another stable-scene diagnostic, the full-resolution floating-point target
already contained NaNs in about 84% of pixels before the downstream draw;
the sampled half-resolution input contained none, and the NaN count was
unchanged after that draw. A later screenshot in the session was black and
white. The next recorded frame used Load/Store for the full-resolution target
in several earlier passes, but those records alone cannot identify the first
writer or rule out unobserved aliases. This points investigation toward earlier
full-resolution writes and cross-frame contents; it does not prove causation.
A private ordered probe sampled every observed Store of that full-resolution
target across two stable-scene frames, including multi-attachment passes. In
each frame a seven-draw pass changed roughly 346,000 finite pixels to NaN,
and a later full-screen pass changed roughly 28,000 more. An earlier pass
restored some pixels to finite values; most of the first pass's newly invalid
pixels overlapped that restored region. The captured frame-end contents were
identical to the next captured frame's first pass output. These snapshots
show a recurring sequence in the instrumented run, not which draw, input or
blend operation causes it; GPU copies and synchronization can perturb timing.
A follow-up private probe split one matching pass at its draw boundaries,
while preserving the active visibility-query slots. In one captured frame
the first ten draws left the color target byte-identical; the next two changed
about 293,000 and 148,000 finite pixels to NaN respectively. Metal synthetic
controls checked color, depth and visibility behavior for selected split
sequences, including rejection cases, but do not establish equivalence for all
game states. The run does not yet distinguish invalid fragment outputs,
sampled inputs or blending, and its extra passes and synchronization can
change timing.
A further instrumented run captured the actual shared half-resolution input
immediately before those two draws. The two input snapshots matched byte for
byte and each had NaNs in about 77% of pixels; the full-resolution target
gained invalid pixels after each draw. The recorded pass dependency indicates
that the input is produced from the full-resolution target in an earlier
stage in the next recorded frame, not in the captured frame itself. In the
captured frame the input NaN mask exactly matched whether each corresponding
2-by-2 region of the earlier full-resolution snapshot contained a NaN. This
is strong correlation, not a direct capture of the input's production. It is
consistent with a feedback path that propagates invalid values,
but does not identify the first source of those values or prove how the
shaders sampled individual pixels. Binding and ordering were checked for the
captured run; the probe still adds copies, pass splits and synchronization.
A subsequent same-frame GPU-ordered probe captured the full-resolution input
immediately before the half-resolution production pass and the latter's
output immediately after Store. The former matched the later full-resolution
snapshot byte for byte; the latter matched both downstream input snapshots.
In that run the half-resolution NaN mask exactly matched whether each 2-by-2
region of the full-resolution input contained a NaN. The paired snapshots
confirm that the observed invalid values passed through this producer and
were fed back to the later draws. They do not identify the first origin of the
invalid values, and the instrumentation can alter timing.
A private observation-only experiment replaced each of the two sampled inputs
with an independent, byte-identical copy for one draw, then restored the
original argument block. Both actual bound inputs and their copies matched
byte for byte; a same-frame tone-pass output was captured after Store. Each
input contained NaNs in about 401,000 of 518,400 pixels, and a later screenshot
showed the black-and-white scene. This validates the observed copy and binding
path, not whether changing the invalid values would repair the output; the
capture is limited by added synchronization and potential unobserved access.
In a separate isolated single-frame intervention, the two draws sampled
independent copies with only NaN channels replaced by zero; the source
texture matched byte for byte before and after each draw. Unlike an earlier
black-scene observation, neither draw added NaNs to the full-resolution
target, although that target already contained about 1.4 million invalid
pixels beforehand. The runs used different frames and sessions, and the
intervention can change color, depth, discard and visibility results. It
supports propagation through these inputs but neither identifies the initial
source nor repairs the existing invalid target contents; it remains private
diagnostic code.
An isolated transition probe observed a matching half-resolution pass clear
to finite values and then Store NaNs in 128,590 pixels after one draw. Two
captured floating-point texture inputs were finite; other input types and
later draws are outside the capture. One fragment constant buffer had a
432-byte bound range, while static shader code included potentially larger
indexed accesses. A synthetic Metal test showed that this host can read the
underlying buffer beyond the nominal bound range, but the executed indices
and the original platform's out-of-range behavior remain unverified. Neither
the static accesses nor this single observed pass establish the root cause.
A later comparison used the same rebuilt diagnostic host, configuration and
shader library for three tutorial frames and three black-and-white Crater
frames, each from a separate copied save. The tutorial frames recorded 43
passes each; the Crater frames recorded 53. The tutorial had one observed
960x540 RGBA16Float color pass per frame; the Crater had four, including one
with 21 recorded draws. The final Crater color-processing pass also sampled a
small 3D texture absent from the tutorial samples. Both scenes shared the
main full-resolution and multilevel post-processing chain, and the fragment
shader associated with an earlier transition NaN was also recorded in the
normally colored tutorial. These counts are host log observations; camera,
game state and screenshots were not synchronized to the sampled frames. The
new stages are differences to investigate, not demonstrated causes: in an
earlier diagnostic the Crater's 21-draw half-resolution output was finite,
and its full-resolution target had NaNs before the final processing pass.
A separate synthetic Metal test on the development Mac examined the observed
source-alpha blend configuration without game inputs. A fragment with infinite
RGB and zero alpha produced RGB NaNs in both RGBA16Float and RG11B10Float
targets with blending enabled; without blending it produced infinity. Finite
inputs and a finite nonzero-alpha blend passed their controls. This confirms a
possible route through the host blend stage, but it does not show that the
game's fragment produced infinity or establish the original GPU's behavior.
Another synthetic fragment produced infinity from a zero base and negative
exponent using log2, multiplication and exp2, after which zero-alpha blending
produced NaN; finite controls passed. The game's actual branch and input
values remain unverified.
Separate resource-lifetime tests found that a pool invalidation could leave a
fitted texture view cached, and a handle-pool snapshot built during the gap
between pool removal and descriptor invalidation could retain an old resource
ID. The implementation now drops all cached views and advances the registry
generation when an invalidation changes a descriptor; synthetic tests cover
snapshot invalidation, re-registration, late replay and deferred GPU holding.
The tests include deliberately premature pool invalidation as host stress, not
as a claim about valid guest behavior. A rebuilt private host still showed the
black-and-white Crater scene; this fix is not established as its cause.
Two tutorial frames were captured with per-draw diagnostics: no occurrence of
the vertex shader with unresolved stores was observed among 1,315 draw records
or their recorded bindings. This limited sample does not cover other frames,
draw paths or later gameplay and cannot establish that the shader is unused.
In a later isolated run using the full library and the host's existing
experimental conditional-render implementation, presentation captures showed
the opening scene and character style selection. In a separate new save, one
confirmed A press advanced from style selection to tone selection. The tests
were offline, limited in time, and did not establish later gameplay, full
conditional-render correctness, visual equivalence, or save reload behavior.
The empty color-target and missing pipeline-prewarm warnings remained.
The experimental game profile now enables that existing conditional-render
path; a rebuilt independent windowed host reproduced the selection screen.
Synthetic replay tests passed 15 checks on conditional clear and draw dispatch,
but do not establish GPU occlusion-query semantics. The shader library used in
the experiments was generated with the prior profile, so its inputs stamp must
be checked or regenerated for the changed profile before any distribution.
A private translator-source experiment reproduced both zero-candidate writes
and partially unresolved Phi branches using synthetic IR; the reference can
silently omit the latter. A diagnostic guard rejected unresolved stores and
atomics while keeping tested resolved candidates, with nine synthetic checks
passing against both the baseline and guard. This is not part of this port and
does not recover the missing writes or validate GPU address, alignment, atomic
or unresolved-load behavior. The log audit cannot detect every silent case.
An independent review found another failure path when storage-buffer bindings
are exhausted. A revised private guard rejected direct and multi-target writes
and atomics in four synthetic IR exhaustion cases that the baseline reduced to
no-ops, and retained the prior checks; a flag-bearing Store case brought the
synthetic total to fourteen. This remains a fail-closed proof of
concept, not a repair of the shader's memory semantics or a validated game build.
The affected shader's private IR trace includes storage-buffer and vertex-input
reads in its unresolved address calculation; no constant-buffer base was
proven. The host maps guest pool ranges to Metal addresses on the CPU, which
does not justify directly casting an unknown guest address or guessing a
binding in the shader. A possible runtime address table would require separate
GPU tests for address bounds, residency, aliasing, lifetime, synchronization
and atomics before it could be considered a fix.
A separate 65-second offline test with the Mac window explicitly enabled
created an AppKit window and reached frame 3600 before the intentional timeout;
presentation captures at frames 300 and 900 were black. No software-keyboard
call appeared in the log, but this does not rule out all system UI. The game
committed once to a new isolated save directory; that does not establish save
correctness or reload behavior.
In a further private trace of one rendered frame, the final fullscreen draw
sampled an intermediate color attachment that had been cleared to zero in
earlier passes; the trace showed no draw into it after its last clear and before
the sample. This describes the observed host command order only. Whether the
clear, the lack of a subsequent write, or an earlier stage is wrong remains to
be determined against the intended GPU behavior.
In a separate private capture of one frame, snapshots immediately after the
last draw to that attachment and after its last clear both contained zero RGB;
the raw RGB10A2 values confirmed the draw already produced zero RGB, with alpha
changing across the clear. This rules out the last clear as the sole origin of
black RGB in that observed frame; it does not establish correct alpha handling
or correct behavior in other frames.
Private snapshots of the two sampled upstream attachments also contained zero
RGB after their respective recorded draws. A separate run had different
global pass numbers, but its frame-local pass order, attachment roles and
shader dependencies matched. These observations do not establish why the GPU
outputs were zero; depth, blend, shader inputs and default answers remain to be
investigated.
A later private diagnostic recorded the shader's CPU-side inputs and a
readback of its bound texture in the same frame. The texture's mip 0 contained
nonzero values, but the readback was at frame end, the sampler can select
other mip levels, and CPU-side uniforms are not necessarily the GPU's effective
bindings. This does not establish the actual sample or cause of black output.
A private diagnostic replaced one fragment shader with constant output and
captured its direct color target after the pass. The draw was encoded with
blending enabled, yet the captured RGB was zero. This diagnostic does not
distinguish absent fragment coverage, blend state, pipeline state, or capture
timing, and the temporary shader replacement is not part of the port.
An isolated follow-up used a synthetic Metal control for the same color format
and blend operation, then captured the directly bound game target after the
matched draw. With the diagnostic constant fragment and original vertex shader
the target contained zero RGB; replacing only the vertex function with a known
fullscreen output produced nonzero RGB across the target. The final presented
screenshots remained black in both cases. This supports investigating vertex
output and coverage, but does not establish that the original geometry should
cover the target or identify the downstream reason for the black presentation.
The second instance batch had different counts in the two runs, so their game
state and timing were not identical; the comparison is not a hardware reference.
With the full library, a later private GPU diagnostic re-ran the first,
middle and last instances of two observed draws before the original draws.
Each sampled instance's four clip-space positions lay beyond one common x or
y clip plane with positive w, so those six instances would not cover the
target under the host's output. The diagnostic changed GPU timing, samples
only six instances and is not a hardware comparison; it does not establish a
vertex translation error or explain the black screen.
An additional offline run with filesystem diagnostics recorded successful file
opens as well as missing-content probes. The missing file paths were absent
from the privately verified RomFS index; none established a file present in the
index but lost during extraction. The log does not prove every failed probe is
optional, nor does it rule out missing empty directories or platform services.
In that run, the merged image's full SHA-256 matched its previously recorded
value, while most missing paths were under model resources and many had debug
or development names. The guest continued opening other files and presenting
frames after the last logged miss. This makes an extraction omission less
likely for the indexed files, but does not prove the missing paths are optional;
the IVFC tree was not recalculated during this follow-up.
The experimental RomFS extractor's internal function later completed once with
the observed private base and update inputs. All 22,837 resulting file entries
matched a separate verified extraction byte-for-byte. Both views came from the
same inputs, so this is not an authenticity check. A later private single-byte
corruption of a known-read encrypted update data block caused the pinned
extractor to fail during integrity verification before producing a completed
manifest, while source inputs remained unchanged. This covers one data path;
automated wrapper-level corrupted-NCA testing remains outstanding, and the
user-facing extractor is disabled.
In a separate offline run the host mounted that DMROMFS1 image read-only and
entered its frame loop, but the frame-900 presentation capture remained black.
This establishes basic image access, not correct rendering or gameplay.
Repeating the direct-target comparison with the full stamped shader library
again produced zero RGB with the original vertex shader and nonzero RGB with
the temporary fullscreen vertex shader; both final presentation captures were
black. The first instance batch matched, but timing and other draws could still
vary. This establishes that the observed coverage difference persists with the
full library, not that the original geometry or vertex translation is wrong.
A private investigation tested whether Metal fast math folds the translator's
`isnan()` texture-coordinate guards, which would explain the black-and-white
Crater if a computed UV became NaN and the guard that substitutes zero were
folded away. All 28,010 base shaders were recompiled with
`-fmetal-math-mode=relaxed` into a separate same-chain library; the recompiled
libraries differ from the originals, and both load under the existing host.
This negative result rejected the hypothesis. In the fragment shaders that
earlier diagnostics associate with the transition NaNs, the guard already
survives in the original library: `isnan()` lowers to integer comparison
(bitcast, absolute value, unsigned compare against the exponent mask) rather
than a floating-point compare, so fast-math flags cannot fold it, and the
function attribute records `no-nans-fp-math=false`. Relaxed mode only replaces
the `nnan`/`ninf` flags on floating-point arithmetic; it does not alter these
guards because the guards are not folded. A full-library relaxed-versus-original
A/B at the Crater was inconclusive for a separate reason: the automated menu
driver landed on an intermediate scene (saturation about 13) rather than the
severely corrupted one, and screenshot saturation is too lossy a proxy for the
underlying NaN count. This does not rule out relaxed mode changing some other
shader; it shows the sampled guard mechanism does not explain the observed NaNs.
The blend route that produced RGB NaNs from infinite RGB and zero source alpha
(BRINGUP synthetic evidence above) is independent of math mode and remains a
live candidate for the first invalid value.
A disassembly comparison then closed one remaining ambiguity: the tone-mapper's
`_436` coordinate guard (`select(_436, float2(0), isnan(_436))` before the
`gather`) lowers to the same integer form (`bitcast`, `and`, `icmp ugt`,
`select`) in both the original fast library and the relaxed overlay, so the
guard is preserved either way. The reference chain's `ios_metal.py` does add
`-fmetal-math-mode=relaxed`, but its rationale there is to keep the `precise::`
functions from dropping NaN handling on the iPhone GPU backend; the Splatoon 3
tone-mapper does not wrap its unguarded reciprocal / rsqrt / log2 in `precise::`,
so relaxed mode cannot reach those operations. The relaxed overlay is therefore
not expected to change the corrupted output, matching the observed null A/B.
A synthetic Metal probe replicated the localized tone-mapper's NaN-candidate
chain under both the default and `-fmetal-math-mode=relaxed` compile
conventions. The normalizing chain `z * rsqrt(x*x + y*y + z*z)` produced NaN
for a zero vector in both modes, byte-identically; the unguarded reciprocal
`1.0/x`, `log2(0)`, and `exp2(log2(x)*y)` for x=0 behaved identically too.
For these synthetic inputs, the relaxed flag did not remove the NaN: it preserved
`0 * rsqrt(0) = 0 * inf = NaN` and `1/0 = inf` regardless of math mode, and the
tone-mapper's `_338` (a sum of three squares, non-negative) reaches zero
exactly when its three normalized-vector components are all zero. Together
with the earlier finding that the `isnan()` guards already survive fast math,
this provides evidence against relaxed math as a repair for the tested path,
not a localization of the game's first NaN or exclusion of all math-mode effects.
A private pass-log localization then identified the two full-screen draws that
BRINGUP's ordered probe observed changing about 293,000 and 148,000 finite
pixels to NaN. In the corrupted run `pw890rey` the pair
(vs `b6907cdf19f3d9ef`, fs `c988bdb4de13c1ad`) draws twice per frame into the
1920x1080 RG11B10Float target (format 92) with blending enabled, and appears
nine times; the same fragment key appears zero times in the normal-looking run
`zfdk7pbg`. The fragment shader is the scene tone mapper: it samples the scene
with an `isnan`-guarded gather, then applies unguarded reciprocals
(`1.0 / _238`, `1.0 / _240`, `1.0 / _200`, `1.0 / _122`) and a
`log2`/`exp2`/`rsqrt` tone curve before writing `float4(rgb, 1.0)`. The input
path carries an unguarded `1.0 / in.w` perspective divide. The recorded blend
state is `blend=0xff` on a floating-point target. Synthetic tests demonstrated
an inf-and-zero-alpha route to RGB NaN for the tested blend configuration;
they do not establish that those operands reached the game's blend unit.
These are static observations of recorded draw state: they do not capture
shader inputs, prove a divide-by-zero fired, or establish the first NaN origin.
The localization depends on a pass log whose extra recording perturbs timing.
The same blend-state implementation is present in the reference
`dm/gfx/nvn/nvn_mtl.m`; that source comparison alone does not exclude a runtime
binding, state or translation divergence.

**Historical synthetic measurements, not a game root-cause result:** on this
Mac, `select(v, 0, isnan(v))` replaced NaN with 0 in both default and relaxed
compilations, and `precise::clamp(NaN, 0, 1)` and `fast::clamp(NaN, 0, 1)`
returned 0. Those results apply to the tested configurations, not every shader
or backend. The historical AIR inspection retained `fdiv` then `fmul` for
`_88 = _40 * _46`, with `_40 = in.m_27.w` and `_46 = 1.0/_40`, in both math
modes. Synthetic `w * (1/w)` produced NaN for zero or infinite w. A finite,
nonzero negative w does not itself make this expression NaN; finite arithmetic
can still have range and rounding limits.

The historical data-flow hypothesis passes through
`_232 = precise::clamp(_230, 0, 1)`, `_236 = log2(_232)`,
`_316 = _236 * _m0[9].w`, and `_334 = exp2(_316)`. If `_232` is zero and
gamma is finite, this chain conditionally yields zero for positive gamma,
infinity for negative gamma, and NaN for zero gamma. If the subsequent addends
and clamp results have the assumed values, `_362 = fma(_352, _348, -_352)`
can then produce NaN. Historical synthetic probes measured
`fma(0, +inf, 0)` and `fma(0, -inf, 0)` as NaN, byte-identically in fast and
relaxed modes. This is a conditional arithmetic route, not evidence that
`_362` was the game's first NaN producer: actual operands, other paths and
earlier producers remain unestablished. The historical null math-mode A/B
does not by itself close the translation or math-mode questions.

Ryujinx's `EliminateMultiplyByFragmentCoordW` in `Optimizer.cs:305-360`
matches `(input * FragmentCoord.w) * (1 / FragmentCoord.w)` and replaces it
with `input`; it is not a general `w * (1/w)` fold. The reported user-defined
locn0 operand does not satisfy that specific pattern.

**Historical interpolation measurement:** a synthetic vertex → fragment
`user(locn0)` probe with perspective interpolation and `m_25 = gl_Position`
reported positive, smooth fragment varying w for its tested triangle, with no
NaN in `w * (1/w)`. It did not establish behavior for all clipped geometry.
Negative or zero-crossing vertex clip w does not imply that a surviving
fragment's varying w is zero: clipping, primitive survival and interpolation
must be considered separately.
Historical inspection reported vertex output `m_25 = gl_Position` at locn0
(`vs_shader.bin#1839`) and fragment SPH imap
`x=Perspective y=Perspective z=Unused w=Perspective` (header word `0x8a`,
`ps_shader.bin#7856`), with Metal `center_perspective` and AIR
`air.center`/`air.perspective`. Header qualifier support and emitted qualifiers
do not prove complete Maxwell IPA, stage-interface or backend semantics.
The prior mapping from `_4148` to an FMZ instruction was guessed and is
withdrawn; it must not be used as evidence.

Historical Maxwell/PTX references motivated comparison of zero-times-infinity,
logarithm, saturation, FTZ and FMZ behavior. Agreement on selected arithmetic
cases does not prove faithful translation of the full shader, exclude a
translator bug, or establish that the Switch encounters the same inputs.
Neither a game first-NaN producer nor Switch runtime triggering is established.
The historical 192-vertex indexed triangle-list draw and nine-versus-zero
fragment-key occurrences are recorded state/counts, not proof of scene-dependent
degeneracy. No further private inputs were collected for this hypothesis.
Raw uniform bytes read from `u->addr` would not necessarily represent the GPU
binding: `nvn_mtl.m:7098-7111` can select deferred-update shadow GPU storage
before the raw CPU-address dump. That dump is not ground truth for executed
operands. The prior safety stop remains binding: do not collect constant
buffers or vertex streams, enable raw dumping, launch a capture, or bypass it.

### FMZ emitter omission: source-supported, game relevance unresolved

The translator decodes `enum Fmz { Ftz = 1, Fmz = 2 }` in `InstDecoders.cs`
(bit 44 for FMUL / 53 for FFMA), but `EmitFmul`/`EmitFfma` in
`InstEmitFloatArithmetic.cs` do not read that modifier; they call
`FPSaturate(FPMultiply/FusedMultiplyAdd(...), sat)` with the saturation flag.
This source-supported omission warrants synthetic regression testing; it is
not yet a verified Splatoon 3 fix or an excluded cause.

**Historical, unverified candidate-word census:** a linear 8-byte scan reported
17 `FFMA.FMZ` matches. Excluding three reported scheduler-word matches
(`#62@0xf80`, `#669@0xa80`, `#670@0xf80`) left 14 candidate words. These counts
are not counts of decoded, reachable or executed instructions. The earlier
claims that all remaining matches were data and FMZ could not affect this game
are withdrawn. Location after the last linearly observed `Exit` and apparently
undefined source registers (e.g. `R171`/`R226` in `vs#2251`) do not prove data
or unreachability. No complete control-flow graph was established.
`Decoder.cs` handles predicated/conditional Exit, direct branches, calls,
push/merge control flow and BRX target discovery; a linear Exit cutoff is not
equivalent to that decoder. Historical FTZ/FMZ classifications likewise do
not establish the modifiers on executed paths. FTZ concerns denormals rather
than being a general NaN repair.

**Next permitted experiment:** use only synthetic, non-sensitive triangles
with independently controlled clip position and user varying w. Compare
positive, finite negative and zero-crossing vertex clip w; record surviving
fragment counts and aggregate varying-w/NaN results with perspective and
nonperspective interpolation. Keep compiler configuration fixed and account
for clipping and absent fragments. This tests Metal interpolation conditions,
not game operands, full Maxwell IPA equivalence, or the Crater root cause.

The standalone `runtime/gfx/tests/t_perspective_clip_synthetic.m` now covers
three finite-coordinate fixtures with explicit perspective interpolation,
nonblended RGBA32Float output, coverage markers and checked GPU readback.
The initial local Metal-validation run passed 64 checks: positive unequal-w
vertices covered 4,608 pixels; mixed-sign vertices covered 10,070 pixels with
positive finite varying w and no zero-w samples. Both satisfied
`varying.w * fragment_position.w ≈ 1` (tolerance `2e-4`). All-behind vertices
covered no pixels; cleared zeros were not treated as fragment values.
This is a synthetic counterexample to the claimed sign-crossing implication,
not a game visual fix. Nonperspective and exceptional-input cases remain untested.
The full Metal `make .../gfx/tests check` run passed, including this test.
The system Python unittest run did not pass: 72 tests were attempted with three
errors (two missing `cryptography` imports and one synthetic rewriter subprocess
failure). No Python implementation was changed; this is incomplete suite evidence,
not a claim that those errors are caused or repaired by the new Metal test.

### Emulator-informed finite HDR regression

Public Ryujinx and Eden Vulkan implementations keep separate RGB/alpha factors
and equations and map R11G11B10 to native unsigned packed float, not UNORM:
[Ryujinx blend mapping](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.Graphics.Vulkan/PipelineBase.cs),
[Eden blend mapping](https://git.eden-emu.dev/eden-emu/eden/src/branch/master/src/video_core/renderer_vulkan/vk_graphics_pipeline.cpp),
and [Eden format mapping](https://git.eden-emu.dev/eden-emu/eden/src/branch/master/src/video_core/renderer_vulkan/maxwell_to_vk.cpp).
These mutable source references motivated finite-value tests, not a copied
NaN workaround or proof of Maxwell special-value behavior.

`runtime/gfx/tests/t_hdr_color_synthetic.m` compares production `pso_desc`
state with independently authored Metal reference descriptors. Handwritten
synthetic shaders render HDR `(2,4,8)` into RG11B10Float and RGBA16Float;
tests cover source-alpha blending, destination-alpha blending, red-only masks,
independent stored alpha, clears and subsequent native texture sampling.
The initial local run passed 313 checks across 22 production/reference draws
and clear cases. No tested format/factor conversion mismatch was found.
GPU execution uses classic Metal; `pso_col4` descriptor fields are checked,
but Metal 4 GPU execution, pipeline-cache transitions, MRT, mip conversion and
exceptional values are not tested here. Neither implementation changes nor a
Crater visual repair follow from these passing finite-data tests.

## Next work

1. Select and document an independently packaged host and rewriter; compare the
   rewriter's site output with an independent instruction census. A diagnostic
   rewrite completed for `main`, `sdk`, and `rtld`; the SDK had automatically
   selected cuts and observation gates, whose applicability remains unverified.
2. Survey system calls, dynamic module loading and SDK services; verify weak
   symbols and actual call paths rather than assuming every import needs a hook.
3. Identify shader bind states and verify geometry support against the Metal
   backend, without omitting draws or claiming visual correctness from parsing.
4. Bring up an offline host in an isolated data directory. Record each failure,
   test save safety, and only then document supported scenes and performance.
5. Treat account, matchmaking and online service compatibility as separate,
   unverified work. Never connect with a fabricated account or console identity.

Game files, private work products, shader code, keys and saves remain outside
this repository. The existing identity preflight is not a build or a runtime.
