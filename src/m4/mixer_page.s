@ mixer_page.s - the Mixer section's drawn pages (tools/features/mixer_page.py): one output, or one side of the Input block, a page,
@ over the whole screen. Knobs 1..3 and the Lower Knob turn its four sources' levels, the Upper Knob its own level; a knob's press
@ sets its level's default, or at the default its press value (0 dB <-> Off). The section and its pages are the stock Global
@ Settings view's: PAGE< and PAGE> step them, VIEW leaves. A turn or press on a drawn page is taken from the stock handler (its
@ knob or key code is made one the handler ignores, and put back after it), the level stored as a slot's would be, and the view
@ told through 0x28dceb30 (view, ID), which src/m4/usb_monitor.s chains to send it to the DSP. Each paint of the top view and of
@ the bottom half ends with the page drawn straight into the framebuffer; leaving a drawn page clears the screen and marks the
@ top view's texts and icons to be drawn again, as coming back from Global EQ does.
.syntax unified
.thumb
.include "hxtra.inc"
.include "mixer_page.inc"           @ MP_CAT, MP_FIRST, MP_PAGES, N_COLS, ...; MP_IDS, MP_DEFS, MP_PRESS, MP_LABELS, MP_TITLES, MP_TGEO, MP_RGEO
.equ SECTION, 0xa                   @ the Global Settings view's current section (category)
.equ PAGE, 0xb                      @ and its page
.equ MODE, 0x44                     @ 0 while it shows the settings
.equ KNOB, 1                        @ in an event: the knob (turns) or the key code (keys)
.equ ARG, 4                         @ a turn's delta, a key's type (1 press, 2 release)
.equ IGNORED_KNOB, 9                @ a knob the turn handler ignores (it takes 0..3)
.equ IGNORED_KEY, 3                 @ a key code the key handler ignores on a press
.equ CHANGED, 0x28dceb31            @ (view, ID): the slot showing ID repainted; usb_monitor.s sends the level from here
.equ REDRAW, 0x28db8509             @ (full, partial)
.equ CLEAR, 0x28db8555              @ (): the framebuffer painted next, black
.equ IS_CURRENT, 0x28d96135         @ (view) -> 1 when it is the current view
.equ GLOBAL_VIEW, 3
.equ TEXT_INVAL, 0x28e24be1         @ (text widget): drawn again on the next paint, when visible
.equ IMAGE_INVAL, 0x28e24c81        @ (image widget): the same
.equ FILL, 0x100017e9               @ (fb, x, y, w, h, colour, anchor)
.equ TEXT, 0x28db7aa5               @ (fb, text, length, x, y, font, colour, anchor, mode): mode 1 the glyphs' pixels only
.equ GEO, 12                        @ a layout entry
@ mp_data
.equ D_PANEL, 0                     @ the Global Settings view, as its handlers last had it
.equ D_TOP, 4                       @ its top view, as its paint last had it
.equ D_EVENT, 8                     @ the event whose knob or key code was changed, or 0
.equ D_SAVED, 12                    @ that code
.equ D_SHOWN, 13                    @ the drawn page shown, plus 1; 0 none
.equ D_ACC, 16                      @ each column's encoder counts not yet a step (signed bytes)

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
    add.w r2, r6, #D_ACC
    ldrsb r3, [r2, r1]
    ldr r0, [r4, #ARG]
    add r3, r0
    movs r0, #COUNTS
    sdiv r4, r3, r0                 @ whole steps, towards 0
    mls r3, r4, r0, r3
    strb r3, [r2, r1]
    cbz r4, mp_turned
    add.w r0, r7, r7, lsl #2
    add r0, r1
    bl mp_get
    cbz r1, mp_turned
    adds r2, r0, r4
    it lt
    movlt r2, #0
    cmp r2, #MAXV
    it gt
    movgt r2, #MAXV
    cmp r2, r0
    beq mp_turned
    mov r0, r1
    mov r1, r2
    mov r2, r5
    bl mp_store
mp_turned:
    pop {r3-r7, pc}

.thumb_func
mp_key:                             @ before the Global Settings key handler (event, view): a knob's press
    push {r3-r7, lr}
    mov r4, r0
    mov r5, r1
    adr.w r6, mp_data
    str r5, [r6, #D_PANEL]
    ldr r0, [r4, #ARG]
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

.thumb_func
mp_done:                            @ after either handler (event, view): the event's code back as it came
    adr.w r2, mp_data
    ldr r1, [r2, #D_EVENT]
    cmp r1, r0
    bne 1f
    ldrb r3, [r2, #D_SAVED]
    strb r3, [r0, #KNOB]
    movs r3, #0
    str r3, [r2, #D_EVENT]
1:  bx lr

.thumb_func
mp_section:                         @ after the section's page paint (view): a drawn page repainted, or the stock screen back
    push {r4, r5, r6, lr}
    mov r4, r0
    adr.w r5, mp_data
    str r4, [r5, #D_PANEL]
    bl mp_page
    ldrb r6, [r5, #D_SHOWN]
    adds r1, r0, #1
    strb r1, [r5, #D_SHOWN]
    beq 2f
    cmp r1, r6
    beq 1f
    movs r2, #0                     @ a new page: no counts left over
    str r2, [r5, #D_ACC]
    strb r2, [r5, #D_ACC + 4]
1:  movs r0, #0
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
    pop {r4, r5, r6, pc}
2:  cbz r6, 3f
    bl mp_restore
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
    sub sp, #24                     @ a value's text at sp
    mov r4, r0
    mov r5, r1
    adr.w r1, mp_screen
    movw r2, #320
    bl mp_fill
    adr.w r1, mp_titles
    movs r0, #TITLE_LEN
    mla r1, r5, r0, r1
    adr.w r2, mp_tgeo + 120         @ the title's: after the labels' and the values'
    mov r0, r4
    bl mp_text
    movs r6, #0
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
    mla r1, r0, r1, r2
    adr.w r2, mp_tgeo
    movs r3, #GEO
    mla r2, r6, r3, r2
    mov r0, r4
    bl mp_text
    mov r0, r8
    mov r1, sp
    bl mp_fmt
    adr.w r2, mp_tgeo + 60          @ the values'
    movs r3, #GEO
    mla r2, r6, r3, r2
    mov r0, r4
    mov r1, sp
    bl mp_text
    adr.w r9, mp_rgeo
    movs r3, #GEO
    mla r9, r6, r3, r9
    mov r0, r4
    mov r1, r9
    ldrh r2, [r9, #4]
    bl mp_fill
    ldrh r2, [r9, #4]               @ the lit part: as wide as the level is high
    mul r2, r2, r8
    movs r3, #MAXV
    udiv r2, r2, r3
    cbz r2, mp_next
    mov r0, r4
    add.w r1, r9, #GEO * N_COLS
    bl mp_fill
mp_next:
    adds r6, #1
    cmp r6, #N_COLS
    blo mp_column
    add sp, #24
    pop {r4-r10, pc}

.thumb_func
mp_text:                            @ r0 fb, r1 the NUL-ended text, r2 its layout entry
    push {r4, lr}
    sub sp, #24
    ldrh r3, [r2, #2]
    str r3, [sp]                    @ y
    ldrb r3, [r2, #4]
    str r3, [sp, #4]                @ font
    ldr r3, [r2, #8]
    str r3, [sp, #8]                @ colour
    ldrb r3, [r2, #5]
    str r3, [sp, #12]               @ anchor
    movs r3, #1
    str r3, [sp, #16]               @ mode 1
    ldrh r3, [r2]                   @ x
    movs r2, #16                    @ the renderer draws to the NUL; the length only tells it from 0 and 1
    ldr r12, =TEXT
    blx r12
    add sp, #24
    pop {r4, pc}

.thumb_func
mp_fill:                            @ r0 fb, r1 a bar's layout entry, r2 the width: from its bottom left corner
    push {r4, lr}
    sub sp, #16
    ldrh r3, [r1, #6]
    str r3, [sp]                    @ h
    ldr r3, [r1, #8]
    str r3, [sp, #4]                @ colour
    movs r3, #0
    str r3, [sp, #8]                @ anchor 0
    mov r3, r2
    ldrh r2, [r1, #2]
    ldrh r1, [r1]
    ldr r12, =FILL
    blx r12
    add sp, #16
    pop {r4, pc}

.thumb_func
mp_fmt:                             @ r0 a level 0..MAXV, r1 a buffer -> its text there: "Off", "-60dB" .. "0dB" .. "+12dB" (as the stock 0.0dB:
                                    @ with a space, -60 dB in hx28_light is wider than a column)
    cbnz r0, 1f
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
    .space 24
mp_screen:                          @ the whole screen, black
    .hword 0, 0, 320, 240
    .word 0
mp_tgeo:
    MP_TGEO
.if GEO * N_COLS != 60
.error "mp_paint's adr offsets take N_COLS 5"
.endif
mp_rgeo:
    MP_RGEO
mp_ids:
    MP_IDS
mp_titles:
    MP_TITLES
mp_labels:
    MP_LABELS
mp_defs:
    MP_DEFS
mp_press:
    MP_PRESS
.p2align 2
