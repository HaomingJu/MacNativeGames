# Mac application focus on window key loss

Splatoon 3 can replace its 3D scene with black when macOS window key loss is
reported as Horizon OutOfFocus. The optional `mac_focus_loss keep` profile
policy maps physical key loss (state 2) to application InFocus (state 1).
Physical focus remains available to window input routing and the watchdog.
Background/minimize (state 3), library applets and iOS keep their focus handling.
Profiles without the key retain `notify` behavior. The Splatoon 3 profile opts
into `keep`; the diagnostic launcher accepts `--mac-focus-loss keep|notify`.

A same-binary, copied-save manual comparison on 2026-11-05 reproduced black 3D
with `notify`; the user repeated the window switch with `keep` and reported
that it stayed visible. Continuous final presentations included 50 verified
city frames while physical focus was 2, with normal 3D rendering. The separate
scripted focus comparison also reproduced notify/keep behavior. Synthetic oe
regression passed 65 checks; Python regression passed 109 tests (2 skipped).
These results verify the tested key-loss behavior in the city, not every
lifecycle transition, other games, gameplay, save behavior or release readiness.

Intermittent Crater corruption remains unresolved and is investigated separately. This policy is not a Crater color repair.
