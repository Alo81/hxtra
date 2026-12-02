@ mixer_page.s - the Mixer section's drawn pages (tools/features/mixer_page.py): one output, or one side of the Input block, a page,
@ over the whole screen. Knobs 1..3 and the Lower Knob turn its four sources' levels, the Upper Knob its own level, each as the
@ stock step steps a Global Setting (the Upper and Lower Knob send one count a detent, so theirs count four); a knob's press sets
@ its level's default, or at the default its press value (0 dB <-> Off). The section and its pages are the stock Global Settings
@ view's: PAGE< and PAGE> step them, round from the last to the first and back; VIEW leaves; Global Settings opened again starts
@ at Ins/Outs, not here. A turn or press on a drawn page is taken from the stock handler (its knob or key code is made one the
@ handler ignores, and put back after it), the level stored as a slot's would be, and the view told through 0x28dceb30 (view, ID),
@ which src/m4/usb_monitor.s chains to send it to the DSP. Each paint of the top view and of the bottom half ends with the page
@ drawn straight into the framebuffer: the top half every output's levels as small faders, the shown one lit, the bottom half the
@ four knobs' levels; leaving a drawn page clears the screen and marks the top view's texts and icons to be drawn again, as
@ coming back from Global EQ does.
.syntax unified
.thumb
.include "hxtra.inc"
.include "mixer_page.inc"           @ MP_CAT, MP_FIRST, MP_PAGES, N_COLS, N_SRC, ...; MP_IDS, MP_DEFS, MP_PRESS, MP_LABELS, MP_TITLES, MP_PAIRS, MP_TGEO, MP_RGEO
.equ SECTION, 0xa                   @ the Global Settings view's current section (category)
.equ PAGE, 0xb                      @ and its page
.equ MODE, 0x44                     @ 0 while it shows the settings
.equ ACTION_HELD, 0x45              @ ACTION pressed (its release opens the action panel)
.equ LEFT_HELD, 0x46                @ PAGE< pressed (its release steps), PAGE> pressed
.equ RIGHT_HELD, 0x47
.equ LAST, MP_FIRST + MP_PAGES - 1  @ the section's last page
.equ KNOB, 1                        @ in an event: the knob (turns) or the key code (keys)
.equ ARG, 4                         @ a turn's delta, a key's type (1 press, 2 release)
.equ IGNORED_KNOB, 9                @ a knob the turn handler ignores (it takes 0..3)
.equ IGNORED_KEY, 3                 @ a key code the key handler ignores on a press
.equ PAGE_LEFT, 7
.equ OPEN_MARK, 0x80                @ in the section, from long_press.s: the Mixer, opened by its Mixer function
.equ DLG_KIND, 0x28128244           @ the stock confirmation dialog's kind: 5 MIDI Learn's Forget All (src/m4/usb_monitor.s ml_dlg_open)
.equ ML_DLG, 5
.equ DLG_SPENT, 0xff                @ a kind no dialog has, once mp_enter has seen HXtra's (each stock opener sets its own)
.equ PAGE_RIGHT, 8
.equ CHANGED, 0x28dceb31            @ (view, ID): the slot showing ID repainted; usb_monitor.s sends the level from here
.equ PAGE_PAINT, 0x28dce855         @ (view): the section's page painted
.equ TOP_UPDATE, 0x28dcf4d9         @ (top view): its strip and title set again, as after a page step
.equ SECTION_SET, 0x28dcf53d        @ (top view, section): the strip and title for that section, as the Upper Knob's step does
.equ LOCK, 0x28e24971               @ the widget lock, as the page step takes it
.equ UNLOCK, 0x28e24ae9
.equ REDRAW, 0x28db8509             @ (full, partial)
.equ CLEAR, 0x28db8555              @ (): the framebuffer painted next, black
.equ IS_CURRENT, 0x28d96135         @ (view) -> 1 when it is the current view
.equ GLOBAL_VIEW, 3
.equ TEXT_INVAL, 0x28e24be1         @ (text widget): drawn again on the next paint, when visible
.equ IMAGE_INVAL, 0x28e24c81        @ (image widget): the same
.equ SETTINGS_CTX, 0x28e007ed       @ () -> what the stock step takes first
.equ STEP_MATH, 0x28dfe6a9          @ (ctx, limits, cur, delta, out, class, how): the stock knob step, 4 encoder counts a step
.equ INT, 2
.equ FILL, 0x100017e9               @ (fb, x, y, w, h, colour, anchor)
.equ TEXT, 0x28db7aa5               @ (fb, text, length, x, y, font, colour, anchor, mode): mode 1 the glyphs' pixels only
.equ GEO, 12                        @ a layout entry
@ the top half: a group of N_COLS faders for each drawn page, GROUP px apart, FADER px a fader
.equ GROUP, 40
.equ FADER, 7
.equ FADER_W, 5
.equ FADER_X, 4                     @ a group's first fader from its left
@ MP_TGEO: the bottom labels (N_SRC), the bottom values (N_SRC), then these
.equ T_TITLE, 2 * N_SRC
.equ T_LEVEL, T_TITLE + 1
.equ T_PAIR, T_TITLE + 2            @ a pair's name: the shown one's, then the others'
.equ T_SIDE, T_TITLE + 4            @ a group's L or R: the same
@ MP_RGEO: the bottom bars' backs (N_SRC), their lit parts (N_SRC), then these
.equ R_BACK, 2 * N_SRC              @ a fader's back: the shown group's, then the others'
.equ R_SRC, R_BACK + 2              @ a source's lit part: the same
.equ R_OUT, R_BACK + 4              @ an output's own level's lit part: the same
@ mp_data
.equ D_PANEL, 0                     @ the Global Settings view, as its handlers last had it
.equ D_TOP, 4                       @ its top view, as its paint last had it
.equ D_EVENT, 8                     @ the event whose knob or key code was changed, or 0
.equ D_SAVED, 12                    @ that code
.equ D_SHOWN, 13                    @ the drawn page shown, plus 1; 0 none
.equ D_RESTORE, 14                  @ 1: the stock screen is back, mp_restore due once the handler has let the widget lock go
.equ D_FB, 16                       @ the framebuffer being painted

.thumb_func
mp_page:                            @ r0 the view -> r0 its drawn page 0..MP_PAGES - 1, or -1 (r1 clobbered)
    cbz r0, 1f
    ldrb.w r1, [r0, #MODE]
    cbnz r1, 1f
    ldrb r1, [r0, #SECTION]
    cmp r1, #MP_CAT
    bne 1f
    ldrb r1, [r0, #PAGE]
    subs r1, #MP_FIRST
    cmp r1, #MP_PAGES
    bhs 1f                          @ unsigned: the pages before MP_FIRST too
    mov r0, r1
    bx lr
1:  mov.w r0, #-1
    bx lr

.thumb_func
mp_get:                             @ r0 a column of the table (page * N_COLS + column) -> r0 its value, r1 its ID (0: none)
    push {r4, lr}
    adr.w r3, mp_ids
    ldrh.w r4, [r3, r0, lsl #1]
    adr.w r3, mp_defs
    ldrb r2, [r3, r0]
    movs r0, #0
    cbz r4, 1f
    mov r0, r4
    movs r1, #MAXV
    bl hxtra_setting_get
1:  mov r1, r4
    pop {r4, pc}

.thumb_func
mp_step:                            @ r0 ID, r1 value, r2 encoder counts -> r0 the value the stock step goes to
    push {r4, r5, r6, lr}
    sub sp, #72                     @ the step's stack arguments, its limits record at sp+16, current at sp+56, out at sp+64
    mov r4, r1
    mov r5, r2
    movs r2, #INT
    movs r3, #0
    str r3, [sp, #16]               @ {0, ID, {int, value}, {int, 0}, {int, max}, {int, default}}, as virtual_settings.s fill
    str r0, [sp, #20]
    strb r2, [sp, #24]
    str r4, [sp, #28]
    strb r2, [sp, #32]
    str r3, [sp, #36]
    strb r2, [sp, #40]
    movs r3, #MAXV
    str r3, [sp, #44]
    strb r2, [sp, #48]
    str r4, [sp, #52]
    strb r2, [sp, #56]
    str r4, [sp, #60]
    ldr r3, =SETTINGS_CTX
    blx r3
    add r1, sp, #64
    str r1, [sp]                    @ out
    movs r1, #0
    str r1, [sp, #4]                @ class
    movs r1, #1
    str r1, [sp, #8]                @ how: the knob's
    add r1, sp, #16
    add r2, sp, #56
    mov r3, r5
    ldr r12, =STEP_MATH
    blx r12
    cmp r0, #0
    blt 1f
    ldrb r0, [sp, #64]
    cmp r0, #INT
    bne 1f
    ldr r4, [sp, #68]
    cmp r4, #MAXV
    it hi
    movhi r4, #MAXV
1:  mov r0, r4
    add sp, #72
    pop {r4, r5, r6, pc}

.thumb_func
mp_store:                           @ r0 ID, r1 value, r2 the view: stored, the view and the DSP told, the screen repainted
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r2
    bl hxtra_setting_set
    mov r0, r5
    mov r1, r4
    ldr r3, =CHANGED
    blx r3
    movs r0, #0
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
    pop {r4, r5, r6, pc}

.thumb_func
mp_take:                            @ r0 the event, r1 its code now, r2 mp_data -> r1 the column of the code 0..4 (Knob 1..3, Lower, Upper)
    str r0, [r2, #D_EVENT]
    ldrb r3, [r0, #KNOB]
    strb r3, [r2, #D_SAVED]
    strb r1, [r0, #KNOB]
    mov r1, r3
    cmp r1, #3
    it hs
    eorhs r1, r1, #7                @ 3 (the Upper Knob) is column 4, 4 (the Lower Knob) column 3
    bx lr

.thumb_func
mp_turn:                            @ before the Global Settings turn handler (event, view)
    push {r3-r7, lr}
    mov r4, r0
    mov r5, r1
    adr.w r6, mp_data
    str r5, [r6, #D_PANEL]
    mov r0, r5
    bl mp_page
    subs r7, r0, #0
    blt mp_turned
    ldrb r1, [r4, #KNOB]
    cmp r1, #4
    bhi mp_turned
    mov r0, r4
    movs r1, #IGNORED_KNOB
    mov r2, r6
    bl mp_take
    ldr r6, [r4, #ARG]
    cmp r1, #3
    it hs
    lslhs r6, r6, #2                @ the Upper and Lower Knob: a detent is one count, and one step here
    add.w r0, r7, r7, lsl #2
    add r0, r1
    bl mp_get
    cbz r1, mp_turned
    mov r7, r0
    mov r4, r1
    mov r2, r6
    mov r1, r7
    mov r0, r4
    bl mp_step
    cmp r0, r7
    beq mp_turned
    mov r1, r0
    mov r0, r4
    mov r2, r5
    bl mp_store
mp_turned:
    pop {r3-r7, pc}

.thumb_func
mp_key:                             @ before the Global Settings key handler (event, view): a knob's press, or a page step round
    push {r3-r7, lr}
    mov r4, r0
    mov r5, r1
    adr.w r6, mp_data
    str r5, [r6, #D_PANEL]
    ldr r0, [r4, #ARG]
    cmp r0, #2
    beq mp_release
    cmp r0, #1
    bne mp_keyed
    mov r0, r5
    bl mp_page
    subs r7, r0, #0
    blt mp_keyed
    ldrb r1, [r4, #KNOB]
    cmp r1, #4
    bhi mp_keyed
    mov r0, r4
    movs r1, #IGNORED_KEY
    mov r2, r6
    bl mp_take
    add.w r7, r7, r7, lsl #2
    add r7, r1
    mov r0, r7
    bl mp_get
    cbz r1, mp_keyed
.if ML_HELD
    ldrb.w r3, [r5, #ACTION_HELD]   @ ACTION held: this level's learned CC let go, and nothing else; its release then opens no panel
    cbz r3, 2f
    movs r3, #0
    strb.w r3, [r5, #ACTION_HELD]
    mov r0, r1
    ldr r3, =ML_FORGET
    blx r3
    b mp_keyed
2:  ldr r3, =ML_HELD                @ held down, a CC now binds to this level (MIDI Learn)
    strh r1, [r3]
.endif
    adr.w r3, mp_defs
    ldrb r2, [r3, r7]
    cmp r0, r2
    bne 1f
    adr.w r3, mp_press              @ at its default: its press value
    ldrb r2, [r3, r7]
1:  mov r0, r1
    mov r1, r2
    mov r2, r5
    bl mp_store
mp_keyed:
    pop {r3-r7, pc}
mp_release:                         @ PAGE> released on the section's last page, PAGE< on its first: round to the other end
.if ML_HELD
    ldr r0, =ML_HELD                @ any release ends MIDI Learn's hold (src/m4/usb_monitor.s ml_cc)
    movs r1, #0
    strh r1, [r0]
.endif
    ldrb.w r0, [r5, #MODE]
    cmp r0, #0
    bne mp_keyed
    ldrb r0, [r5, #SECTION]
    cmp r0, #MP_CAT
    bne mp_keyed
    ldrb r1, [r4, #KNOB]
    ldrb r2, [r5, #PAGE]
    cmp r1, #PAGE_RIGHT
    bne 1f
    ldrb.w r3, [r5, #RIGHT_HELD]
    cmp r3, #0
    beq mp_keyed
    cmp r2, #LAST
    bne mp_keyed
    movs r2, #0
    b 2f
1:  cmp r1, #PAGE_LEFT
    bne mp_keyed
    ldrb.w r3, [r5, #LEFT_HELD]
    cmp r3, #0
    beq mp_keyed
    cmp r2, #0
    bne mp_keyed
    movs r2, #LAST
2:  strb r2, [r5, #PAGE]
    movs r3, #0                     @ the stock release then finds no press to step for
    strb.w r3, [r5, #LEFT_HELD]
    strb.w r3, [r5, #RIGHT_HELD]
    ldr r3, =LOCK                   @ as the stock page step: the page, then the top view, under the widget lock
    blx r3
    mov r0, r5
    ldr r3, =PAGE_PAINT
    blx r3
    ldr r0, [r5]
    ldr r3, =TOP_UPDATE
    blx r3
    ldr r3, =UNLOCK
    blx r3
    b mp_keyed

.thumb_func
mp_done:                            @ after either handler (event, view): the event's code back as it came; a due restore, now that
    adr.w r2, mp_data               @ no widget lock is held
    ldr r1, [r2, #D_EVENT]
    cmp r1, r0
    bne 1f
    ldrb r3, [r2, #D_SAVED]
    strb r3, [r0, #KNOB]
    movs r3, #0
    str r3, [r2, #D_EVENT]
1:  ldrb r3, [r2, #D_RESTORE]
    cbz r3, 2f
    movs r3, #0
    strb r3, [r2, #D_RESTORE]
    push {r4, lr}
    ldr r4, [r2, #D_PANEL]
    bl mp_restore
    ldr r3, =LOCK                   @ the page painted again: the UI loop may have drawn its columns since the step (and taken
    blx r3                          @ them as drawn), before the clear wiped them
    mov r0, r4
    ldr r3, =PAGE_PAINT
    blx r3
    ldr r3, =UNLOCK
    blx r3
    pop {r4, pc}
2:  bx lr

.thumb_func
mp_enter:                           @ before the Global Settings panel's first-show setup (-, -, view): left in the Mixer, it opens at Ins/Outs;
    ldr r3, =DLG_KIND               @ opened by long press's Mixer (src/m4/long_press.s, OPEN_MARK), at the first drawn page; back from
    ldrb r1, [r3]                   @ Forget All's dialog, at the page it left
    cmp r1, #ML_DLG
    bne 3f
    movs r1, #DLG_SPENT
    strb r1, [r3]
    bx lr
3:  ldrb r3, [r2, #SECTION]
    movs r1, #0
    movs r0, #0
    cmp r3, #MP_CAT | OPEN_MARK
    itt eq
    moveq r1, #MP_CAT
    moveq r0, #MP_FIRST
    beq 2f
    cmp r3, #MP_CAT
    bne 1f
2:  push {r4, lr}
    mov r4, r2
    movs r3, #0
    strb r1, [r4, #SECTION]
    strb r0, [r4, #PAGE]
    adr.w r0, mp_data
    strb r3, [r0, #D_SHOWN]
    ldr r0, [r4]
    ldr r3, =SECTION_SET
    blx r3
    pop {r4, pc}
1:  bx lr

.thumb_func
mp_section:                         @ after the section's page paint (view): a drawn page repainted, or the stock screen back. The
                                    @ page step paints under the widget lock, and mp_restore's frame clear takes the UI loop's
                                    @ paint lock (0x281f3d30), which the loop holds while the views' paints take the widget lock:
                                    @ cleared here, the two tasks deadlocked (the unit froze, then the watchdog reset it). So the
                                    @ restore waits for mp_done, after the key or turn handler, outside the lock, as stock clears.
    push {r4, r5, r6, lr}
    mov r4, r0
    adr.w r5, mp_data
    str r4, [r5, #D_PANEL]
    bl mp_page
    ldrb r6, [r5, #D_SHOWN]
    adds r1, r0, #1
    strb r1, [r5, #D_SHOWN]
    beq 2f
    movs r0, #0
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
    pop {r4, r5, r6, pc}
2:  cbz r6, 3f
    movs r1, #1
    strb r1, [r5, #D_RESTORE]
3:  pop {r4, r5, r6, pc}

.thumb_func
mp_restore:                         @ the stock screen back, as on coming back from Global EQ
    push {r4, r5, r6, lr}
    ldr r3, =CLEAR
    blx r3
    adr.w r0, mp_data
    ldr r4, [r0, #D_TOP]
    cbz r4, 2f
    add.w r0, r4, #8                @ the top view's texts (its constructor's), then the strip's six icons
    ldr r3, =TEXT_INVAL
    blx r3
    add.w r0, r4, #0x60
    ldr r3, =TEXT_INVAL
    blx r3
    add.w r0, r4, #0x90
    ldr r3, =TEXT_INVAL
    blx r3
    add.w r5, r4, #0x110
    movs r6, #6
1:  mov r0, r5
    ldr r3, =IMAGE_INVAL
    blx r3
    adds r5, #0x24
    subs r6, #1
    bne 1b
2:  movs r0, #1
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
    pop {r4, r5, r6, pc}

.thumb_func
mp_showing:                         @ () -> r0 the drawn page on screen 0..MP_PAGES - 1, or -1 (src/m4/mixer_meter.s asks, as it paints)
    push {r4, lr}
    movs r0, #GLOBAL_VIEW
    ldr r3, =IS_CURRENT
    blx r3
    cbz r0, 1f
    adr.w r0, mp_data
    ldr r0, [r0, #D_PANEL]
    bl mp_page
    pop {r4, pc}
1:  mov.w r0, #-1
    pop {r4, pc}

.thumb_func
mp_draw_top:                        @ after the top view's paint (fb, view)
    adr.w r2, mp_data
    str r1, [r2, #D_TOP]
.thumb_func
mp_draw:                            @ after the bottom half's paint (fb, fb): a drawn page over all of it
    push {r4, lr}
    mov r4, r0
    movs r0, #GLOBAL_VIEW
    ldr r3, =IS_CURRENT
    blx r3
    cbz r0, 1f
    adr.w r0, mp_data
    ldr r0, [r0, #D_PANEL]
    bl mp_page
    cmp r0, #0
    blt 1f
    mov r1, r0
    mov r0, r4
    bl mp_paint
1:  pop {r4, pc}

.thumb_func
mp_paint:                           @ r0 the framebuffer, r1 the drawn page
    push {r4-r10, lr}
    sub sp, #24                     @ a text at sp
    adr.w r4, mp_data
    str r0, [r4, #D_FB]
    mov r5, r1
    adr.w r0, mp_screen
    movs r1, #0
    movw r2, #320
    movs r3, #240
    bl mp_rect
    adr.w r0, mp_titles             @ the title: the page's output, at the left
    movs r1, #TITLE_LEN
    mla r0, r5, r1, r0
    adr.w r1, mp_tgeo + 96          @ GEO * T_TITLE
    ldrh r2, [r1]
    bl mp_text
    add.w r0, r5, r5, lsl #2        @ its own level, at the right: "Level -6dB"
    adds r0, #N_COLS - 1
    bl mp_get
    cbz r1, 1f
    mov r1, sp
    adr.w r2, mp_level
    ldr r3, [r2]
    str r3, [r1], #4
    ldrh r3, [r2, #4]
    strh r3, [r1], #2
    bl mp_fmt
    mov r0, sp
    adr.w r1, mp_tgeo + 108         @ GEO * T_LEVEL
    ldrh r2, [r1]
    bl mp_text
1:  movs r6, #0                     @ the top half: each drawn page's faders
mp_group:
    movs r7, #0
mp_fader:
    add.w r0, r6, r6, lsl #2
    add r0, r7
    bl mp_get
    cmp r1, #0
    beq mp_fader_next
    mov r8, r0
    movs r0, #GROUP                 @ r9 its x
    movs r1, #FADER
    mul r9, r6, r0
    mla r9, r7, r1, r9
    add.w r9, r9, #FADER_X
    subs r10, r6, r5                @ r10 0 for the shown group, else 1
    it ne
    movne r10, #1
    adr.w r0, mp_rgeo + 96          @ GEO * R_BACK
    movs r1, #GEO
    mla r0, r10, r1, r0
    mov r1, r9
    movs r2, #FADER_W
    ldrh r3, [r0, #6]
    bl mp_rect
    adr.w r0, mp_rgeo + 96
    ldrh r3, [r0, #6]               @ the lit part: as high as the level
    mul r3, r3, r8
    movs r1, #MAXV
    udiv r3, r3, r1
    cbz r3, mp_fader_next
    cmp r7, #N_COLS - 1
    ite eq
    addeq.w r0, r10, #R_OUT
    addne.w r0, r10, #R_SRC
    movs r1, #GEO
    adr.w r2, mp_rgeo
    mla r0, r0, r1, r2
    mov r1, r9
    movs r2, #FADER_W
    bl mp_rect
mp_fader_next:
    adds r7, #1
    cmp r7, #N_COLS
    blo mp_fader
    subs r10, r6, r5                @ under the group: L or R
    it ne
    movne r10, #1
    adr.w r0, mp_side_r
    tst r6, #1
    it eq
    addeq r0, #2                    @ mp_side_l
    adds r1, r10, #T_SIDE
    movs r2, #GEO
    adr.w r3, mp_tgeo
    mla r1, r1, r2, r3
    movs r2, #GROUP
    mul r2, r6, r2
    adds r2, #GROUP / 2
    bl mp_text
    tst r6, #1                      @ over each pair of groups: its name
    beq 2f
    eor r0, r6, r5
    cmp r0, #1                      @ the shown page in this pair: r6 and r5 differ only in bit 0
    ite ls
    movls r10, #0
    movhi r10, #1
    lsrs r0, r6, #1
    movs r1, #PAIR_LEN
    adr.w r2, mp_pairs
    mla r0, r0, r1, r2
    adds r1, r10, #T_PAIR
    movs r2, #GEO
    adr.w r3, mp_tgeo
    mla r1, r1, r2, r3
    movs r2, #GROUP
    mul r2, r6, r2                  @ the pair's middle: the odd group's left edge
    bl mp_text
2:  adds r6, #1
    cmp r6, #MP_PAGES
    blo mp_group
    movs r6, #0                     @ the bottom half: the four knobs' sources
    add.w r7, r5, r5, lsl #2
mp_column:
    add.w r0, r7, r6
    bl mp_get
    cmp r1, #0
    beq mp_next
    mov r8, r0
    adds r0, r7, r6
    movs r1, #LABEL_LEN
    adr.w r2, mp_labels
    mla r0, r0, r1, r2
    adr.w r1, mp_tgeo
    movs r3, #GEO
    mla r1, r6, r3, r1
    ldrh r2, [r1]
    bl mp_text
    mov r0, r8
    mov r1, sp
    bl mp_fmt
    adr.w r1, mp_tgeo + 48          @ GEO * N_SRC
    movs r3, #GEO
    mla r1, r6, r3, r1
    mov r0, sp
    ldrh r2, [r1]
    bl mp_text
    adr.w r9, mp_rgeo
    movs r3, #GEO
    mla r9, r6, r3, r9
    mov r0, r9
    ldrh r1, [r9]
    ldrh r2, [r9, #4]
    ldrh r3, [r9, #6]
    bl mp_rect
    ldrh r2, [r9, #4]               @ the lit part: as wide as the level is high
    mul r2, r2, r8
    movs r3, #MAXV
    udiv r2, r2, r3
    cbz r2, mp_next
    add.w r0, r9, #GEO * N_SRC
    ldrh r1, [r9]
    ldrh r3, [r9, #6]
    bl mp_rect
mp_next:
    adds r6, #1
    cmp r6, #N_SRC
    blo mp_column
    add sp, #24
    pop {r4-r10, pc}

.thumb_func
mp_text:                            @ r0 the NUL-ended text, r1 its layout entry (y, font, anchor, colour), r2 x
    push {r4, lr}
    sub sp, #24
    ldrh r3, [r1, #2]
    str r3, [sp]                    @ y
    ldrb r3, [r1, #4]
    str r3, [sp, #4]                @ font
    ldr r3, [r1, #8]
    str r3, [sp, #8]                @ colour
    ldrb r3, [r1, #5]
    str r3, [sp, #12]               @ anchor
    movs r3, #1
    str r3, [sp, #16]               @ mode 1
    mov r3, r2
    mov r1, r0
    movs r2, #16                    @ the renderer draws to the NUL; the length only tells it from 0 and 1
    adr.w r0, mp_data
    ldr r0, [r0, #D_FB]
    ldr r12, =TEXT
    blx r12
    add sp, #24
    pop {r4, pc}

.thumb_func
mp_rect:                            @ r0 its layout entry (y, colour), r1 x, r2 w, r3 h: from its bottom left corner
    push {r4, lr}
    sub sp, #16
    str r3, [sp]                    @ h
    ldr r3, [r0, #8]
    str r3, [sp, #4]                @ colour
    movs r3, #0
    str r3, [sp, #8]                @ anchor 0
    mov r3, r2
    ldrh r2, [r0, #2]
    adr.w r0, mp_data
    ldr r0, [r0, #D_FB]
    ldr r12, =FILL
    blx r12
    add sp, #16
    pop {r4, pc}

.thumb_func
mp_fmt:                             @ r0 a level 0..MAXV, r1 a buffer -> its text there: "Off", "-60dB" .. "0dB" .. "+12dB" (as the stock 0.0dB:
    cbnz r0, 1f                     @ with a space, -60 dB in hx28_light is wider than a column)
    movs r2, #'O'
    strb r2, [r1], #1
    movs r2, #'f'
    strb r2, [r1], #1
    strb r2, [r1], #1
    b 5f
1:  subs r0, #STEP_0DB
    beq 3f
    mov.w r2, #'+'
    cmp r0, #0
    bgt 2f
    mov.w r2, #'-'
    rsb r0, r0, #0
2:  strb r2, [r1], #1
3:  cmp r0, #10
    blo 4f
    movs r3, #10
    udiv r2, r0, r3
    mls r0, r2, r3, r0
    adds r2, #'0'
    strb r2, [r1], #1
4:  adds r0, #'0'
    strb r0, [r1], #1
    movs r2, #'d'
    strb r2, [r1], #1
    movs r2, #'B'
    strb r2, [r1], #1
5:  movs r2, #0
    strb r2, [r1]
    bx lr

HXTRA_SETTING_GET
HXTRA_SETTING_SET

.ltorg
.p2align 2
mp_data:
    .space 20
mp_screen:                          @ the whole screen, black: y 0
    .hword 0, 0, 320, 240
    .word 0
mp_level:
    .ascii "Level "
mp_side_r:
    .asciz "R"
mp_side_l:
    .asciz "L"
.p2align 2
mp_tgeo:
    MP_TGEO
mp_rgeo:
    MP_RGEO
mp_ids:
    MP_IDS
mp_titles:
    MP_TITLES
mp_pairs:
    MP_PAIRS
mp_labels:
    MP_LABELS
mp_defs:
    MP_DEFS
mp_press:
    MP_PRESS
.p2align 2
.if N_SRC != 4 || GEO * T_TITLE != 96 || GEO * T_LEVEL != 108 || GEO * R_BACK != 96
.error "mp_paint's adr offsets take N_SRC 4"
.endif
