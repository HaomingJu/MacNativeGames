# Command segment exhaustion and lifetime investigation

The observed offline diagnostic run aborted when the host's lent command
segments reached the 1024 MiB cap. The log also shows unusually rapid growth
within one frame. Neither the reason for the growth nor a safe reclamation
strategy has been established. Increasing the limit or recycling by frame age
does not fix ownership and could corrupt cached command handles.

An opt-in private diagnostic run reached the cap with 4,096 busy 256 KiB
segments, all marked as having a guest-range owner, and reported 890 reclaimed
segments over the run. No busy segments were marked unknown at that point.
These labels reflect the existing ownership inference; they do not prove those
ranges correctly describe handle lifetimes. The counters do not show how many
segments began directly in host memory before the first record, or whether
guest command production and granted memory are balanced. A separate private
diagnostic build adds aggregate origin categories to investigate those cases;
it preserves the existing allocator and is not a fix.
The player reported that this diagnostic run crashed just after completing the
opening tutorial and entering the main game, and confirmed that Simplified
Chinese was visible. These are player observations, not conclusions inferred
from the host log. They do not establish that the language setting caused the
failure or that the tutorial progress was saved.

In the next private diagnostic run, all 4,096 busy segments at exhaustion
were attributed by the experimental counter to recordings already in progress;
none were classified as beginning before the first record. One sampled frame
requested more than 1,500 segments. During preceding ordinary frames, the
reported command-recording volume was roughly 200–260 KiB per frame. These
figures come from instrumented runs, not a performance baseline, and the
ownership categories inherit the original code's unproven assumptions.
The usual command-statistics report covers only completed 300-frame windows;
a diagnostic-only follow-up now flushes the partial window at exhaustion and
separately counts the allocator fallback path. It does not change allocation,
reclamation or the size limit, and has only been tested synthetically.
That follow-up again reached the cap. In the final flushed statistics window
the host recorded about 276 KiB per frame, while its fallback allocated roughly
10 segments per frame; most segments are 256 KiB. The same window recorded
about 20 memory callback invocations per frame and no host-lent segments via the
empty-pool callback path. This is aggregate correlation, not proof of how much of
each individual segment was occupied or when its recorded handle ceased to be
needed. The allocator's minimum segment size and guest callback behavior need
targeted measurements and tests before changing them.

The player later reported another crash during the rotating scene presentation
after the tutorial. In that offline run, the last sample at the cap reported
4,096 known-origin busy segments and 583 cumulative reclamations. The sampled
pool rose from 831 to 4,096 busy segments over 503 reported frame numbers.
The preceding 300-frame statistics window reported no fallback allocations per
frame; later windows reported roughly 6 and 5 per frame. At exhaustion multiple
threads emitted overlapping diagnostics and flushed statistics, including
several entries bearing the same frame number. These reports are not an atomic
per-frame timeline and cannot be combined to infer exact allocation rates or
the lifetime of individual command handles. The player's description identifies
the scene, but the report alone does not identify the cause of the growth.

At the player's request a separate private diagnostic host was prepared with a
2 GiB segment cap instead of 1 GiB. It also samples counts of distinct exact
inferred owner ranges and their largest shared group, without logging ranges.
The aggregation was checked using synthetic inputs. A 45-second offline smoke
test from a copied save reached the frame loop and stopped at its time limit
without a host crash. This does not cover the reported post-tutorial scene or
show whether growth eventually stops; a higher cap is an experiment, not a
fix. Exact range matches inherit the allocator's unverified origin inference,
and separately emitted log lines can interleave across threads. The previous
host and the original test save were preserved.

A later offline diagnostic copied the player's existing isolated test save to
a fresh scratch namespace and started without any recorded input. The visible
game returned to character creation, rather than the reported post-tutorial
scene. The committed save and the remaining work copy matched before this
test, and the original test save remained unchanged. This does not distinguish
whether the game had not yet reached a checkpoint from a save-system defect;
it means the available save alone cannot reproduce the later crash directly.
An input replay was also attempted before the player requested save-based
testing; it exited without completing the recorded steps or reproducing the
crash, so it is not evidence that the issue is fixed.

The existing source derives a segment's owner from a range of guest addresses.
That range inference and the lifetime of each command buffer's current cursor
need further investigation. In particular, consider these adversarial cases:

1. A recording begins in guest grant G1, then jumps to a noncontiguous guest
   grant G2, and finally to a host segment H. Reusing unrelated guest bytes
   between G1 and G2 must not free H while its handle remains live.
2. A new recording begins directly inside a host segment previously lent to
   an older guest recording. Reusing the older guest range must not recycle a
   segment containing the newer direct handle.
3. Two threads race: one retains a command-buffer cursor in a lent segment;
   the other reuses its former guest owner range and causes recycling. The
   segment must not be rewritten while the first cursor or any cached handle
   remains live, including between EndRecording and the next BeginRecording.
4. All guest ranges corresponding to the same live recording must be tracked
   precisely; an unproven owner cannot be guessed from a nearby allocation.

An experimental helper checked some local origin and overlap cases with
synthetic data, but review found the direct-handle cursor race and incomplete
tracking of guest grant identity. That helper and its integration were removed
from the runtime; its passing tests did not prove correct concurrent or GPU
lifetime behavior. The source has been restored to the pre-experiment baseline,
not repaired. A future implementation needs tests for the cases above, cached
CALL chains, concurrency, reuse, and GPU completion; it also needs performance
measurement and a game-level regression before any release claim.
