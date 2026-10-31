# Command segment exhaustion and lifetime investigation

The observed offline diagnostic run aborted when the host's lent command
segments reached the 1024 MiB cap. The log also shows unusually rapid growth
within one frame. Neither the reason for the growth nor a safe reclamation
strategy has been established. Increasing the limit or recycling by frame age
does not fix ownership and could corrupt cached command handles.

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
