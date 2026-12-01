# The confirmation dialog (HX Stomp 3.80 M4)

The stock firmware has one Yes/No dialog view that asks before a few actions: "Swap FS1 and FS2?", "Swap Snaps 1 and 2?",
"Copy Snap 1 to 2?", "Clear custom name?" and "Swap Up/Down?". It shows a warning sign and the question, with Knob 1 as
Cancel and Knob 3 as OK (screenshots of HXtra's own kind on the unit, 2026-12-01). HXtra uses it for MIDI Learn's Forget All
([features/mixer-screen.md](../features/mixer-screen.md), "Forget All"). Addresses are for 3.80.

## State [verified offline]

One struct at `0x28128204`, registered as the view's callback argument (`HOME_CTOR_CALL`, `0x28d96eb4..0x28d96ec6`: callback
`0x28dcc720`):

| Offset | Address | What |
| --- | --- | --- |
| +0x00 | `0x28128204` | 1 while shown (set up on the first show, cleared on the hide) |
| +0x3c | `0x28128240` | the countdown to closing itself: 300 on each show for every kind but 3, 0 for kind 3; a timer (`0x28dcc498`) counts it down and closes the dialog at 0 |
| +0x40 | `0x28128244` | the kind: 0 swap footswitches, 1 swap snapshots, 2 copy a snapshot, 3 clear the custom name, 4 swap Up/Down |
| +0x41, +0x42 | `0x28128245`, `0x28128246` | the kind's two arguments (the footswitches or snapshots) |

## Opening and closing [verified offline; HXtra's kind verified on unit]

- The openers set the kind and arguments, then ask the UI task for the dialog view: request bit `0x800` in `0x2812d27c`, under
  the lock (`0x28e24a90` / `0x28e249a8`), then wake the UI task if it waits (`0x28db9cc4(0x28124208)`, `0x28e24ac0(0x281241fc)`).
  Kind 0: `0x28d96628(a, b)`; kind 1: `0x28d9668c(a, b)`; kind 2: `0x28d966f0(a, b)`; kind 3: `0x28d96754()` (tail-called from
  `0x28dd03dc`). Kind 4's opener was not found.
- `0x28d96754` is `ldr r3, =0x28128204; push {r4, lr}; movs r2, #3; strb.w r2, [r3, #0x40]`, then the request from `0x28d9675e`
  on, ending in `pop {r4, lr}; b.w unlock`. Entering at `0x28d9675e` with `{r4, lr}` pushed asks for the dialog with whatever
  kind is already stored: HXtra's `ml_dlg_open` (`src/m4/usb_monitor.s`).
- `0x28d967b0()` closes it: request bit `0x1000`. The view underneath comes back through its own show callback; Global Settings
  runs its first-show setup again (`0x28dcf43a`), since its hide cleared its set-up flag (+9).

## Paint and keys [verified offline]

- Show/hide: `0x28dcc724(-, show, state)`. The first show sets up the key handler (`0x28dcc4a8`) and the timer, sets the
  countdown, and paints; a show while shown only paints.
- Paint: `0x28dcc58c(state)` builds the question in a string object on its stack at `sp + 8` (`0x28daad94(string, text)` sets
  it, `0x28daade8` appends), switching on the kind with `cmp r3, #4; bhi; tbb`. Any other kind goes to `0x28dcc6ee`: `bl
  0x28d967b0` (close), then `add r5, sp, #8; b 0x28dcc5da`, the common tail that draws the string (font `0x8d`) and the knob
  labels (`0x28dc5b48(0, 0x8a)` Cancel, `0x28dc5b48(2, 9)` OK). A call that owns `0x28dcc6ee` can fill that string instead, at
  its own `sp + 8`.
- Keys: `0x28dcc4a8(event, state)`, presses only. Knob 1 (code 0) closes. Knob 3 (code 2) runs the kind's action (a kind
  above 4 has none), then calls `0x28d9625c` (`0x28dcc4f2`), which asks the UI task for request `0x100` unless two flags are
  set, then closes unless view 9 is current. HXtra's kind skips `0x28d9625c` (its call is owned) and still closes.
