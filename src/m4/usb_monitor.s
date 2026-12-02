@ usb_monitor.s - Path A Out: where path A's Output block goes. Send/USB and USB Only send it to the Send bus instead of Main L/R:
@ the Send jacks and USB 3/4 to the computer, so a DAW can monitor the processed sound while Main and the phones play only what it
@ sends back on USB 1/2. USB Only also silences the Send jacks: the setting rides to the DSP inside USB Input Trim, sent with each
@ send of path A's destination as trim + 1000 * (mode + 1), which the DSP splits again (src/sharc/usb_monitor.asm, its mode word;
@ tools/patch_usbmon.py): before the destination for Send/USB, USB Only and Main+Snd, after it for Main L/R, so the Send never
@ plays path A in the mode it is leaving. Main+Snd keeps path A on Main; the DSP adds Main into the Send jacks (src/sharc/main_send.asm). The swap happens where the destination goes to the DSP, so every preset follows the setting.
.syntax unified
.thumb
.include "hxtra.inc"
.include "io_mix.inc"                @ IO_MIX: 1 with the Output Mixer (tools/features/io_mixer.py); LEARN: 1 with MIDI Learn, which
                                    @ keeps its CCs in HXtra's store (HS_GET, HS_PUT, HS_DATA: src/m4/hxtra_store.s) and takes the
                                    @ virtual settings' VIRT_HELD and VIRT_POS (src/m4/virtual_settings.s)
.equ ENGINE, 0x28d92a99             @ () -> the engine the UI's block calls take
.equ SET_OUTPUT, 0x28e03c69         @ (engine, grid position, value): an Output block's destination, as when Path B's merge moves
.equ PARAM_FIND, 0x28df35a1         @ (ctx, instance, name's Entry 3 string, &handle): an app parameter's handle, < 0 when it has none
.equ PARAM_SEND, 0x28df35e9         @ (ctx, instance, handle, &{u8 type, u32 value}): an app parameter to the DSP
.equ GET_VALUE, 0x28e1f845          @ (ID, &{type, value}): a Global Setting, < 0 when it has none
.equ APP_CHECK, 0x28dffeb9          @ (ctx, app, &u8 index): < 0 unless app is one of the engine's, 0x28df5760's first check
.equ TRIM_NAME, 4209                @ usbInGain0_1, USB Input Trim: a float the DSP's Level gains [99] and [105] take as it comes
.equ TRIM_ID, 0x99                  @ its Global Setting, USB In 1/2 Trim (an I/O setting): GET_VALUE gives what the stock last sent
.equ CODE_STEP, 1000                @ trim + CODE_STEP * (mode + 1): above any trim, as usb_monitor.asm splits it
.equ MIX_CODE, 16                   @ + MIX_CODE to mode + 1 while Output Mixer is On (src/sharc/io_mix.asm takes it off)
.equ OUTPUT_A, 9                    @ path A's Output block's grid position
.equ MAIN, 1
.if IO_MIX
.equ LEVEL_FIRST, SETTING_OUTPUT_MIXER_MAIN_L_A_L     @ the 24 Output Mixer levels (tools/features/output_mixer.py), consecutive IDs
.equ N_LEVELS, 24
.equ LEVEL_MAX, SETTING_OUTPUT_MIXER_MAIN_L_A_L_MAX
.equ LEVEL_BASE, 1000000            @ patch_usbmon.LEVEL_BASE
.equ FLOAT, 3                       @ a float {type, value}, as a stored trim comes
.equ CONTROLLERS_CC, 0x28dde409      @ (table, 8, cc, float value): every controller assignment on that CC
.equ OUTL_FIRST, SETTING_OUTPUT_MIXER_MAIN_L_LEVEL     @ each output's own level, consecutive IDs, in MIX_DESTS order
.equ N_OUTS, 6
.equ OUT_XP, 34                      @ patch_usbmon.OUT_FIRST
.equ N_CCS, 38                       @ output_mixer.N_CCS: the levels, the outputs', then the Input Mixer's
.equ UM_IS_CURRENT, 0x28d96135       @ (view) -> 1 when it is the current view
.equ UM_REDRAW, 0x28db8509           @ (full, partial)
.if SETTING_OUTPUT_MIXER_PHONES_R_LEVEL - OUTL_FIRST != N_OUTS - 1
.error "the outputs' levels' IDs are not consecutive"
.endif
.if LEVEL_MAX != 73
.error "um_steps is LEVEL_MAX"
.endif
.if SETTING_OUTPUT_MIXER_PHONES_R_B_R - LEVEL_FIRST != N_LEVELS - 1
.error "the Output Mixer levels' IDs are not consecutive"
.endif
.equ INPUT_FIRST, SETTING_INPUT_MIXER_ON     @ the Input Mixer's On and 8 levels (tools/features/input_mixer.py), consecutive IDs
.equ N_INPUT, 9
.equ IN_XP, 25                      @ patch_usbmon.IN_FIRST: the Input Mixer's first crosspoint
.equ INPUT_ON_XP, 33                @ patch_usbmon.INPUT_ON
.if SETTING_INPUT_MIXER_R_RETURN_R - INPUT_FIRST != N_INPUT - 1
.error "the Input Mixer settings' IDs are not consecutive"
.endif
.endif
.equ SEND, 6

.thumb_func
um_send:                            @ owns 0x28df5760(ctx, app, path, value), which sends a path's destination to the DSP; r12 its stock
    push {r4-r8, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    mov r8, r12
    cbnz r6, um_send_call           @ path B: as it came
    cmp r7, #MAIN
    bne um_send_note
    bl um_wanted
    mov r7, r0
um_send_note:
    adr r1, um_sent
    strb r7, [r1]
    bl um_setting                   @ Send/USB, USB Only, Main+Snd: the mode goes first, so the Send never plays path A in the
    cbz r0, um_send_call            @ mode before it (a burst at full level, #226); Main L/R: after the destination, for the same
    bl um_app_ok                    @ reason the other way round. Only for an app the stock send takes: its own first check
    cmp r0, #0
    blt um_send_call
    mov r0, r4
    mov r1, r5
    bl um_mode
um_send_call:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    blx r8
    cbnz r6, um_send_done
    cmp r0, #0
    blt um_send_done                @ the stock send gave up before reading the app: so does the mode
    mov r7, r0                      @ the stock send's result
    bl um_setting
    cbnz r0, um_send_ret            @ sent before the destination
    mov r0, r4
    mov r1, r5
    bl um_mode
um_send_ret:
    mov r0, r7
um_send_done:
    pop {r4-r8, pc}

um_app_ok:                          @ -> r0 >= 0 when the app (r5) is one of the engine's (ctx r4), as 0x28df5760 checks first
    push {r3, lr}
    sub sp, #8
    mov r0, r4
    mov r1, r5
    mov r2, sp                      @ the app's index, unused
    ldr r3, =APP_CHECK
    blx r3
    add sp, #8
    pop {r3, pc}

um_mode:                            @ (ctx, app): the setting to the DSP inside USB Input Trim
    push {r4-r7, lr}
    sub sp, #20                     @ the value {type, value} at sp, the handle at sp + 8, the trim {type, value} at sp + 12
    ldr r4, [r0, #0xc]
    adds r4, #4                     @ the parameter context, as 0x28df5760 takes it
    ldr.w r5, [r1, #0xac8]          @ the app's instance
    mov r0, r4
    mov r1, r5
    movw r2, #TRIM_NAME
    add r3, sp, #8
    ldr r6, =PARAM_FIND
    blx r6                          @ looked up each time: a rebuilt app gets new handles
    cmp r0, #0
    blt um_mode_done
    movs r0, #TRIM_ID
    add r1, sp, #12
    ldr r6, =GET_VALUE
    blx r6
    cmp r0, #0
    bge um_mode_trim
    movs r0, #0                     @ no trim stored: 0 dB, a float 0
    str r0, [sp, #12]
    str r0, [sp, #16]
um_mode_trim:
    bl um_code
    adr r1, um_sent
    strb r0, [r1, #1]
    adds r0, #1
    movw r1, #CODE_STEP
    muls r0, r1, r0
    vmov s0, r0
    vcvt.f32.s32 s0, s0
    vldr s1, [sp, #16]
    vadd.f32 s0, s0, s1
    vstr s0, [sp, #4]
    ldr r1, [sp, #12]
    strb r1, [sp]                   @ the trim's own type
    mov r0, r4
    mov r1, r5
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r6, =PARAM_SEND
    blx r6
.if IO_MIX
    ldr r2, [sp, #8]
    bl um_levels                    @ after the mode: the trim's last word stays the mode code, which the gain takes
.endif
um_mode_done:
    add sp, #20
    pop {r4-r7, pc}

.thumb_func
um_changed:                         @ after the Global Settings slot repaint CHANGED(view, ID): a turn of this setting
.if LEARN
    movw r2, #SETTING_MIXER_PAGE_LEARN_CLEAR   @ or the press of Mixer > Learn's Forget All (it has one value: no turn changes
    cmp r1, r2                      @ it, and MIDI Learn's own path only sends a change): the dialog
    beq ml_dlg_open
.endif
.if IO_MIX
    sub.w r2, r1, #LEVEL_FIRST      @ or of an Output Mixer level, or an Input Mixer setting: forget the mode code sent, so
    cmp r2, #N_LEVELS - 1           @ um_apply sends it all again
    bls 2f
    sub.w r2, r1, #INPUT_FIRST
    cmp r2, #N_INPUT - 1
    bls 2f
    subw r2, r1, #OUTL_FIRST
    cmp r2, #N_OUTS - 1
    bhi 1f
2:  adr r2, um_sent
    movs r3, #0xff
    strb r3, [r2, #1]
    b um_apply
1:
.endif
    cmp r1, #SETTING_USB_MONITOR_PATH_A
.if IO_MIX
    it ne
    cmpne r1, #SETTING_IO_MIXER_ON      @ or of Output Mixer
.endif
    it ne
    bxne lr
    b um_apply

.thumb_func
um_page:                            @ after the Global Settings page repaint (panel): a click's reset to the default comes this way
.if LEARN
    adr.w r12, ml_panel             @ the panel, for ml_apply's repaint of a learned setting's slot
    str r0, [r12]
.endif
    b um_apply

um_apply:                           @ sends path A's destination again when it is Main or Send and the setting wants another, or another mode
    push {r4, r5, r6, lr}
    adr r1, um_sent
    ldrb r4, [r1]
    ldrb r5, [r1, #1]
    cmp r4, #MAIN
    it ne
    cmpne r4, #SEND
    bne um_apply_done               @ unsent, or path A's Output is off
    bl um_wanted
    mov r6, r0
    bl um_code
    cmp r6, r4
    it eq
    cmpeq r0, r5
    beq um_apply_done
    ldr r3, =ENGINE
    blx r3
    movs r1, #OUTPUT_A
    movs r2, #MAIN                  @ um_send swaps it for what the setting wants, then sends the mode
    ldr r3, =SET_OUTPUT
    blx r3
um_apply_done:
    pop {r4, r5, r6, pc}

um_wanted:                          @ -> r0 path A's destination for a preset's Main: SEND for Send/USB and USB Only, else MAIN (Main+Snd too)
    push {r3, lr}
    bl um_setting
    subs r0, #1
    cmp r0, #1
    ite ls
    movls r0, #SEND
    movhi r0, #MAIN
    pop {r3, pc}

.if IO_MIX
um_code:                            @ -> r0 the mode code less 1: the setting, + MIX_CODE while Output Mixer is On
    push {r4, lr}
    bl um_setting
    mov r4, r0
    movs r0, #SETTING_IO_MIXER_ON
    movs r1, #SETTING_IO_MIXER_ON_MAX
    movs r2, #SETTING_IO_MIXER_ON_DEFAULT
    bl hxtra_setting_get
    cmp r0, #0
    ite ne
    addne r0, r4, #MIX_CODE
    moveq r0, r4
    pop {r4, pc}

um_levels:                          @ (r4 the parameter context, r5 the app's instance, r2 the trim's handle): each Output Mixer
    push {r4-r8, lr}                @ level, then the Input Mixer's levels and its On last, to the DSP as level codes
    sub sp, #8
    mov r6, r2
    adr.w r3, um_ctx                @ kept for a MIDI CC's one code (um_level_now)
    stmia r3, {r4, r5, r6}
    movs r7, #0                     @ the crosspoint: the setting's place after LEVEL_FIRST, in patch_usbmon's row order
um_levels_next:
    add.w r0, r7, #LEVEL_FIRST
    movs r1, #LEVEL_MAX
    adr.w r2, um_defaults
    ldrb r2, [r2, r7]
    mov r3, r7
    bl um_one
    adds r7, #1
    cmp r7, #N_LEVELS
    blo um_levels_next
    movs r7, #0
um_levels_input:
    adr r3, um_in
    add.w r3, r3, r7, lsl #2
    ldrh r0, [r3]
    ldrb r1, [r3, #2]
    ldrb r2, [r3, #3]
    add.w r3, r7, #IN_XP            @ its crosspoint: IN_XP + 4 side + input for a level, INPUT_ON_XP for On, the last
    cmp r7, #N_INPUT - 1
    it eq
    moveq r3, #INPUT_ON_XP
    bl um_one
    adds r7, #1
    cmp r7, #N_INPUT
    blo um_levels_input
    movs r7, #0
um_levels_out:                      @ each output's own level, after: codes OUT_XP + its row
    addw r0, r7, #OUTL_FIRST
    movs r1, #LEVEL_MAX
    movs r2, #SETTING_OUTPUT_MIXER_MAIN_L_LEVEL_DEFAULT
    add.w r3, r7, #OUT_XP
    bl um_one
    adds r7, #1
    cmp r7, #N_OUTS
    blo um_levels_out
    add sp, #8
    pop {r4-r8, pc}

um_level_now:                       @ r0 ID, r1 its value just stored, r3 its crosspoint: its one level code to the DSP, on the
    push {r4, r5, r6, lr}           @ trim the last send of path A used. A CC sends no more than this: um_apply's destination and
    adr.w r2, um_ctx                @ all 39 codes, from MIDI receive's task at a pedal sweep's rate, hung the unit [verified on unit]
    ldmia r2, {r4, r5, r6}
    cbz r4, 1f                      @ none sent yet: the first send of path A sends every level
    mov r2, r1
    movs r1, #LEVEL_MAX
    bl um_one
1:  pop {r4, r5, r6, pc}

um_one:                             @ r0 ID, r1 its max, r2 its default, r3 its crosspoint; r4, r5, r6 um_levels': its level code
    push {r7, lr}                   @ LEVEL_BASE + 128 * crosspoint + value (io_mix.asm xc_lvl)
    sub sp, #8                      @ the value {type, value} at sp
    mov r7, r3
    bl hxtra_setting_get
    ldr r1, =LEVEL_BASE
    add.w r1, r1, r7, lsl #7
    add r0, r1
    vmov s0, r0
    vcvt.f32.s32 s0, s0
    vstr s0, [sp, #4]
    movs r0, #FLOAT
    strb r0, [sp]
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, sp
    ldr r12, =PARAM_SEND
    blx r12
    add sp, #8
    pop {r7, pc}

um_defaults:                        @ each level's default, as hxtra_setting_get takes it
.irp k, MAIN_L_A_L, MAIN_L_A_R, MAIN_L_B_L, MAIN_L_B_R, MAIN_R_A_L, MAIN_R_A_R, MAIN_R_B_L, MAIN_R_B_R, SEND_L_A_L, SEND_L_A_R, SEND_L_B_L, SEND_L_B_R, SEND_R_A_L, SEND_R_A_R, SEND_R_B_L, SEND_R_B_R, PHONES_L_A_L, PHONES_L_A_R, PHONES_L_B_L, PHONES_L_B_R, PHONES_R_A_L, PHONES_R_A_R, PHONES_R_B_L, PHONES_R_B_R
    .byte SETTING_OUTPUT_MIXER_\k\()_DEFAULT
.endr

.thumb_func
um_midi:                            @ owns MIDI receive's call at 0x28d9b91a of CONTROLLERS_CC(table, 8, cc, value / 127.0): a CC in the
    push {r0-r6, lr}                @ Mixer's window, or learned (ml_cc), sets its level and sends path A again, as a turn; any other
    mov r4, r2                      @ goes on to the stock
    mov r5, r3
.if PANEL
    vmov s0, r5                     @ Panel MIDI first (src/m4/panel_midi.s): the CC with its value round(position * 127)
    vldr s1, um_127
    vmul.f32 s0, s0, s1
    vldr s1, um_half
    vadd.f32 s0, s0, s1
    vcvt.u32.f32 s0, s0
    vmov r1, s0
    mov r0, r4
    ldr r3, =PM_CC
    blx r3
    cbz r0, 1f
    add sp, #16                     @ taken
    pop {r4-r6, pc}
1:
.endif
.if LEARN
    mov r0, r4
    bl ml_cc
    cbz r0, 1f
    mov r1, r5
    bl ml_apply
    add sp, #16
    pop {r4-r6, pc}
1:
.endif
    movs r0, #SETTING_OUTPUT_MIXER_CC
    movs r1, #SETTING_OUTPUT_MIXER_CC_MAX
    movs r2, #SETTING_OUTPUT_MIXER_CC_DEFAULT
    bl hxtra_setting_get
    cbz r0, um_midi_stock           @ Off
    adr.w r1, um_cc_first
    ldrb r1, [r1, r0]
    subs r6, r4, r1
    cmp r6, #N_CCS - 1
    bhi um_midi_stock               @ outside the window (below it too: unsigned)
um_midi_level:
    bl um_cc_level
    add sp, #16
    pop {r4-r6, pc}
um_midi_stock:
    pop {r0-r6, lr}
    ldr.w r12, =CONTROLLERS_CC
    bx r12

um_cc_level:                        @ r6 a level's index in the window's order, r5 a controller's position 0..1 (a float's bits):
    push {r4-r6, lr}                @ the level set to it, as a turn
    vmov s0, r5
    vldr s1, um_steps
    vmul.f32 s0, s0, s1
    vldr s1, um_half
    vadd.f32 s0, s0, s1
    vcvt.u32.f32 s0, s0             @ round(value * 73): CC 0 Off, 127 +12 dB
    vmov r1, s0
    cmp r1, #LEVEL_MAX
    it hi
    movhi r1, #LEVEL_MAX
    add.w r0, r6, #LEVEL_FIRST      @ a level; past them an output's own, then an Input Mixer level
    cmp r6, #N_LEVELS
    it hs
    addhs.w r0, r6, #OUTL_FIRST - N_LEVELS
    cmp r6, #N_LEVELS + N_OUTS
    it hs
    addhs.w r0, r6, #INPUT_FIRST + 1 - N_LEVELS - N_OUTS
    mov r4, r0
    mov r5, r1
    bl hxtra_setting_set
    mov r3, r6                      @ its crosspoint, as um_levels sends it
    cmp r6, #N_LEVELS
    it hs
    addhs r3, r6, #OUT_XP - N_LEVELS
    cmp r6, #N_LEVELS + N_OUTS
    it hs
    subhs r3, r6, #N_LEVELS + N_OUTS - IN_XP
    mov r0, r4
    mov r1, r5
    bl um_level_now
    movs r0, #3                     @ Global Settings showing: repainted, so the Mixer page follows (src/m4/mixer_page.s)
    ldr r3, =UM_IS_CURRENT
    blx r3
    cbz r0, 1f
    movs r0, #0
    movs r1, #1
    ldr r3, =UM_REDRAW
    blx r3
1:  pop {r4-r6, pc}

HXTRA_SETTING_SET

.if LEARN
@ MIDI Learn: a knob held down on an HXtra setting, a level on the Mixer page (src/m4/mixer_page.s) or any of the virtual settings
@ in a Global Settings section (src/m4/virtual_settings.s virt_click), puts its ID in VIRT_HELD from the press to the release, and
@ the next controller binds to it; a setting keeps one controller, and a learned CC wins over the Mixer's window. ACTION held and
@ the knob pressed lets the setting's controllers go (ml_forget), as the stock Edit view takes a parameter's controller off.
@ The bindings are HXtra's store's record ML_TAG: a byte a source (CC 0..127, EXP 1 and 2), the setting's ID - ML_BASE, 0 for none.
@ A controller's position sets a level as the Mixer's window does (one code to the DSP), any other setting to round(position * its
@ max) (VIRT_POS), heard by what hooks CHANGED. Stock MIDI receive keeps CC 0..3, 32 and 49..81 for itself, so those never come here.
.equ ML_TAG, 2
.equ ML_EXP, 128                    @ EXP 1's place in the table, EXP 2's next
.equ ML_CCS, 130
.equ ML_BASE, 0xcb                  @ below the first virtual ID, 0xcc
.equ CHANGED_ALL, 0x28dceb31        @ (view, ID): Global Settings' slot repaint after a change, and what is chained after it
@ Forget All: the stock confirmation dialog (the view 0x28dcc724 shows: Knob 1 Cancel, Knob 3 OK; "Swap FS1 and FS2?", "Clear custom
@ name?") with a kind of HXtra's. Its paint (0x28dcc58c) and its OK (0x28dcc4a8) switch on DLG_KIND, 0..4 the stock's; for any other
@ the paint calls DLG_CLOSE and the OK only DLG_DONE: ml_dlg_paint and ml_dlg_ok own those two calls.
.equ DLG_KIND, 0x28128244           @ the dialog's kind; its two arguments follow
.equ DLG_REQUEST, 0x28d9675f        @ the "Clear custom name?" opener 0x28d96754 past its push and its store of kind 3: the UI task's
                                    @ request 0x800 (the dialog view) and its wake-up; it pops {r4, pc}
.equ DLG_CLOSE, 0x28d967b1          @ () the dialog closed: the UI task's request 0x1000
.equ DLG_DONE, 0x28d9625d           @ () what the OK calls after a kind's action
.equ STR_SET, 0x28daad95            @ (string, text): the dialog's text, as its paint sets it
.equ DLG_TIMER, 0x28128240          @ the dialog's countdown to closing itself: 300 for every kind but 3 ("Clear custom name?"); 0 none
.equ ML_DLG, 5                       @ HXtra's kind; back from the dialog, src/m4/mixer_page.s mp_enter keeps the Mixer's page for it

ml_dlg_open:                        @ (from um_changed) the dialog, as HXtra's kind; the press's Learn hold ends here, as the dialog
    ldr r3, =VIRT_HELD              @ takes the release
    movs r2, #0
    strh r2, [r3]
    ldr r3, =DLG_KIND
    movs r2, #ML_DLG
    strb r2, [r3]
    push {r4, lr}
    ldr r3, =DLG_REQUEST
    bx r3

.thumb_func
ml_dlg_paint:                       @ owns the dialog paint's call at 0x28dcc6ee of DLG_CLOSE (a kind it does not know): HXtra's kind
    ldr r3, =DLG_KIND               @ gets its text in the paint's string at sp + 8, as the stock kinds' cases set it
    ldrb r3, [r3]
    cmp r3, #ML_DLG
    bne 1f
    ldr r3, =DLG_TIMER              @ asking as "Clear custom name?" does: no countdown
    movs r1, #0
    str r1, [r3]
    add r0, sp, #8
    adr.w r1, ml_dlg_text
    ldr r3, =STR_SET
    bx r3
1:  ldr r3, =DLG_CLOSE
    bx r3

.thumb_func
ml_dlg_ok:                          @ owns the dialog OK's call at 0x28dcc4f2 of DLG_DONE: HXtra's kind forgets every binding, and the
    ldr r3, =DLG_KIND               @ OK goes on to close the dialog
    ldrb r3, [r3]
    cmp r3, #ML_DLG
    beq ml_clear
    ldr r3, =DLG_DONE
    bx r3

ml_clear:                           @ every source let go
    push {r4, lr}
    bl ml_load
    cbz r0, 1f
    movs r1, #0
    movs r2, #ML_CCS
2:  subs r2, #1
    strb r1, [r0, r2]
    bne 2b
    bl ml_put
1:  pop {r4, pc}

.thumb_func
um_exp:                             @ owns the EXP listener's tail call at 0x28d947fe of CONTROLLERS_CC(table, 1 or 2, -, position 0..1
    push {r0-r6, lr}                @ as a float): a pedal learned to a level sets it too, and the stock still gets every move, so the
    mov r5, r3                      @ pedal keeps what the preset assigns it
    adds r0, r1, #ML_EXP - 1
    bl ml_cc
    cbz r0, 1f
    mov r1, r5
    bl ml_apply
1:  pop {r0-r6, lr}
    ldr.w r12, =CONTROLLERS_CC
    bx r12
.equ F_LOADED, 1

ml_cc:                              @ r0 a source (CC 0..127, EXP 1/2 at ML_EXP) -> r0 the ID learned to it, or 0; a setting held binds it first
    push {r4-r6, lr}
    mov r4, r0
    cmp r4, #ML_CCS
    bhs ml_none
    cmp r4, #ML_EXP
    bhs 4f
    adr.w r0, ml_fixed              @ a CC the fixed MIDI maps own (Panel MIDI's, the Output Mixer's windows) is never learned or
    lsrs r1, r4, #5                 @ bound: a held setting stays held, and the CC goes on to the stock
    ldr r0, [r0, r1, lsl #2]
    and r1, r4, #31
    lsrs r0, r0, r1
    lsls r0, r0, #31
    bne ml_none
4:  bl ml_load
    cbz r0, ml_none
    mov r5, r0
    ldr r6, =VIRT_HELD
    ldrh r0, [r6]
    cbz r0, 1f
    movs r1, #0                     @ one binding a press
    strh r1, [r6]
    subs r6, r0, #ML_BASE
    ble 1f
    cmp r6, #255
    bhi 1f
    mov r0, r6
    bl ml_drop                      @ the setting's earlier controller let go
    strb r6, [r5, r4]
    bl ml_put
1:  ldrb r0, [r5, r4]
    cbz r0, 2f
    adds r0, #ML_BASE
2:  pop {r4-r6, pc}
ml_none:
    movs r0, #0
    pop {r4-r6, pc}

ml_apply:                           @ r0 a learned setting's ID, r1 its controller's position 0..1 (a float's bits): set, as a turn
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    bl ml_index
    subs r6, r0, #1
    blt 1f
    bl um_cc_level                  @ a level: one code to the DSP, as the Mixer's window
    pop {r4-r6, pc}
1:  mov r0, r4
    mov r1, r5
    ldr r3, =VIRT_POS
    blx r3
    cmp r0, #1
    bne 2f
    movs r0, #3
    ldr r3, =UM_IS_CURRENT
    blx r3
    mov r6, r0
    adr.w r0, ml_view
    cbz r6, 3f
    ldr r0, [r0, #-4]               @ Global Settings showing: its panel (ml_panel), so the stock repaints the setting's slot
    cbnz r0, 3f
    adr.w r0, ml_view
3:  mov r1, r4
    ldr r3, =CHANGED_ALL
    blx r3
    cbz r6, 2f
    movs r0, #0                     @ and a drawn Mixer page, which the stock repaint does not know, as um_cc_level does
    movs r1, #1
    ldr r3, =UM_REDRAW
    blx r3
2:  pop {r4-r6, pc}

.thumb_func
ml_forget:                          @ r0 a setting's ID: its learned controllers let go (ACTION held and its knob pressed)
    push {r4, lr}
    subs r4, r0, #ML_BASE
    ble 1f
    bl ml_load
    cbz r0, 1f
    mov r0, r4
    bl ml_drop
    bl ml_put
1:  pop {r4, pc}

ml_load:                            @ -> r0 the table, read from the store once the store has loaded; 0 before that
    push {r4, lr}
    adr.w r4, ml_table
    ldrb r0, [r4, #-1]
    cbnz r0, 1f
    ldr r1, =HS_DATA
    ldr r1, [r1]
    tst r1, #F_LOADED
    beq 2f
    movs r0, #ML_TAG
    mov r1, r4
    movs r2, #ML_CCS
    ldr r12, =HS_GET
    blx r12
    movs r0, #1
    strb r0, [r4, #-1]
1:  mov r0, r4
    pop {r4, pc}
2:  movs r0, #0
    pop {r4, pc}

ml_drop:                            @ r0 a table byte: every source learned to it let go
    adr.w r1, ml_table
    movs r2, #0
    movs r12, #0
1:  ldrb r3, [r1, r2]
    cmp r3, r0
    it eq
    strbeq r12, [r1, r2]
    adds r2, #1
    cmp r2, #ML_CCS
    blo 1b
    bx lr

ml_put:                             @ the table into the store (written after the next settings save job, when it changed)
    adr.w r1, ml_table
    movs r0, #ML_TAG
    movs r2, #ML_CCS
    ldr r12, =HS_PUT
    bx r12

ml_index:                           @ r0 a setting ID -> r0 its index in the window's order + 1, or 0 for one that is not a level
    subw r1, r0, #LEVEL_FIRST
    cmp r1, #N_LEVELS
    blo 1f
    subw r1, r0, #OUTL_FIRST
    cmp r1, #N_OUTS
    bhs 2f
    adds r1, #N_LEVELS
    b 1f
2:  subw r1, r0, #INPUT_FIRST + 1
    cmp r1, #N_INPUT - 1
    bhs 3f
    adds r1, #N_LEVELS + N_OUTS
1:  adds r0, r1, #1
    bx lr
3:  movs r0, #0
    bx lr

.ltorg
ml_dlg_text:
    .asciz "Forget MIDI Learn?"
.p2align 2
ml_panel:                           @ the Global Settings panel, as its page paint last had it (um_page); ml_view must follow it
    .word 0
ml_view:                            @ a view no Global Settings section matches (+0xa): CHANGED repaints nothing, and what is chained
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff      @ after it hears the change
    .byte 0, 0, 0
ml_loaded:                          @ 1 once the table has been read from the store
    .byte 0
ml_table:
    .space ML_CCS
.p2align 2
ml_fixed:                           @ one bit a CC 0..127: 9, 11..20, 37..42
    .word 0x1ffa00, 0x7e0, 0, 0
.endif

.p2align 2
um_steps:
    .float 73.0                     @ LEVEL_MAX
um_half:
    .float 0.5
um_127:
    .float 127.0
um_cc_first:                        @ by the setting's value: the window's first CC (output_mixer.CC_FIRST)
    .byte 0, 82, 90
.p2align 2
um_in:                              @ the Input Mixer's settings as um_levels sends them, the levels then On: {ID, max, default}
.irp k, L_MAIN_L, L_MAIN_R, L_RETURN_L, L_RETURN_R, R_MAIN_L, R_MAIN_R, R_RETURN_L, R_RETURN_R, ON
    .hword SETTING_INPUT_MIXER_\k
    .byte SETTING_INPUT_MIXER_\k\()_MAX, SETTING_INPUT_MIXER_\k\()_DEFAULT
.endr
.p2align 1
.else
.set um_code, um_setting            @ no Output Mixer: the code is the setting, and the module is as before it
.endif

um_setting:                         @ -> r0 the setting, 0..its max
    push {r3, lr}
    movs r0, #SETTING_USB_MONITOR_PATH_A
    movs r1, #SETTING_USB_MONITOR_PATH_A_MAX
    movs r2, #SETTING_USB_MONITOR_PATH_A_DEFAULT
    bl hxtra_setting_get
    pop {r3, pc}

HXTRA_SETTING_GET

.ltorg
.p2align 2                          @ um_ctx takes stm/ldm, which fault on an unaligned address: the pool above may be empty
um_sent:                            @ what um_send last sent for path A: its destination in byte 0, the mode code in byte 1
    .word 0xffff
.if IO_MIX
um_ctx:                             @ um_levels' parameter context, the app's instance and the trim's handle, 0 before any
    .word 0, 0, 0
.endif
