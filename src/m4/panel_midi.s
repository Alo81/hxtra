@ panel_midi.s - Panel MIDI: a MIDI controller drives the unit's own controls. pm_cc takes the CCs of the panel map while Mixer >
@ Panel MIDI is On (src/m4/usb_monitor.s um_midi calls it before MIDI Learn, so a learned binding never sees them):
@   CC 9    one value, one control: 0 the Play view, 12 / 13 preset down / up, 34 the tuner (the others: later tasks' key events)
@   CC 37   Footswitch Mode 0..3 (Stomp, Scroll, Preset, Snapshot)
@   CC 38..40 Knobs 1..3, absolute 0..127
@ Each goes through the stock function the stock MIDI CCs use (GLOBAL_CC) or the one the Home key uses, so the unit reacts as to a
@ MIDI message it already understands. A CC of the map with no action for its value is taken and does nothing, so a controller's
@ stray value never reaches Controller Assign.
.syntax unified
.thumb
.include "hxtra.inc"
.equ GLOBAL_CC, 0x28d9b121          @ (cc, value): the global-function CCs, as MIDI receive calls it: 68 tuner, 71 FS mode, 72 preset, 75..77 knobs
.equ REQUEST_VIEW, 0x28d96321       @ (view): the UI task switches to it, as long_press.s go_home
.equ REQUEST_PANEL, 0x28d9638d      @ (panel): the view's panel
.equ HOME_VIEW, 0                   @ gPlayViewID, with panel 1
.equ HOME_PANEL, 1
.equ CC_NINE, 9
.equ CC_MODE, 37
.equ CC_KNOB1, 38
.equ CC_LAST, 42                    @ CC 41 / 42 (the Upper / Lower Knob turns) are claimed here and act from a later task
.equ N_NINE, 52                     @ CC 9's table length: values 0..51; past it nothing
@ CC 9's actions, the codes of pm_nine_tab
.equ A_NONE, 0
.equ A_PLAY, 1
.equ A_PRESET_DOWN, 2
.equ A_PRESET_UP, 3
.equ A_TUNER, 4

.thumb_func
pm_cc:                              @ r0 a CC, r1 its value 0..127 -> r0 1 when Panel MIDI took it, 0 to go on as stock
    push {r4, r5, lr}
    mov r4, r0
    mov r5, r1
    cmp r4, #CC_NINE
    beq 1f
    subs r0, r4, #CC_MODE
    cmp r0, #CC_LAST - CC_MODE
    bhi pm_pass                     @ not a CC of the map (below 37 too: unsigned)
1:  movw r0, #SETTING_MIXER_PAGE_PANEL_MIDI
    movs r1, #1
    movs r2, #0
    bl hxtra_setting_get
    cbz r0, pm_pass                 @ Off
    cmp r4, #CC_NINE
    beq pm_nine
    cmp r4, #CC_MODE
    beq pm_mode
    cmp r4, #CC_KNOB1 + 2
    bhi pm_took                     @ 41, 42
    add r0, r4, #75 - CC_KNOB1      @ Knob 1..3 are global CCs 75..77
    mov r1, r5
    b pm_global
pm_mode:
    cmp r5, #3
    bhi pm_took                     @ no such mode
    movs r0, #71
    mov r1, r5
pm_global:
    bl pm_call
pm_took:
    movs r0, #1
    pop {r4, r5, pc}
pm_pass:
    movs r0, #0
    pop {r4, r5, pc}

pm_call:                            @ GLOBAL_CC(r0, r1)
    ldr r3, =GLOBAL_CC
    bx r3

pm_nine:                            @ CC 9 by value: the action code in pm_nine_tab, then its action. A later task adds codes here
    cmp r5, #N_NINE
    bhs pm_took
    adr.w r0, pm_nine_tab
    ldrb r0, [r0, r5]
    cmp r0, #A_PLAY
    beq pm_play
    cmp r0, #A_PRESET_DOWN
    beq pm_preset_down
    cmp r0, #A_PRESET_UP
    beq pm_preset_up
    cmp r0, #A_TUNER
    beq pm_tuner
    b pm_took                       @ A_NONE: taken, nothing to do
pm_play:                            @ as the Home key: view 0, then its panel 1
    movs r0, #HOME_VIEW
    ldr r3, =REQUEST_VIEW
    blx r3
    movs r0, #HOME_PANEL
    ldr r3, =REQUEST_PANEL
    blx r3
    b pm_took
pm_preset_down:
    movs r0, #72
    movs r1, #0
    b pm_global
pm_preset_up:
    movs r0, #72
    movs r1, #127
    b pm_global
pm_tuner:                           @ toggles
    movs r0, #68
    movs r1, #127
    b pm_global

HXTRA_SETTING_GET

.ltorg
pm_nine_tab:                        @ CC 9's value (0..51) -> its action
    .byte A_PLAY                    @ 0
    .fill 11, 1, A_NONE             @ 1..11
    .byte A_PRESET_DOWN, A_PRESET_UP    @ 12, 13
    .fill 20, 1, A_NONE             @ 14..33
    .byte A_TUNER                   @ 34
    .fill N_NINE - 35, 1, A_NONE    @ 35..51
.p2align 1
