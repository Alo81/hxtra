@ poly_idle.s - Poly Idle (HX_POLY_IDLE): while every Poly-engine block in the preset is bypassed, the DSP holds the engine's
@ pitch analysis (src/sharc/io_mix.asm, ENTRY_9C4E). The LED task's 1 ms tick looks at the preset's blocks every POLL_MS; with
@ Global Settings > Poly Idle > Bypassed Poly at Idle, a preset that has Poly-engine blocks and none of them on for IDLE_POLLS looks
@ in a row sends the flag, and a look that finds one on (or the setting at Run, or no such block) clears it at once. The flag goes
@ to the DSP as an Output Mixer level code on USB Input Trim, through usb_monitor.s's parameter context (um_ctx: nothing goes
@ before path A's first send). tools/features/poly_idle.py chains pi_tick and writes poly.inc.
@ The blocks are read without the DSP model's lock, which the UI holds through a preset load and the LED task must not wait for:
@ a look during a load may see a half-built preset, and IDLE_POLLS looks in a row keep that from setting the flag.
.syntax unified
.thumb
.include "hxtra.inc"
.include "poly.inc"                 @ POLY_COUNT, POLY_NAMES, UM_CTX, CODE_RUN, CODE_IDLE, PI_FORCE (1 in test images:
                                    @ Idle without the setting, which a test must not store on the unit)
.equ POLL_MS, 50
.equ IDLE_POLLS, 4                  @ 200 ms bypassed before the analysis stops: the block's own fade has ended
.equ DSP_MODEL, 0x28449e78          @ the DSP model: block records of 0x54 bytes (m4/dsp-cost.md)
.equ PARAM_SEND, 0x28df35e9         @ (ctx, instance, handle, &{u8 type, u32 value}): an app parameter to the DSP
.equ FLOAT, 3

pi_tick:                            @ after the LED task's 1 ms sleep
    adr.w r0, pi_data
    ldr r1, [r0]
    adds r1, #1
    cmp r1, #POLL_MS
    bhs pi_look
    str r1, [r0]
    bx lr
pi_look:
    movs r1, #0
    str r1, [r0]
    push {r4, lr}
    mov r4, r0
    bl pi_want
    cbz r0, pi_run
    ldr r1, [r4, #4]                @ looks in a row that wanted it
    cmp r1, #IDLE_POLLS
    bhs pi_send
    adds r1, #1
    str r1, [r4, #4]
    cmp r1, #IDLE_POLLS
    blo pi_done
    b pi_send
pi_run:
    str r0, [r4, #4]
pi_send:                            @ r0 the flag: to the DSP when it is not what went last
    ldr r1, [r4, #8]
    cmp r0, r1
    beq pi_done
    bl pi_put
pi_done:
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
pi_data:                            @ 0 ms since the last look, 4 looks in a row that wanted the flag, 8 the flag last sent
    .word 0, 0, 0
pi_names:                           @ the Poly-engine models' names, from poly.inc
    POLY_NAMES
.balign 4
