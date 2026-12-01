@ watchdog.s - HX_WATCHDOG (test images): the WWDT armed on the LED task's first tick and fed while the settings save job runs
@ (tools/features/watchdog.py)
.syntax unified
.thumb
.include "watchdog.inc"             @ WD_TEST: the save job hangs on its third run
.equ WWDT, 0x40080000               @ MOD, TC +4, FEED +8
.equ FIRST_LIMIT, 120000            @ ms without a save job before the first one
.equ LIMIT, 45000                   @ ms without a save job after it
.equ D_ON, 0
.equ D_AGE, 4                       @ ms since the last save job (or the first tick)
.equ D_LIMIT, 8
.equ D_TICKS, 12
.equ D_RUNS, 16                     @ save job runs (WD_TEST)

wd_tick:                            @ after the LED task's 1 ms sleep
    adr.w r3, wd_data
    ldr r0, [r3, #D_ON]
    cbnz r0, wd_on
    movs r0, #1                     @ the first tick: arm it
    str r0, [r3, #D_ON]
    movs r0, #0
    str r0, [r3, #D_AGE]
    ldr r0, =FIRST_LIMIT
    str r0, [r3, #D_LIMIT]
    ldr r1, =WWDT
    ldr r0, =0xffffff
    str r0, [r1, #4]                @ TC: the longest timeout
    movs r0, #3
    str r0, [r1, #0]                @ MOD: WDEN | WDRESET, started by the feed below
    b wd_feed
wd_on:
    ldr r0, [r3, #D_AGE]
    adds r0, #1
    str r0, [r3, #D_AGE]
    ldr r2, [r3, #D_LIMIT]
    cmp r0, r2
    bhs wd_done                     @ no save job for too long: stop feeding
    ldr r0, [r3, #D_TICKS]
    adds r0, #1
    str r0, [r3, #D_TICKS]
    tst r0, #0xff
    bne wd_done                     @ every 256 ms
wd_feed:
    ldr r1, =WWDT
    mrs r2, primask
    cpsid i                         @ 0xaa then 0x55 with no other WWDT access between
    movs r0, #0xaa
    str r0, [r1, #8]
    movs r0, #0x55
    str r0, [r1, #8]
    msr primask, r2
wd_done:
    bx lr

wd_beat:                            @ after each settings save job
    adr.w r3, wd_data
    movs r0, #0
    str r0, [r3, #D_AGE]
    ldr r0, =LIMIT
    str r0, [r3, #D_LIMIT]
.if WD_TEST
    ldr r0, [r3, #D_RUNS]
    adds r0, #1
    str r0, [r3, #D_RUNS]
    cmp r0, #3
    blo wd_beat_done
wd_hang:                            @ a hung work queue, on purpose
    b wd_hang
wd_beat_done:
.endif
    bx lr

.ltorg
.balign 4
wd_data:
    .word 0, 0, 0, 0, 0
