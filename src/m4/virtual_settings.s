@ virtual_settings.s - the Global Settings IDs HXtra serves itself (tools/setting_ids.py VIRTUAL, 0xcc..0x17d): each value is a bit
@ field of the main-store record of a dead float ID 105..116 or a guarded retired int ID (setting_ids.GUARDED), which the stock
@ Globals file saves with the other 136 records.
@ tools/patch_menu.py owns GET_VALUE, the limits getter, the class function and the long-label function for virt_get, virt_limits,
@ virt_class and virt_label, and its HXtra turn and click caves enter virt_turn and virt_click. Features store through virt_set
@ (hxtra.inc's hxtra_setting_set), as the stock setter refuses these IDs.
@ A field of container STORE_CID (setting_ids.STORE) is a byte of HXtra's own store (src/m4/hxtra_store.s), tag VIRT_TAG's record,
@ instead: a byte the record lacks or holds as 0xff reads the field's old place (VIRT_MOVED) or its default, and a store writes
@ every STORE field's value into the record, so the first one after a move copies the old places.
@ MIDI Learn (src/m4/usb_monitor.s ml_cc), built with VIRT_LEARN, once tools/features/usb_monitor.py fills virt_forget: a knob held down on an HXtra
@ setting puts its ID in virt_held until a release (src/m4/mixer_page.s clears it), and the next controller binds to it; ACTION held
@ and the knob pressed lets the setting's controllers go instead. virt_pos sets a setting from a controller's position.
.syntax unified
.thumb
.include "virtual.inc"
.equ RECORDS, 0x2845ee9c            @ main-store records of 40 bytes: type +8, value +0xc
.equ RECORD, 40
.equ STORE_LOCK, 0x2845ee88         @ the settings store's mutex
.equ DIRTY, 0x2845ee95              @ the main store's unsaved flag (0x2845ee90 + 5): the save worker 0x28e1ee68 writes Globals file 1
.equ MUTEX_LOCK, 0x28e24c01
.equ MUTEX_UNLOCK, 0x28e24bb1
.equ MEMCPY, 0x28e24c79             @ (dst, src, n)
.equ SETTINGS_CTX, 0x28e007ed       @ () -> what the stock step takes first
.equ STEP_MATH, 0x28dfe6a9          @ (ctx, limits, cur, delta, out, class, how): 4 encoder counts a step, as every stock knob
.equ CHANGED, 0x28dceb31            @ (view, ID): the Global Settings view repaints the slot showing that ID, as on a stock change
.equ CLASS_ABOVE, 0x28e20255        @ the class function past its `cmp r0,#0xcb; bls`, for IDs above 0xcb
.equ CLASS_BELOW, 0x28e20261        @ its bls target
.equ TURN_STUB, 0x28dcef97          @ the stock turn's generic case: r0 view, r1 slot, r2 table, r3 page; r5 the delta
.equ TURN_EXIT, 0x28dcef8f
.equ CLICK_STUB, 0x28dcee7b         @ the stock click's generic case: the same registers, r4 the view
.equ CLICK_DONE, 0x28dceeab         @ after its reset to default: repaints the page
.equ INT, 2
.equ ACTION_HELD, 0x45              @ the Global Settings view's ACTION pressed (its release opens the action panel)
.equ ENTRY, 8                       @ a table entry: ID (2 bytes), container, first bit, bits, max, default, label index

.thumb_func
virt_get:                           @ GET_VALUE(r0 ID, r1 out): {type, value} at out
    cmp r0, #VIRT_FIRST
    blo 1f
    cmp r0, #VIRT_END
    blo 2f
1:  ldr r12, =GET_STOCK
    bx r12
2:  push {r4, lr}
    mov r4, r1
    bl find
    cbz r0, none
    bl value
    movs r1, #INT
    strb r1, [r4]
    str r0, [r4, #4]
    movs r0, #0
    pop {r4, pc}

.thumb_func
virt_limits:                        @ (r0 ID, r1 a 40-byte record): its value, limits and default, as a main-store record
    cmp r0, #VIRT_FIRST
    blo 1f
    cmp r0, #VIRT_END
    blo 2f
1:  ldr r12, =LIMITS_STOCK
    bx r12
2:  push {r4, lr}
    mov r4, r1
    bl find
    cbz r0, none
    mov r1, r4
    bl fill
    movs r0, #0
    pop {r4, pc}

none:                               @ an unused virtual ID: what the stock gives every ID it does not know
    mvn r0, #2
    pop {r4, pc}

.thumb_func
virt_class:                         @ (r0 ID, r1 out byte): 0, the main store's class, so the slider reads min and max as fill puts them
    cmp r0, #VIRT_FIRST
    blo 1f
    cmp r0, #VIRT_END
    blo 2f
1:  cmp r0, #0xcb
    ite ls
    ldrls r12, =CLASS_BELOW
    ldrhi r12, =CLASS_ABOVE
    bx r12
2:  push {r4, lr}
    mov r4, r1
    bl find
    cmp r0, #0
    beq none
    movs r0, #0
    strb r0, [r4]
    pop {r4, pc}

.thumb_func
virt_label:                         @ (r0 ID, r1 dst, r2 length): the long label
    cmp r0, #VIRT_FIRST
    blo 1f
    cmp r0, #VIRT_END
    blo 2f
1:  ldr r12, =LABEL_STOCK
    bx r12
2:  push {r4, r5, r6, lr}
    mov r5, r1
    mov r6, r2
    bl find
    cbz r0, 3f
    ldrb r1, [r0, #7]
    movs r2, #LABEL_LEN
    adr.w r3, labels
    mla r1, r1, r2, r3
    cmp r6, #LABEL_LEN
    it hi
    movhi r6, #LABEL_LEN
    mov r0, r5
    mov r2, r6
    ldr r3, =MEMCPY
    blx r3
    movs r0, #0
    pop {r4, r5, r6, pc}
3:  mvn r0, #2
    pop {r4, r5, r6, pc}

.thumb_func
virt_turn:                          @ the HXtra turn, from its cave: r0 view, r1 slot, r2 table, r3 page; r5 the delta
    push {r0-r3}
    push {r4, r6, r7, lr}
    sub sp, #64                     @ limits record at sp, current value at sp+40, stepped value at sp+48
    add.w r4, r3, r3, lsl #1
    add r4, r1
    ldrh.w r4, [r2, r4, lsl #1]
    mov r0, r4
    bl find
    movs r6, r0
    beq turn_stock
    mov r1, sp
    bl fill
    movs r0, #INT
    strb r0, [sp, #40]
    ldr r7, [sp, #12]               @ fill's value
    str r7, [sp, #44]
    ldr r3, =SETTINGS_CTX
    blx r3
    sub sp, #16                     @ the step's stack arguments; the buffers above move up by 16
    add r1, sp, #64
    str r1, [sp]                    @ out
    movs r1, #0
    str r1, [sp, #4]                @ class
    movs r1, #1
    str r1, [sp, #8]                @ how: the knob's, with the shared count of encoder steps
    add r1, sp, #16
    add r2, sp, #56
    mov r3, r5
    ldr r12, =STEP_MATH
    blx r12
    add sp, #16
    cmp r0, #0
    blt turn_done
    ldrb r0, [sp, #48]
    cmp r0, #INT
    bne turn_done
    ldr r1, [sp, #52]
    ldrb r0, [r6, #5]
    cmp r1, r0
    it hi
    movhi r1, r0
    cmp r1, r7
    beq turn_done
    mov r0, r6
    bl store
    ldr r0, [sp, #80]               @ the view
    mov r1, r4
    ldr r3, =CHANGED
    blx r3
turn_done:
    add sp, #64
    pop {r4, r6, r7, lr}
    add sp, #16
    ldr r12, =TURN_EXIT
    bx r12
turn_stock:
    add sp, #64
    pop {r4, r6, r7, lr}
    pop {r0-r3}
    ldr r12, =TURN_STUB
    bx r12

.thumb_func
virt_click:                         @ the HXtra click, from its cave: r0 view, r1 slot, r2 table, r3 page; r4 the view
    push {r0-r3}
    push {r5, r6, r7, lr}
    add.w r5, r3, r3, lsl #1
    add r5, r1
    ldrh.w r0, [r2, r5, lsl #1]
    bl find
    cbz r0, 1f
    mov r6, r0
.if VIRT_LEARN
    adr.w r3, virt_forget           @ MIDI Learn: the press arms it, or with ACTION held lets the setting's controllers go
    ldr r3, [r3]
    cbz r3, 3f
    ldr r2, [sp, #16]               @ the view
    ldrb r1, [r2, #ACTION_HELD]
    cbz r1, 4f
    movs r1, #0                     @ and nothing else: no reset, and ACTION's release opens no action panel
    strb r1, [r2, #ACTION_HELD]
    ldrh r0, [r6]
    blx r3
    b 5f
4:  ldrh r0, [r6]
    adr.w r1, virt_held
    strh r0, [r1]
    mov r0, r6
3:
.endif
    bl value
    ldrb r1, [r6, #6]               @ back to the default; or, already there, where a press goes (VIRT_PRESS), when it has one
    cmp r0, r1
    bne 2f
    ldrh r0, [r6]
    bl press_to
2:  mov r0, r6
    bl store
    ldr r0, [sp, #16]               @ the view: CHANGED(view, ID) as a turn calls it, so what hooks a change (usb_monitor.s
    ldrh r1, [r6]                   @ um_changed) hears a reset too; the page repaint after CLICK_DONE follows
    ldr r3, =CHANGED
    blx r3
5:  pop {r5, r6, r7, lr}
    add sp, #16
    ldr r12, =CLICK_DONE
    bx r12
1:  pop {r5, r6, r7, lr}
    pop {r0-r3}
    ldr r12, =CLICK_STUB
    bx r12

.thumb_func
virt_set:                           @ (r0 ID, r1 value) -> r0 0, or -3 for an ID that is not a virtual setting: hxtra_setting_set's store
    push {r4, lr}
    mov r4, r1
    bl find
    cbz r0, 1f
    ldrb r1, [r0, #5]
    cmp r4, r1
    it ls
    movls r1, r4                    @ above max: max, where a knob would stop
    bl store
    movs r0, #0
    pop {r4, pc}
1:  mvn r0, #2
    pop {r4, pc}

.if VIRT_LEARN
.thumb_func
virt_pos:                           @ (r0 ID, r1 a controller's position 0..1, a float's bits) -> r0 1 when the setting changed to
    push {r4, r5, r6, lr}           @ round(position * its max), 0 when it held that already, -1 for an ID that is not a virtual setting
    mov r5, r1
    bl find
    cbz r0, 2f
    mov r6, r0
    ldrb r1, [r6, #5]
    vmov s0, r5
    vmov s1, r1
    vcvt.f32.u32 s1, s1
    vmul.f32 s0, s0, s1
    vmov.f32 s1, #0.5
    vadd.f32 s0, s0, s1
    vcvt.u32.f32 s0, s0             @ below 0: 0
    vmov r4, s0
    cmp r4, r1
    it hi
    movhi r4, r1
    mov r0, r6
    bl value
    cmp r0, r4
    beq 1f
    mov r0, r6
    mov r1, r4
    bl store
    movs r0, #1
    pop {r4, r5, r6, pc}
1:  movs r0, #0
    pop {r4, r5, r6, pc}
2:  mov.w r0, #-1
    pop {r4, r5, r6, pc}
.endif

press_to:                           @ r0 ID, r1 its default -> r1 where a press at the default goes: its VIRT_PRESS value, or r1
.if PRESS_COUNT
    adr.w r2, presses
    movs r3, #PRESS_COUNT
1:  ldrh.w r12, [r2]
    cmp r12, r0
    beq 2f
    adds r2, #4
    subs r3, #1
    bne 1b
    bx lr
2:  ldrb r1, [r2, #2]
.endif
    bx lr

find:                               @ r0 ID -> r0 its table entry, or 0
    adr.w r1, table
    movs r2, #VIRT_COUNT
1:  ldrh r3, [r1]
    cmp r3, r0
    beq 2f
    adds r1, #ENTRY
    subs r2, #1
    bne 1b
    movs r0, #0
    bx lr
2:  mov r0, r1
    bx lr

record:                             @ r0 entry -> r0 its container's record
    ldrb r0, [r0, #2]
    movs r1, #RECORD
    ldr r2, =RECORDS
    mla r0, r0, r1, r2
    bx lr

mask:                               @ r0 entry -> r0 its field's mask, in place
    ldrb r1, [r0, #4]
    ldrb r2, [r0, #3]
    movs r0, #1
    lsls r0, r1                     @ a shift by 32 gives 0, so a 32-bit field's mask is all ones
    subs r0, #1
    lsls r0, r2
    bx lr

value:                              @ r0 entry -> r0 its value: the default while the container is unset (no int, or a guard broken)
.if STORE_COUNT                     @ or the field is above max
    ldrb r1, [r0, #2]
    cmp r1, #STORE_CID
    beq.w svalue
.endif
    push {r4, r5, r6, lr}
    mov r4, r0
    bl record
    mov r5, r0
    ldrb r1, [r5, #8]
    cmp r1, #INT
    bne 1f
    ldrb r0, [r4, #2]
    ldr r1, [r5, #12]
    bl intact
    cbz r0, 1f
    mov r0, r4
    bl mask
    ldr r1, [r5, #12]
    ands r0, r1
    ldrb r1, [r4, #3]
    lsrs r0, r1
    ldrb r1, [r4, #5]
    cmp r0, r1
    bls 2f
1:  ldrb r0, [r4, #6]
2:  pop {r4, r5, r6, pc}

fill:                               @ r0 entry, r1 a 40-byte record: {0, ID, {int, value}, {int, 0}, {int, max}, {int, default}}
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r1
    bl value
    movs r1, #0
    movs r2, #INT
    str r1, [r5]
    ldrh r3, [r4]
    str r3, [r5, #4]
    strb r2, [r5, #8]
    str r0, [r5, #12]
    strb r2, [r5, #16]
    str r1, [r5, #20]
    strb r2, [r5, #24]
    ldrb r3, [r4, #5]
    str r3, [r5, #28]
    strb r2, [r5, #32]
    ldrb r3, [r4, #6]
    str r3, [r5, #36]
    pop {r4, r5, r6, pc}

store:                              @ r0 entry, r1 value: its field set in the container, an int from then on, and the store unsaved
.if STORE_COUNT
    ldrb r2, [r0, #2]
    cmp r2, #STORE_CID
    beq.w sstore
.endif
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r1
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_LOCK
    blx r3
    mov r0, r4
    bl record
    mov r6, r0
    ldrb r1, [r6, #8]
    cmp r1, #INT
    bne 1f
    ldrb r0, [r4, #2]
    ldr r1, [r6, #12]
    bl intact
    cbz r0, 1f
    ldr r0, [r6, #12]
    b 2f
1:  ldrb r0, [r4, #2]               @ unset: every field's default, and the guards'
    bl defaults
2:  push {r0}
    mov r0, r4
    bl mask
    pop {r1}
    bic.w r1, r1, r0
    ldrb r2, [r4, #3]
    lsl.w r3, r5, r2
    ands r3, r0
    orrs r1, r3
    str r1, [r6, #12]
    movs r1, #INT
    strb r1, [r6, #8]
    ldr r0, =DIRTY
    movs r1, #1
    strb r1, [r0]
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_UNLOCK
    blx r3
    pop {r4, r5, r6, pc}

intact:                             @ r0 container, r1 its int value -> r0 1 when each of its guards holds its value, else 0
    push {r4, r5, r6, lr}
    adr.w r2, table
    movs r3, #VIRT_COUNT
1:  ldrh r4, [r2]
    movw r5, #GUARD_ID
    cmp r4, r5
    bne 2f
    ldrb r4, [r2, #2]
    cmp r4, r0
    bne 2f
    ldrb r4, [r2, #3]
    lsr.w r5, r1, r4
    ldrb r4, [r2, #4]
    movs r6, #1
    lsls r6, r4
    subs r6, #1
    ands r5, r6
    ldrb r4, [r2, #6]
    cmp r5, r4
    bne 3f
2:  adds r2, #ENTRY
    subs r3, #1
    bne 1b
    movs r0, #1
    pop {r4, r5, r6, pc}
3:  movs r0, #0
    pop {r4, r5, r6, pc}

defaults:                           @ r0 container -> r0 every field's default in place: an unset container's starting value
    push {r4, r5}
    adr.w r1, table
    movs r2, #VIRT_COUNT
    movs r3, #0
1:  ldrb r4, [r1, #2]
    cmp r4, r0
    bne 2f
    ldrb r4, [r1, #6]
    ldrb r5, [r1, #3]
    lsls r4, r5
    orrs r3, r4
2:  adds r1, #ENTRY
    subs r2, #1
    bne 1b
    mov r0, r3
    pop {r4, r5}
    bx lr

.if STORE_COUNT
svalue:                             @ r0 a STORE entry -> r0 its value: its byte, else its old place's value, else its default
    push {r4, lr}
    sub sp, #STORE_BYTES
    mov r4, r0
    mov r0, sp
    bl sread
    ldrb r1, [r4, #3]               @ its byte
    cmp r1, r0
    bhs 2f                          @ past the record
    mov r2, sp
    ldrb r0, [r2, r1]
    cmp r0, #0xff
    beq 2f
    ldrb r1, [r4, #5]
    cmp r0, r1
    bls 3f
2:  mov r0, r4
    bl moved_value
3:  add sp, #STORE_BYTES
    pop {r4, pc}

moved_value:                        @ r0 a STORE entry -> r0 the value at its old place (VIRT_MOVED), or its default
    push {r4, lr}
    mov r4, r0
.if MOVED_COUNT
    ldrh r0, [r4]
    adr.w r1, moved
    movs r2, #MOVED_COUNT
1:  ldrh r3, [r1]
    cmp r3, r0
    beq 2f
    adds r1, #ENTRY
    subs r2, #1
    bne 1b
.endif
    ldrb r0, [r4, #6]
    pop {r4, pc}
.if MOVED_COUNT
2:  mov r0, r1                      @ a container's entry: value reads its record
    bl value
    pop {r4, pc}
.endif

sread:                              @ r0 a STORE_BYTES buffer -> the record in it, 0xff past its end; r0 its length (0: none)
    push {r4, lr}
    mov r4, r0
    movs r1, #0xff
    movs r2, #STORE_BYTES
1:  subs r2, #1
    strb r1, [r4, r2]
    bne 1b
    movs r0, #VIRT_TAG
    mov r1, r4
    movs r2, #STORE_BYTES
    ldr r12, =HS_GET
    blx r12
    cmp r0, #0
    it lt
    movlt r0, #0
    cmp r0, #STORE_BYTES
    it hi
    movhi r0, #STORE_BYTES
    pop {r4, pc}

sstore:                             @ r0 a STORE entry, r1 value: the record rewritten with every STORE field's value and this one
    push {r4-r8, lr}
    sub sp, #STORE_BYTES
    mov r4, r0
    mov r5, r1
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_LOCK
    blx r3
    mov r0, sp
    bl sread
    mov r6, r0
    adr.w r7, table
    movw r8, #VIRT_COUNT * ENTRY
    add r8, r7
1:  cmp r7, r8
    bhs 3f
    ldrb r0, [r7, #2]
    cmp r0, #STORE_CID
    bne 2f
    mov r0, r7
    bl value
    ldrb r1, [r7, #3]
    mov r2, sp
    strb r0, [r2, r1]
2:  adds r7, #ENTRY
    b 1b
3:  ldrb r1, [r4, #3]
    mov r2, sp
    strb r5, [r2, r1]
    movs r2, #STORE_END
    cmp r6, r2
    it hi
    movhi r2, r6                    @ a longer record keeps its bytes past ours (another build's fields)
    movs r0, #VIRT_TAG
    mov r1, sp
    ldr r12, =HS_PUT
    blx r12
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_UNLOCK
    blx r3
    add sp, #STORE_BYTES
    pop {r4-r8, pc}
.endif

.ltorg
.p2align 2
.if MOVED_COUNT
moved:
    VIRT_MOVED
.endif
.p2align 2
.if VIRT_LEARN
virt_forget:                        @ MIDI Learn's forget (ID), filled in by tools/features/usb_monitor.py
    .word 0
virt_held:                          @ the HXtra setting whose knob is held down (0: none), for MIDI Learn
    .hword 0, 0
.endif
table:
    VIRT_TABLE
.p2align 2
presses:
    VIRT_PRESS
labels:
    VIRT_LABELS
