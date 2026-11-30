@ mixer_meter.s - the I/O mixer's meter strip (tools/features/mixer_meter.py): ten live meters across the top 30 rows of the
@ screen, over whatever view shows, while the on word (long_press's lp_meters, MM_TOGGLE) is 1.
@ Handlers on shared hooks:
@ - mm_frame, before the DSP stream's receive callback (r1 the frame): frame word 219 tagged 0x4D carries the DSP's block count,
@   words 220..229 the ten meters' peaks (floats, bit 31 a held clip), halfwords swapped (src/sharc/io_mix.asm X_METER). It keeps
@   them (with no new count for STALE frames, the meters read nothing and the line under the strip turns red), and while the
@   strip shows asks for a paint every 32 frames (about 30 a second), and once when it goes away.
@ - mm_restore, after the UI loop's lock before it paints a buffer (once the panel has left it: scan_wait): when the strip was
@   drawn into the last buffer shown, the buffer
@   about to be painted is that one's copy (the loop's GPDMA copies each shown buffer into the next), so the strip's rows go back
@   to what was under it (save), and the views paint over the stock pixels.
@ - mm_show, before the UI loop shows the buffer it painted (r0): keeps the strip's rows (save) and draws the strip over them:
@   at the top while the on word is 1, and at the bottom, in rows the page leaves black, while a drawn Mixer page shows
@   (mixer_page.s mp_showing, MM_SHOWING; 0 without it), on or not.
@ The framebuffer is column-major RGB565, pixel (x, y) at fb + 2 * (240 * x + y), y counting up from the bottom: the strip is
@ rows Y0..239 of each column (0..29 at the bottom), 60 bytes at fb + 480 * x + 2 * Y0.
@ A peak p in dB is 20 log10 p = 6.0206 log2 p; log2 p is near (bits(p) - bits(1.0)) / 2^23 (within 0.09, 0.5 dB), so the high
@ word of (bits - 0x3F800000) * 3083 is floor(dB), integer maths only (the threads' FPU context is not ours).
@ Position independent, assembled by tools/m4asm.py at build time.
.syntax unified
.thumb
.include "mixer_meter.inc"

.equ N_MTR, 10
.equ STRIP_H, 30
.equ Y0, 240 - STRIP_H
.equ COL, 480                       @ bytes a column
.equ FB0, 0x28d1ce98                @ the three framebuffers, 0x25800 bytes each
.equ FB_SIZE, 0x25800
.equ FB_INDEX, 0x281f322c           @ the one the UI loop paints next
.equ LCD_UPBASE, 0x40008010         @ the buffer the LCD controller takes at its next frame
.equ LCD_UPCURR, 0x4000802c         @ the address it reads now: a buffer shown last stays on the panel until the next frame
.equ SLEEP, 0x28e24c59              @ (µs): the task sleeps, so others run
.equ SCAN_WAIT, 50                  @ ms at most to wait for the panel to leave a buffer: more than two frames
.equ REDRAW, 0x28db8509             @ (list B, list A): ask the UI loop for a paint
.equ TAG, 0x4d
.equ STALE, 512                     @ frames with no new count from the DSP: the meters read nothing
.equ DB_K, 3083                     @ 6.0206 * 2^9
.equ ONE, 0x3f800000

@ data
.equ D_CNT, 0                       @ the DSP's last tag word
.equ D_SAME, 4                      @ frames since it changed (stops at STALE)
.equ D_FRAMES, 8                    @ frames
.equ D_DRAWN, 12                    @ 1 when the strip is in the buffer last shown, and save holds what is under it
.equ D_WAS, 16                      @ the on word as the frame handler last saw it
.equ D_OWN, 20                      @ the on word with no long_press
.equ D_PEAK, 24                     @ the ten peaks as the DSP sent them
.equ D_N, 64                        @ each meter's lit px (bytes), as this paint draws them
.equ D_CLIP, 74                     @ each meter's clip (bytes)
.equ D_Y, 84                        @ where the strip was drawn: 2 * its lowest row, in a column
.equ D_BENCH, 88                    @ MM_BENCH (a test image): frame words 230..239, five tests' least and most cycles
.equ D_TXT, 128                     @ MM_BENCH: each test's least then most as glyph columns, 60 bytes each (600)
.equ D_SAVE, 88 + MM_BENCH * 640    @ the strip's rows under it: 320 columns of 60 bytes

.thumb_func
on_word:                            @ -> r0 the on word's address
.if MM_TOGGLE
    ldr r0, =MM_TOGGLE
.else
    adr.w r0, data
    adds r0, #D_OWN
.endif
    bx lr

.thumb_func
where:                              @ -> r0 2 * the strip's lowest row this paint (the bottom on a drawn Mixer page, whatever the
    push {r4, lr}                   @ on word says; else the top while it is on), or -1: none
.if MM_SHOWING
    ldr r3, =MM_SHOWING | 1
    blx r3
    cmp r0, #0
    itt ge
    movge r0, #0
    popge {r4, pc}
.endif
    bl on_word
    ldr r0, [r0]
    cmp r0, #0
    ite ne
    movne r0, #2 * Y0
    moveq.w r0, #-1
    pop {r4, pc}

.thumb_func
mm_frame:                           @ r1 the frame
    push {r4-r7, lr}
    adr.w r4, data
    ldr r0, [r4, #D_FRAMES]
    adds r0, #1
    str r0, [r4, #D_FRAMES]
    ldr.w r0, [r1, #876]            @ word 219
    ror.w r0, r0, #16
    lsrs r2, r0, #24
    cmp r2, #TAG
    bne mf_same
    ldr r2, [r4, #D_CNT]
    cmp r0, r2
    beq mf_same
    str r0, [r4, #D_CNT]
    movs r0, #0
    str r0, [r4, #D_SAME]
    add.w r5, r1, #880              @ words 220..229
    add.w r6, r4, #D_PEAK
    movs r7, #N_MTR
1:  ldr r2, [r5], #4
    ror.w r2, r2, #16
    str r2, [r6], #4
    subs r7, #1
    bne 1b
.if MM_BENCH
    add.w r5, r1, #920              @ words 230..239
    add.w r6, r4, #D_BENCH
    movs r7, #10
2:  ldr r2, [r5], #4
    ror.w r2, r2, #16
    str r2, [r6], #4
    subs r7, #1
    bne 2b
.endif
    b mf_paint
mf_same:
    ldr r0, [r4, #D_SAME]
    cmp.w r0, #STALE
    itt lo
    addlo r0, #1
    strlo r0, [r4, #D_SAME]
mf_paint:                           @ a paint every 32 frames while the strip shows, and one when the on word changes
    bl on_word
    ldr r0, [r0]
    ldr r1, [r4, #D_WAS]
    str r0, [r4, #D_WAS]
    cmp r0, r1
    bne mf_req
    ldr r1, [r4, #D_DRAWN]
    orrs r0, r1
    beq mf_out
    ldr r1, [r4, #D_FRAMES]
    lsls r1, r1, #27
    bne mf_out
mf_req:
    movs r0, #0
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
mf_out:
    pop {r4-r7, pc}

.thumb_func
mm_restore:                         @ the strip's rows of the buffer about to be painted back to what was under it
    push {r4, lr}
    adr.w r4, data
    ldr r0, [r4, #D_DRAWN]
    cbz r0, 1f
    ldr r0, =FB_INDEX
    ldr r0, [r0]
    ldr r1, =FB_SIZE
    ldr r2, =FB0
    mla r0, r0, r1, r2
    bl scan_wait
    ldr r1, [r4, #D_Y]
    add r0, r1                      @ its strip, where it was drawn
    add.w r1, r4, #D_SAVE
    bl copy_in
1:  pop {r4, pc}

.thumb_func
scan_wait:                          @ r0 a buffer (kept): returns once the panel neither reads it nor takes it next, sleeping 1 ms
    push {r4-r6, lr}                @ at a time, or after SCAN_WAIT sleeps. On the unit a third of the restores found the
    mov r4, r0                      @ buffer still on the panel, and with fast paints (a knob turned) the driver, which keeps
    movs r5, #SCAN_WAIT             @ only the newest buffer shown, left an older one as the next (UPBASE): either way the
    ldr r6, =SLEEP                  @ strip's rows went back to the views' while the panel showed them, a flicker
1:  ldr r2, =LCD_UPBASE
    ldr r2, [r2]
    cmp r2, r4
    beq 3f
    ldr r2, =LCD_UPCURR
    ldr r2, [r2]
    subs r2, r2, r4
    ldr r3, =FB_SIZE
    cmp r2, r3
    bhs 2f
3:  mov.w r0, #1000
    blx r6
    subs r5, #1
    bne 1b
2:  mov r0, r4
    pop {r4-r6, pc}

.thumb_func
copy_in:                            @ r1 save -> the strip at r0 (320 columns of 15 words)
    push {r4-r7, lr}
    movw r12, #320
1:  ldmia r1!, {r2-r7}
    stmia r0!, {r2-r7}
    ldmia r1!, {r2-r7}
    stmia r0!, {r2-r7}
    ldmia r1!, {r2-r4}
    stmia r0!, {r2-r4}
    add.w r0, r0, #COL - 60
    subs.w r12, r12, #1
    bne 1b
    pop {r4-r7, pc}

.thumb_func
copy_out:                           @ the strip at r0 -> save at r1
    push {r4-r7, lr}
    movw r12, #320
1:  ldmia r0!, {r2-r7}
    stmia r1!, {r2-r7}
    ldmia r0!, {r2-r7}
    stmia r1!, {r2-r7}
    ldmia r0!, {r2-r4}
    stmia r1!, {r2-r4}
    add.w r0, r0, #COL - 60
    subs.w r12, r12, #1
    bne 1b
    pop {r4-r7, pc}

.thumb_func
mm_show:                            @ r0 the buffer the UI loop painted, about to be shown
    push {r4-r11, lr}
    adr.w r4, data
    mov r5, r0
    bl where
    cmp r0, #0
    bge 1f
    movs r0, #0
    str r0, [r4, #D_DRAWN]
    b ms_out
1:  str r0, [r4, #D_Y]
    add r5, r0                      @ its strip
    mov r0, r5
    add.w r1, r4, #D_SAVE
    bl copy_out
    movs r0, #1
    str r0, [r4, #D_DRAWN]
    @ each meter's lit px and clip
    movs r6, #0
ms_meter:
    add.w r0, r4, #D_PEAK
    ldr.w r0, [r0, r6, lsl #2]
    lsrs r1, r0, #31                @ a held clip
    bic r0, r0, #0x80000000
    ldr r2, [r4, #D_SAME]
    cmp.w r2, #STALE
    itt hs
    movhs r0, #0
    movhs r1, #0
    cbz r0, ms_n
    sub.w r0, r0, #ONE
    movw r2, #DB_K
    smull r3, r0, r0, r2            @ r0 floor(dB)
    adds r0, #ZERO
    cmp r0, #0
    it lt
    movlt r0, #0
    cmp r0, #BAR_W
    it gt
    movgt r0, #BAR_W
ms_n:
    add.w r2, r4, #D_N
    strb r0, [r2, r6]
    add.w r2, r4, #D_CLIP
    strb r1, [r2, r6]
    adds r6, #1
    cmp r6, #N_MTR
    bne ms_meter
.if MM_BENCH
    movs r6, #0                     @ each test's numbers as glyph columns
mb_txt:
    add.w r0, r4, #D_BENCH
    ldr.w r0, [r0, r6, lsl #3]
    movs r1, #60
    add.w r2, r4, #D_TXT
    mla r1, r6, r1, r2
    bl num_text
    add.w r0, r4, #D_BENCH + 4
    ldr.w r0, [r0, r6, lsl #3]
    movs r1, #60
    add.w r2, r4, #D_TXT + 300
    mla r1, r6, r1, r2
    bl num_text
    adds r6, #1
    cmp r6, #N_GRP
    bne mb_txt
.endif
    @ the columns: r5 the strip of column x (r6), r7 x within its group, r8 the group
    movs r6, #0
    movs r7, #0
    movs r8, #0
ms_col:
    subs r0, r7, #2                 @ the bar's column, 0..BAR_W - 1 inside it
    cmp r0, #BAR_W
    bhs ms_blank                    @ (negative: unsigned high)
    mov r9, r0
    adr.w r1, order
    add.w r1, r1, r8, lsl #1
    ldrb r2, [r1]                   @ L's meter
    ldrb r3, [r1, #1]               @ R's
    add.w r1, r4, #D_CLIP
    ldrb r10, [r1, r2]
    ldrb r11, [r1, r3]
    add.w r1, r4, #D_N
    ldrb r2, [r1, r2]               @ L's lit px
    ldrb r3, [r1, r3]
    mov r0, r9
    mov r1, r2
    mov r2, r10
    bl bar_colour
    mov r12, r0                     @ L's colour
    mov r0, r9
    mov r1, r3
    mov r2, r11
    bl bar_colour
    mov r3, r0                      @ R's colour
    orr r10, r10, r11
    ldr r2, =C_WHITE
    cmp r10, #0
    it ne
    ldrne r2, =C_RED                @ the name: red while either side holds a clip
.if MM_BENCH
    add.w r1, r4, #D_TXT + 300
    movs r0, #BAR_W
    mla r1, r8, r0, r1
    ldrb r12, [r1, r9]              @ the most's column, in L's rows
    ldr r2, =C_WHITE
    add.w r1, r4, #D_TXT
.else
    adr.w r1, labels
.endif
    movs r0, #BAR_W
    mla r1, r8, r0, r1
    ldrb r1, [r1, r9]               @ the name's column: bit 0 the top row
    b ms_draw
ms_blank:
    movs r1, #0
    movs r2, #0
    movs r3, #0
    mov r12, #0
ms_draw:                            @ r1 the name's bits, r2 its colour, r12 L's, r3 R's: the column bottom (p[0]) to top
    mov r0, r5
    ldr r9, [r4, #D_SAME]
    cmp.w r9, #STALE
    ite lo
    ldrlo r9, =C_SEP
    ldrhs r9, =C_STALE
    strh r9, [r0], #2               @ p[0] the line under the strip: red while nothing comes from the DSP
    movs r9, #0
    strh r9, [r0], #2
    strh r9, [r0], #2
    movs r10, #7
2:  strh r3, [r0], #2               @ p[3..9] R
    subs r10, #1
    bne 2b
    strh r9, [r0], #2
    strh r9, [r0], #2
.if MM_BENCH
    movs r10, #6                    @ p[12..18] the most, bit 6 first
3:  lsr.w r11, r12, r10
    tst r11, #1
    ite ne
    strhne r2, [r0], #2
    strheq r9, [r0], #2
    subs r10, #1
    bpl 3b
.else
    movs r10, #7
3:  strh r12, [r0], #2              @ p[12..18] L
    subs r10, #1
    bne 3b
.endif
    strh r9, [r0], #2
    strh r9, [r0], #2
    movs r10, #6                    @ p[21..27] the name, bit 6 first
4:  lsr.w r11, r1, r10
    tst r11, #1
    ite ne
    strhne r2, [r0], #2
    strheq r9, [r0], #2
    subs r10, #1
    bpl 4b
    strh r9, [r0], #2
    strh r9, [r0], #2
    add.w r5, r5, #COL
    adds r6, #1
    adds r7, #1
    cmp r7, #64
    bne 5f
    movs r7, #0
    add.w r8, r8, #1
5:  cmp.w r6, #320
    bne ms_col
ms_out:
    pop {r4-r11, pc}

.if MM_BENCH
.thumb_func
num_text:                           @ r0 an unsigned number -> its digits' glyph columns at r1 (60 bytes), from the left
    push {r4-r7, lr}
    sub sp, #16
    mov r4, r1
    movs r2, #0
    movs r3, #60
1:  subs r3, #1
    strb r2, [r4, r3]
    bne 1b
    mov r5, sp
    movs r6, #0
    movs r7, #10
2:  udiv r2, r0, r7
    mls r3, r2, r7, r0
    strb r3, [r5, r6]
    adds r6, #1
    mov r0, r2
    cmp r0, #0
    bne 2b
    adr.w r2, digits
    movs r3, #0
3:  subs r6, #1
    ldrb r1, [r5, r6]
    add.w r1, r1, r1, lsl #2
    add r1, r2
    add.w r12, r4, r3
    ldrb r0, [r1]
    strb r0, [r12]
    ldrb r0, [r1, #1]
    strb r0, [r12, #1]
    ldrb r0, [r1, #2]
    strb r0, [r12, #2]
    ldrb r0, [r1, #3]
    strb r0, [r12, #3]
    ldrb r0, [r1, #4]
    strb r0, [r12, #4]
    adds r3, #6
    cmp r3, #54
    bhi 4f
    cmp r6, #0
    bne 3b
4:  add sp, #16
    pop {r4-r7, pc}
.endif

.thumb_func
bar_colour:                         @ r0 the bar's column, r1 the meter's lit px, r2 its clip -> r0 the column's colour
    cmp r2, #0
    beq 1f
    cmp r0, #ZERO
    blo 1f
    ldr r0, =C_RED                  @ a held clip lights 0..+6 dB red
    bx lr
1:  cmp r0, r1
    adr.w r1, lit
    it hs
    addhs r1, #2 * BAR_W            @ unlit
    ldrh.w r0, [r1, r0, lsl #1]
    bx lr

.ltorg
.balign 4
order:
    MM_ORDER
.balign 4
labels:
    MM_LABELS
.balign 4
lit:
    MM_LIT
    MM_UNLIT
.if MM_BENCH
.balign 4
digits:
    MM_DIGITS
.endif
.balign 4
data:
    .space D_SAVE + 320 * 60
