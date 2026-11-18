# Focus-loss "window turns black" — code map + hypotheses

Read-only investigation. All line numbers are from the current
`games/splatoon3` worktree. Files:

- `runtime/host/front_mac.m` — macOS window/AppKit front end
- `runtime/host/hle_oe.c` — `nn::oe` focus state + notification queue + `DM_OE_SCRIPT`
- `runtime/host/hle_os.c` — guest clock freeze
- `runtime/host/hle_audio.c` — audio suspend
- `runtime/gfx/nvn/hle_nvn.c` — `dm_gfx_suspend`, graphics gate, submit/present/acquire
- `runtime/gfx/nvn/nvn_mtl.m` — present queue, display link, stall/rescue watchdog

---

## 1. Focus-state machinery (what each state does)

### The three notifications and their handlers (front_mac.m:1177-1180)

```objc
// ResignKey:   input_release();  if (!win.miniaturized) dm_focus_set(2);
// BecomeKey:   input_resume();   dm_focus_set(1);
// Miniaturize: input_release();  dm_focus_set(3); dm_audio_suspend(1); dm_gfx_suspend(1);
// Deminiaturize: dm_gfx_suspend(0); dm_audio_suspend(0); dm_focus_set(2);   <-- 2, NOT 1
```

Also `NSWindowDidChangeOcclusionStateNotification` (front_mac.m:1130-1132) only
**logs** "window covered (its display link fires about once a second…)" — it
changes **no** focus state and calls **no** suspend.

### `dm_focus_set` (hle_oe.c:86-91)

```c
void dm_focus_set(int st) {
    if (st == 1) atomic_store(&g_focus_in_ns, now_ns());
    if (atomic_exchange(&g_focus, st) == st) return;
    focus_sync(0);
}
```

`focus_sync` (hle_oe.c:72-81) updates `g_seen` (what
`GetCurrentFocusState` returns) and pushes `MSG_FOCUS` (15) **only if**
`focus_notifies()` is true (hle_oe.c:65): `return m != 0 && m != 3;`.

### Key facts

- **focus 2 (OutOfFocus) alone does NOT suspend anything.** No `dm_gfx_suspend`,
  no `dm_audio_suspend`, no `guest_clock_freeze_for`. The graphics gate stays open,
  the display link keeps firing, the present thread keeps presenting, the guest
  clock keeps running. The only things that change: `g_input_on=0` (input released)
  and the game *may* see `MSG_FOCUS` / `GetCurrentFocusState()==2`.
- **focus 3 (Background) is the state value.** Its *suspension* (audio + graphics
  + clock) comes from the **separate adjacent calls** in the miniaturize handler
  (front_mac.m:1179) and `script_bg` (hle_oe.c:178-179), **not** from `dm_focus_set(3)`.
- **"covered"** (occlusion) is neither 2 nor 3; it only logs and lets macOS
  throttle the display link to ~1 fire/s.

### Important discrepancy: Mac minimize does NOT freeze the guest clock

`script_bg` (hle_oe.c:178) calls `guest_clock_freeze_for(1, 1)` on the way out, but
the **Mac miniaturize handler (front_mac.m:1179) does not**. So on a real Mac
minimize the guest clock keeps advancing while the graphics gate is closed
(`dm_gfx_suspend(1)`), and the guest threads "go on until they block"
(hle_os.c:75-78). This is a behavior difference between the Mac window path and the
iOS/script background path, and it matters for non-recovery analysis (below).

---

## 2. Answering the five questions

### Q1. On mere key loss (focus 2, not minimized, not covered), is `dm_gfx_suspend` ever called? What stops/slows?

**No.** The only `dm_gfx_suspend(1)` call sites are:

- miniaturize handler (front_mac.m:1179)
- `script_bg` background item (hle_oe.c:178)
- graceful shutdown (hle_lifecycle.c:19)

None is on the `ResignKey` path. On focus 2:

- **Graphics gate**: open. `gfx_enter`/`gfx_leave` (hle_nvn.c:1187-1188) do not block.
- **Display link**: keeps firing. Focus 2 is not read anywhere in the link path —
  the link only reads `dm_focus_now()`/`dm_focus_in_since()` to decide whether a
  stall is "active" for *accounting/logging* (nvn_mtl.m:11583-11586, 11944), not to
  stop it.
- **Present thread** (`present_main`, nvn_mtl.m:11737): keeps presenting.
- **What actually stops**: input only (`g_input_on=0`, front_mac.m:191), plus the
  game's own reaction to `MSG_FOCUS`/state 2.

### Q2. What does the game see on focus 2 vs 3 vs "covered"?

| State | `g_seen` / GetCurrentFocusState | MSG_FOCUS pushed? | Host suspend/clock/gfx | Display link |
|---|---|---|---|---|
| 2 (key lost) | 2 | yes, iff focus mode ∈ {1,2,-1} (hle_oe.c:65) | none | keeps firing |
| 3 (minimized) | 3 | yes, iff mode ∈ {1,2,-1} | **yes** (audio+graphics via adjacent calls; clock NOT frozen on Mac) | background, no callbacks |
| covered (occluded) | unchanged | no | no | **throttled to ~1/s** (front_mac.m:1132) |

- **freeze/drop frames**: focus 3 freezes (gate closed, submits/presents block in
  `gfx_enter`); "covered" drops frames (display link ~1/s, watchdog below); focus 2
  neither freezes nor drops on the host side.
- **stale/black drawable**: only the suspend/drop paths and the stall/rescue path
  touch drawables in a way that can go stale (nvn_mtl.m:106 note, and
  `present_drop_for_suspend`).

### Q3. Candidate mechanisms for a persistent BLACK scene after focus loss

1. **Game pauses its own rendering on focus-loss and does not re-present.** Most
   likely source of a *frozen/black* frame on mere focus 2. It is entirely
   game-driven. If the game's focus handling mode is **0 or 3**, it never receives
   `MSG_FOCUS` (hle_oe.c:65), so it cannot be told to resume. Splatoon 3 sets its
   own mode; check the log for `oe::SetFocusHandlingMode N` (hle_oe.c:203-204).
2. **Deminiaturize leaves focus at 2, not 1** (front_mac.m:1180). The game only
   returns to InFocus when the window later becomes key (front_mac.m:1178). If the
   window is deminiaturized without becoming key (another window/panel is key), the
   game stays OutOfFocus and may keep its render loop paused → black/frozen window.
3. **Display-link stall → rescue path.** When covered (or the link goes silent),
   `mtl_present_wait` drops frames after `STALL_NS`=100 ms (nvn_mtl.m:11573,
   11930-11943) and after `LINK_RESCUE_NS`=500 ms switches to "rescue mode": the
   present thread takes drawables itself (nvn_mtl.m:11580, 11948-11951). The
   comment at nvn_mtl.m:106 explicitly notes a case where an allocator was reset
   "under a present the GPU had not run, and that present's drawable read back
   black" — a real candidate for black, distinct from the NaNs issue.
4. **`present_drop_for_suspend`** (nvn_mtl.m:11724-11736) drops queued frames and
   waits for in-flight presents when `dm_gfx_suspend(1)` drains. It marks frames
   "not presented" but does not itself produce black; combined with a later
   deminiaturize-to-2 it can leave a black window because nothing new is drawn.
5. **Missed `MSG_FOCUS` (mode 0/3)** — see Q4.
6. Note the existing **black-and-white Crater corruption is a separate issue**
   (NaN propagation into the full-res FP target, per AGENTS.md). The focus-loss
   black is a *different* symptom and should not be conflated.

### Q4. Any path where losing key (not minimizing) stops presents WITHOUT the game knowing?

**No host-side silent stop exists.** On focus 2 there is no gate, no freeze, no
present discard — so presents cannot stop on the host side. The only way presents
stop is the game itself pausing its render loop, and that happens only if it *learns*
of the focus change (via `MSG_FOCUS` in mode 1/2, or by polling `GetCurrentFocusState`).

The non-recovery risk is therefore the inverse: the game **knows it lost focus and
pauses**, but then **does not learn it regained focus**, because:

- its focus handling mode is 0 or 3 → no `MSG_FOCUS` on regain (hle_oe.c:65); or
- deminiaturize leaves `g_seen` at 2 and the window never becomes key (front_mac.m:1180).

In either case the game stays paused and the window shows the last (or a cleared/black)
frame indefinitely.

---

## 3. Suggested minimal, private-free experiment

All of these use existing env/script hooks; none needs game data, shader keys, or
save contents. Run the existing private diagnostic host (per
`DIAGNOSTIC_TESTING.md`) with `--save-test`, and grep `host.log` for the markers
listed below.

**A. Pure key-loss vs full background, scripted (no window interaction needed):**

- `DM_OE_SCRIPT="focus=2@5,focus=1@10"` — state-only focus loss/regain. If the
  picture freezes → game-driven pause on focus 2; if it animates → focus 2 is benign.
- `DM_OE_SCRIPT="focus=3@5,focus=1@10"` — state-only background (no suspend). Isolates
  the state/notification effect from the suspend effect.
- `DM_OE_SCRIPT="bg=1@5,bg=0@10"` — full background round trip
  (`focus 2→3`, `audio suspend`, `clock freeze`, `gfx suspend`, then the reverse;
  hle_oe.c:178-179). This reproduces the actual miniaturize path (except it *does*
  freeze the clock, unlike the Mac miniaturize handler).

**B. Display-link stall/rescue in isolation (no focus change):**

- `DM_TEST_LINK_STALL="2,8"` — pauses the display link for 8 s while foreground
  (nvn_mtl.m:11901-11905), exercising the `STALL_NS` drop and `LINK_RESCUE_NS`
  rescue paths. Watch for the black-drawable case referenced at nvn_mtl.m:106.

**C. "Covered but not key" with the window kept visible:**

- `DM_WINDOW_TOP=1` (front_mac.m:1129) keeps the window floating in front while
  another app is key → focus 2 **and** occlusion visible, so the display link keeps
  firing. Contrast with a covered window to separate "key loss" from "occlusion".

**D. Manual minimize/deminiaturize:**

- Minimize, wait, deminiaturize, then click another app before the game window
  becomes key. This exercises the `deminiaturize → focus 2` detail (front_mac.m:1180)
  and tests whether the window stays black until key regain.

**Log markers to correlate (sanitize before reporting):**

| Marker | Meaning | Source |
|---|---|---|
| `oe focus state → 2/1/3` | what the game is told | hle_oe.c:79 |
| `oe notification popped by the game: 15` | game actually popped MSG_FOCUS | hle_oe.c:214 |
| `oe::SetFocusHandlingMode N (…)` | mode 0/3 ⇒ no notifications | hle_oe.c:204 |
| `front end: window covered (…)` | occlusion throttle path | front_mac.m:1132 |
| `display link silent for … dropping N queued frames` | stall fallback engaged | nvn_mtl.m:11947 |
| `…the present thread takes drawables itself (rescue #…)` | rescue mode engaged | nvn_mtl.m:11950 |
| `entering the background: dropping N queued frames` | suspend drop | nvn_mtl.m:11733 |
| `[nvn] graphics suspended … drained` / `[nvn] graphics resumed` | gate close/open | hle_nvn.c:1199 |
| `audio suspended (…)` / `audio resumed (…)` | audio suspend | hle_audio.c:516 |

**Disambiguation table:**

| Observation | Conclusion |
|---|---|
| A.focus=2 freezes, A.focus=3 does not suspend | game-driven pause, host benign on 2 |
| A.bg=1 freezes + log shows "dropping queued frames" | suspend path, not pure key loss |
| B (DM_TEST_LINK_STALL) produces black | drawable/reallocator staleness (nvn_mtl.m:106) |
| C animates but D stays black after deminiaturize | focus-2-after-deminiaturize, missed resume |
| `SetFocusHandlingMode 0/3` in log + freeze | missed MSG_FOCUS on regain |

The primary hypothesis to test first is **A (`focus=2@5,focus=1@10`)**: it is the
cheapest and directly answers whether the host or the game is responsible for the
stop, since focus 2 by construction changes no host rendering behavior.
