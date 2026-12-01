@ poly_idle.s - Poly Idle (HX_POLY_IDLE): while every Poly-engine block in the preset is bypassed, the DSP holds the engine's
@ pitch analysis (src/sharc/io_mix.asm, ENTRY_9C4E). After each call of 0x28dfc0b4, which sets a node's bypass and sends it to the
@ DSP (a footswitch, a knob press, a snapshot, a preset's blocks as it loads), pi_after looks at the preset's blocks: with Global
@ Settings > Poly Idle > Bypassed Poly at Idle, a preset that has Poly-engine blocks and none of them on sends the flag, and
@ anything else (one on, the setting at Run, no such block) clears it. The flag goes to the DSP as an Output Mixer level code on
@ USB Input Trim, through usb_monitor.s's parameter context (um_ctx: nothing goes before path A's first send), from the same
@ task and under the same locks as the stock bypass send it follows. A first version sent it from the LED task's 1 ms tick, 200 ms
@ after the bypass; the unit stopped answering USB right after (docs/research/sharc/ddr2-speed.md, round 7).
@ tools/features/poly_idle.py chains pi_after and writes poly.inc.
.syntax unified
.thumb
.include "hxtra.inc"
.include "poly.inc"                 @ POLY_COUNT, POLY_NAMES, UM_CTX, CODE_RUN, CODE_IDLE, PI_FORCE (1 in test images:
                                    @ Idle without the setting, which a test must not store on the unit)
.equ DSP_MODEL, 0x28449e78          @ the DSP model: block records of 0x54 bytes (m4/dsp-cost.md)
.equ PARAM_SEND, 0x28df35e9         @ (ctx, instance, handle, &{u8 type, u32 value}): an app parameter to the DSP
.equ FLOAT, 3

pi_after:                           @ after 0x28dfc0b4(nodes, handle, on): the flag to the DSP when it is not what went last
    push {r4, lr}
    adr.w r4, pi_data
    bl pi_want
    ldr r1, [r4, #8]
    cmp r0, r1
    it ne
    blne pi_put
    pop {r4, pc}

pi_put:                             @ r0 the flag, r4 pi_data: its code to the DSP, kept as sent once it went
    push {r5-r8, lr}
    sub sp, #12
    mov r8, r0
    ldr r3, =UM_CTX
    ldmia r3, {r5, r6, r7}
    cbz r5, pi_put_done             @ no path A send yet
    ldr r1, =CODE_RUN
    cmp r0, #0
    it ne
    ldrne r1, =CODE_IDLE
    str r1, [sp, #4]
    movs r1, #FLOAT
    strb r1, [sp]
    mov r0, r5
    mov r1, r6
    mov r2, r7
    mov r3, sp
    ldr r12, =PARAM_SEND
    blx r12
    cmp r0, #0
    blt pi_put_done
    str r8, [r4, #8]
pi_put_done:
    add sp, #12
    pop {r5-r8, pc}

pi_want:                            @ -> r0 1 when the setting is Idle and the preset has Poly-engine blocks, none of them on
    push {r4-r7, lr}
.if !PI_FORCE
    movw r0, #SETTING_POLY_IDLE_BYPASSED
    movs r1, #SETTING_POLY_IDLE_BYPASSED_MAX
    movs r2, #SETTING_POLY_IDLE_BYPASSED_DEFAULT
    bl hxtra_setting_get
    cbz r0, pi_want_done
.endif
    ldr r4, =DSP_MODEL
    ldr r4, [r4]
    movs r0, #0
    cbz r4, pi_want_done
    movs r5, #0                     @ the block record
    movs r6, #0                     @ Poly-engine blocks found, all bypassed so far
pi_block:
    movs r2, #0x54
    mla r0, r5, r2, r4
    ldr r0, [r0, #0x14]             @ the block's handle among the preset's nodes
    cmp r0, #0x4b
    bhi pi_next
    add.w r1, r4, #0x4400           @ the node table, as dsp_meter.s finds it
    ldr r1, [r1]
    cbz r1, pi_next
    add.w r1, r1, r0, lsl #2
    ldr r1, [r1, #0x24]
    cbz r1, pi_next
    ldrb r2, [r1, #5]
    cmp r2, #1
    bne pi_next                     @ kind 1: a block object
    ldr r2, [r1, #0x54]             @ its model's name, an Entry 3 string index
    adr.w r3, pi_names
    movs r7, #POLY_COUNT
pi_name:
    ldrh r0, [r3], #2
    cmp r0, r2
    beq pi_poly
    subs r7, #1
    bne pi_name
    b pi_next
pi_poly:
    ldr r2, [r1, #0x20]             @ bit 0 set: the block is on (0x28dfc244 reads it, 0x28dfc0b4 sets it with the DSP's bypass)
    lsls r2, r2, #31
    bmi pi_on
    adds r6, #1
pi_next:
    adds r5, #1
    cmp r5, #16
    bne pi_block
    movs r0, #0
    cmp r6, #0
    it ne
    movne r0, #1
pi_want_done:
    pop {r4-r7, pc}
pi_on:
    movs r0, #0
    pop {r4-r7, pc}

HXTRA_SETTING_GET

.ltorg
.balign 4
pi_data:                            @ 0, 4 unused (the LED tick's counters before), 8 the flag last sent
    .word 0, 0, 0
pi_names:                           @ the Poly-engine models' names, from poly.inc
    POLY_NAMES
.balign 4
