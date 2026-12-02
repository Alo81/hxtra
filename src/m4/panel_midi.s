@ panel_midi.s - Panel MIDI: a MIDI controller drives the unit's own controls. pm_cc takes the CCs of the panel map while Mixer >
@ Panel MIDI is On (src/m4/usb_monitor.s um_midi calls it before MIDI Learn, so a learned binding never sees them):
@   CC 9    one value, one control: 0 the Play view, 12 / 13 preset down / up, 34 the tuner, and the rest as key events (buttons,
@           knob presses, footswitch holds and presses) put into the UI's key queue, as the panel's own keys
@   CC 37   Footswitch Mode 0..3 (Stomp, Scroll, Preset, Snapshot)
@   CC 38..40 Knobs 1..3, absolute 0..127
@   CC 41/42 the Upper / Lower Knob turned, relative: value - 64 clicks, as one class 2 key event
@ Each goes through the stock function the stock MIDI CCs use (GLOBAL_CC), the one the Home key uses, or the key queue, so the unit
@ reacts as to its own panel. A CC of the map with no action for its value is taken and does nothing, so a controller's stray value
@ never reaches Controller Assign.
.syntax unified
.thumb
.include "hxtra.inc"
.equ VKEY_FIRST, 32                 @ long_press.s's private key codes 32..36 (FS6..FS10 pressed): CC 9 = 47..51
.equ GLOBAL_CC, 0x28d9b121          @ (cc, value): the global-function CCs, as MIDI receive calls it: 68 tuner, 71 FS mode, 72 preset, 75..77 knobs
.equ REQUEST_VIEW, 0x28d96321       @ (view): the UI task switches to it, as long_press.s go_home
.equ REQUEST_PANEL, 0x28d9638d      @ (panel): the view's panel
.equ HOME_VIEW, 0                   @ gPlayViewID, with panel 1
.equ HOME_PANEL, 1
.equ KEY_PUT, 0x28db88fd            @ (&event): the 8 bytes into the UI's key queue, under its lock; stops the unit with fewer than 8 free
.equ KEY_ROOM, 0x28db9a59           @ (queue) -> its free bytes
.equ QUEUE, 0x281f3db0
.equ CURRENT_VIEW, 0x28128260       @ byte: the view shown, 0 Play (big preset name, PAGE steps the footswitch mode), 1 Edit (signal flow)
.equ TICK_GET, 0x28dadb9d            @ () -> r0 the stock tick count, 10 us a tick (32 bits; the RTOS word 0x10081008): 0x28da3168 compares (ticks * 10) with 500000 us
.equ REPEAT_TICKS, 300000           @ a CC 9 = 3 is ignored for 3 s after one that queued the chord (the Save screen shows ~1 s after the CC)
.equ SAVE_VIEW, 4                   @ the Save Preset screen: there stock's key listener 0x28d95b94 takes VIEW + ACTION as the quick save
.equ PLAY_VIEW, 0                  @ gPlayViewID: the Upper Knob's press opens the preset list there (on Edit it acts on the block)
.equ SPARE, 64                      @ free bytes a group leaves besides its own events: the stock puts keep going
.equ CC_NINE, 9
.equ CC_MODE, 37
.equ CC_KNOB1, 38
.equ CC_LAST, 42
.equ N_NINE, 52                     @ CC 9's table length: values 0..51; past it nothing
@ CC 9's actions, the codes of pm_nine_tab
.equ A_NONE, 0
.equ A_PLAY, 1
.equ A_PRESET_DOWN, 2
.equ A_PRESET_UP, 3
.equ A_TUNER, 4
.equ A_PRESS3, 7                    @ Knob 3's press, never while the Save screen shows
.equ A_SAVE, 6                      @ the Save chord, never while the Save screen shows
.equ A_LIST, 5                     @ Preset List: the Upper Knob's press, only on the Play view
.equ A_GRP0, 16                     @ from here: an event group (pm_grp) of code - A_GRP0

.thumb_func
pm_cc:                              @ r0 a CC, r1 its value 0..127 -> r0 1 when Panel MIDI took it, 0 to go on as stock
    push {r4, r5, r6, lr}           @ four registers: the stock calls want 8-byte alignment
    mov r4, r0
    mov r5, r1
    cmp r4, #CC_NINE
    beq 1f
    subs r0, r4, #CC_MODE
    cmp r0, #CC_LAST - CC_MODE
    bhi pm_pass                     @ not a CC of the map (below 37 too: unsigned)
1:  movw r0, #SETTING_MIXER_PAGE_PANEL_MIDI
    movs r1, #SETTING_MIXER_PAGE_PANEL_MIDI_MAX
    movs r2, #SETTING_MIXER_PAGE_PANEL_MIDI_DEFAULT
    bl hxtra_setting_get
    cbz r0, pm_pass                 @ Off
    cmp r4, #CC_NINE
    beq pm_nine
    cmp r4, #CC_MODE
    beq pm_mode
    cmp r4, #CC_KNOB1 + 2
    bhi pm_turn                     @ 41, 42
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
    pop {r4, r5, r6, pc}
pm_pass:
    movs r0, #0
    pop {r4, r5, r6, pc}

pm_turn:                            @ the Upper (41) / Lower (42) Knob: value - 64 clicks, none at 64, as a class 2 event on the stack
    subs r5, #64
    beq pm_took
    sub sp, #8
    movs r0, #2
    strb r0, [sp]
    subs r0, r4, #CC_KNOB1          @ code 3 / 4
    strb r0, [sp, #1]
    movs r0, #0
    strb r0, [sp, #2]
    strb r0, [sp, #3]
    str r5, [sp, #4]
    mov r0, sp
    movs r1, #1
    bl pm_keys
    add sp, #8
    b pm_took

pm_keys:                            @ r0 the address of N events, r1 N -> r0 1 when put, 0 when dropped: the whole group or none. The
    push {r4, r5, r6, lr}           @ room for SPARE bytes besides it is checked once before the first put (KEY_PUT stops the unit
    mov r4, r0                      @ with fewer than 8 free); a controller's flood drops events, and nothing here waits in MIDI
    mov r5, r1                      @ receive's task
    ldr r0, =QUEUE                  @ KEY_ROOM is read without the queue's lock: SPARE absorbs what other producers put before ours
    ldr r3, =KEY_ROOM
    blx r3
    lsls r1, r5, #3
    adds r1, #SPARE
    cmp r0, r1
    blo 2f
1:  mov r0, r4
    ldr r3, =KEY_PUT
    blx r3
    adds r4, #8
    subs r5, #1
    bne 1b
    movs r0, #1
    pop {r4, r5, r6, pc}
2:  movs r0, #0
    pop {r4, r5, r6, pc}

pm_busy:                            @ r0 the address of N events, r1 N -> r0 1 when a class 1 event queued has the class and code of one of
    push {r4, r5, r6, r7, r8, lr}   @ them. KEY_PUT drops a class 1 event equal to a queued one (0x28db89dc..89f4, which walks a copy of
    ldr r2, =QUEUE                  @ the queue's struct: 0x28db9b90 gives the element at base [+0] + read offset [+8], 0x28db9ae0
    ldr r4, [r2, #0x10]             @ moves it on by 8, wrapping at size [+4]; the count is (write total [+0x1c] - read total [+0x10])
    ldr r3, [r2, #0x1c]             @ / 8), so a release can go missing and leave the key pressed: a group meeting one is dropped whole.
    subs r3, r3, r4                 @ No lock: producers add while this runs and the consumer removes. The read total is loaded first, so
    lsrs r3, #3                     @ the write total after it is at least as new and the count never goes negative; the clamp to size / 8
    ldr r4, [r2, #4]                @ bounds it anyway, and a stale offset still points at a valid slot (events are only overwritten once
    lsrs r5, r4, #3                 @ consumed, and then they are at worst a harmless extra match). Turns (class 2) merge in the stock and
    cmp r3, r5                      @ are not asked.
    it hi
    movhi r3, r5
    ldr r5, [r2, #8]
    ldr r2, [r2]
    movs r7, #0
    cbz r3, 3f
1:  ldrh r6, [r2, r5]               @ a queued event's class and code
    mov r7, r0
    mov r8, r1
2:  ldrh r12, [r7]
    cmp r12, r6
    beq 4f
    adds r7, #8
    subs r8, #1
    bne 2b
    adds r5, #8
    cmp r5, r4
    it hs
    subhs r5, r5, r4
    subs r3, #1
    bne 1b
    movs r7, #0
3:  mov r0, r7
    pop {r4, r5, r6, r7, r8, pc}
4:  movs r7, #1
    b 3b

pm_call:                            @ GLOBAL_CC(r0, r1)
    ldr r3, =GLOBAL_CC
    bx r3

pm_nine:                            @ CC 9 by value: the action code in pm_nine_tab, then its action. To add one: a code, a case here
    cmp r5, #N_NINE
    bhs pm_took
    adr.w r0, pm_nine_tab
    ldrb r0, [r0, r5]
    cmp r0, #A_GRP0
    bhs pm_group
    cmp r0, #A_LIST
    beq pm_list
    cmp r0, #A_SAVE
    beq pm_save
    cmp r0, #A_PRESS3
    beq pm_press3
    cmp r0, #A_PLAY
    beq pm_play
    cmp r0, #A_PRESET_DOWN
    beq pm_preset_down
    cmp r0, #A_PRESET_UP
    beq pm_preset_up
    cmp r0, #A_TUNER
    beq pm_tuner
    b pm_took                       @ A_NONE: taken, nothing to do
pm_save:                            @ CC 9 = 3: the chord opens the Save screen; on it, it would save the preset. Stock's key listener
    ldr r1, =CURRENT_VIEW           @ 0x28d95b94 reads the view when the chord is delivered, not when the CC arrives, so two CCs before
    ldrb r1, [r1]                   @ the UI has switched would still save: after a send, the next ones wait REPEAT_TICKS
    cmp r1, #SAVE_VIEW
    beq pm_took
    ldr r3, =TICK_GET
    blx r3
    mov r4, r0                      @ r4 (the CC) is no longer needed: the tick now
    adr.w r1, pm_data
    ldr r2, [r1, #4]
    cbz r2, 1f                      @ nothing sent yet since boot
    ldr r2, [r1]
    subs r2, r4, r2                 @ unsigned: the tick wrapping still gives the elapsed ticks
    ldr r3, =REPEAT_TICKS
    cmp r2, r3
    blo pm_took
1:  movs r0, #A_GRP0 + 9
    bl pm_send
    cmp r0, #0
    beq pm_took                     @ dropped (queue full or busy): no lockout, the next CC may try again
    adr.w r1, pm_data
    str r4, [r1]
    movs r2, #1
    str r2, [r1, #4]
    b pm_took
pm_press3:                          @ CC 9 = 39: Knob 3's press is the Save screen's Save button (0x28dcaddc)
    ldr r1, =CURRENT_VIEW
    ldrb r1, [r1]
    cmp r1, #SAVE_VIEW
    beq pm_took
    movs r0, #A_GRP0 + 2
    b pm_group
pm_list:                          @ the Upper Knob's press, while the Play view shows
    ldr r1, =CURRENT_VIEW
    ldrb r1, [r1]
    cmp r1, #PLAY_VIEW
    bne pm_took
    movs r0, #A_GRP0 + 3
pm_group:                           @ r0 A_GRP0 + a group: put through pm_send, taken either way
    bl pm_send
    b pm_took
pm_send:                            @ r0 A_GRP0 + a group: its events from pm_ev, through pm_keys -> r0 1 when put, 0 when dropped
    push {r4, lr}
    subs r0, #A_GRP0
    adr.w r1, pm_grp
    add.w r1, r1, r0, lsl #1
    ldrb r2, [r1, #1]
    ldrb r1, [r1]
    adr.w r0, pm_ev
    add.w r0, r0, r1, lsl #3
    mov r5, r2
    mov r6, r0
    mov r1, r5
    bl pm_busy
    cmp r0, #0
    bne 1f                     @ a key of the group is still queued: the whole group dropped
    mov r0, r6
    mov r1, r5
    bl pm_keys
    pop {r4, pc}
1:  movs r0, #0
    pop {r4, pc}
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
.balign 4
pm_data:                            @ 0 the tick of the last CC 9 = 3 sent, 4 1 once one was
    .word 0, 0
.macro G g
    .byte A_GRP0 + \g
.endm
pm_nine_tab:                        @ CC 9's value (0..51) -> its action: an A_ code, or A_GRP0 + an event group
    .byte A_PLAY                    @ 0
    .fill 2, 1, A_NONE              @ 1, 2
    .byte A_SAVE                    @ 3 Save: the VIEW + ACTION chord, not on the Save screen
    .byte A_NONE                    @ 4
    G 7                             @ 5, 6 PAGE left / right
    G 8
    .fill 5, 1, A_NONE              @ 7..11
    .byte A_PRESET_DOWN, A_PRESET_UP    @ 12, 13
    .byte A_LIST                    @ 14
    .fill 19, 1, A_NONE             @ 15..33
    .byte A_TUNER                   @ 34
    G 5                             @ 35, 36 VIEW / ACTION
    G 6
    G 0                             @ 37..41 the knob presses (39 Knob 3: not on the Save screen)
    G 1
    .byte A_PRESS3
    G 3
    G 4
    .irp k, 10, 11, 12, 13, 14      @ 42..46 hold FS1..5
    G \k
    .endr
    .irp k, 15, 16, 17, 18, 19      @ 47..51 press FS6..10
    G \k
    .endr
.p2align 1
pm_grp:                             @ per event group: its first event in pm_ev, and how many
    .irp k, 0, 2, 4, 6, 8, 10, 12, 14, 16   @ 0..8 a click of key k/2
    .byte \k, 2
    .endr
    .byte 18, 4                     @ 9 the chord
    .irp k, 22, 25, 28, 31, 34      @ 10..14 a hold of footswitch 1..5
    .byte \k, 3
    .endr
    .irp k, 37, 38, 39, 40, 41      @ 15..19 a virtual footswitch's press
    .byte \k, 1
    .endr
.macro EV cls, code, value
    .byte \cls, \code, 0, 0
    .word \value
.endm
.p2align 2
pm_ev:                              @ {class, code, 0, 0, i32 value}: class 1 a key (value 1 press, 2 release, 5 hold), as tools/hx_input.py
    .irp k, 0, 1, 2, 3, 4, 5, 6, 7, 8   @ 0..17: key k's click
    EV 1, \k, 1
    EV 1, \k, 2
    .endr
    EV 1, 5, 1                      @ 18..21: VIEW and ACTION pressed and released together
    EV 1, 6, 1
    EV 1, 5, 2
    EV 1, 6, 2
    .irp k, 12, 13, 14, 15, 16      @ 22..36: footswitch's press, hold and release
    EV 1, \k, 1
    EV 1, \k, 5
    EV 1, \k, 2
    .endr
    .irp n, 0, 1, 2, 3, 4           @ 37..41: FS6..10, key VKEY_FIRST + n: a press, taken by lp_event
    EV 1, VKEY_FIRST + \n, 1
    .endr
