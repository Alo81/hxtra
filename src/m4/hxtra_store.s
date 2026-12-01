@ hxtra_store.s - HXtra's own store (tools/features/hxtra_store.py): Globals file 7, which no stock code writes or deletes
@ (docs/research/m4/settings.md). The file, kept whole in RAM at hs_file:
@   +0 'HXst'  +4 version (u8, 1)  +5 0  +6 length of the records (u16)  +8 CRC-32 of the records  +12 the records
@ A record is a tag (1..255), a length (0..255) and that many bytes. Records of tags this build doesn't know stay as they are, so a
@ rewrite by an older build keeps a newer build's data. A file of another version is foreign: the store starts empty and never
@ writes it. A file with a bad magic or CRC (or none) starts empty and is overwritten at the first save.
@ hs_load runs in the boot task, after the boot reads the stock settings (file 1); hs_save after each settings save job (the work
@ queue's task, which writes the stock files): writing from the boot task hung the unit. hs_get and hs_put may be called from any
@ task after the boot: they hold interrupts off while they touch the buffer, and hs_save writes a copy taken the same way.
.syntax unified
.thumb
.include "store.inc"                @ FS, FILE, OPEN, READ, WRITE, CLOSE (Thumb addresses), MAX (bytes of records)

.equ MAGIC, 0x74735848              @ 'HXst'
.equ VERSION, 1
.equ HDR, 12
.equ F_LOADED, 1
.equ F_DIRTY, 2
.equ F_FOREIGN, 4
.equ HANDLE, 0x60                   @ a store handle (0x54 bytes used), zeroed

.global hs_get
.global hs_put

@ ---------------------------------------------------------------- load and save

hs_load:                            @ after the boot's read of Globals file 1: file 7 into hs_file
    push {r4-r6, lr}
    sub sp, #HANDLE
    adr.w r4, hs_data
    mov r0, sp
    movs r1, #HANDLE
    bl hs_zero
    adr.w r0, hs_file               @ start empty
    movs r1, #HDR
    bl hs_zero
    movs r2, #0                     @ read
    bl hs_open
    str r0, [r4, #4]                @ status: the open's result for now
    cmp r0, #0
    blt hs_load_done                @ none: empty
    ldr r2, [sp, #0x30]             @ the file's length
    movw r1, #HDR + MAX
    cmp r2, r1
    it hi
    movhi r2, r1
    mov r5, r2
    cbz r2, hs_load_close
    mov r0, sp
    adr.w r1, hs_file
    ldr r12, =READ
    blx r12
    mov r5, r0                      @ bytes read
hs_load_close:
    mov r0, sp
    ldr r12, =CLOSE
    blx r12
    adr.w r6, hs_file
    movs r0, #0                     @ status 0: empty
    cmp r5, #HDR
    blt hs_load_bad
    ldr r1, [r6, #0]
    ldr r2, =MAGIC
    cmp r1, r2
    bne hs_load_bad
    ldrb r1, [r6, #4]
    cmp r1, #VERSION
    bne hs_load_foreign
    ldrh r1, [r6, #6]
    cmp r1, #MAX
    bhi hs_load_bad
    adds r2, r1, #HDR
    cmp r5, r2
    blt hs_load_bad
    add r0, r6, #HDR
    bl hs_crc
    ldr r1, [r6, #8]
    cmp r0, r1
    bne hs_load_bad
    movs r0, #1                     @ status 1: good
    str r0, [r4, #4]
    b hs_load_done
hs_load_foreign:
    ldr r0, [r4, #0]
    orr r0, r0, #F_FOREIGN
    str r0, [r4, #0]
    movs r0, #2                     @ status 2: foreign
    b hs_load_empty
hs_load_bad:
    cmp r5, #0
    it ne
    movne r0, #-1                   @ status -1: unreadable (0: an empty file)
hs_load_empty:
    str r0, [r4, #4]
    mov r0, r6
    movs r1, #HDR
    bl hs_zero
hs_load_done:
    ldr r0, [r4, #0]
    orr r0, r0, #F_LOADED
    str r0, [r4, #0]
    add sp, #HANDLE
    pop {r4-r6, pc}

hs_save:                            @ after each settings save job: the file, when a put changed it
    push {r4-r6, lr}
    sub sp, #HANDLE
    adr.w r4, hs_data
    ldr r0, [r4, #0]
    and r0, r0, #F_DIRTY | F_FOREIGN | F_LOADED
    cmp r0, #F_DIRTY | F_LOADED
    bne hs_save_done
    adr.w r5, hs_stage              @ a copy, taken with interrupts off, the dirty flag cleared with it
    adr.w r1, hs_file
    mrs r6, primask
    cpsid i
    ldrh r2, [r1, #6]
    adds r2, #HDR
    mov r0, r5
    bl hs_copy
    ldr r0, [r4, #0]
    bic r0, r0, #F_DIRTY
    str r0, [r4, #0]
    msr primask, r6
    ldrh r6, [r5, #6]               @ the copy's length
    ldr r0, =MAGIC
    str r0, [r5, #0]
    movs r0, #VERSION
    str r0, [r5, #4]                @ version, 0, then the length again
    strh r6, [r5, #6]
    add r0, r5, #HDR
    mov r1, r6
    bl hs_crc
    str r0, [r5, #8]
    mov r0, sp
    movs r1, #HANDLE
    bl hs_zero
    movs r2, #1                     @ write
    bl hs_open
    cmp r0, #0
    blt hs_save_failed
    mov r0, sp
    mov r1, r5
    ldrh r2, [r5, #6]
    adds r2, #HDR
    ldr r12, =WRITE
    blx r12
    mov r6, r0
    mov r0, sp
    ldr r12, =CLOSE
    blx r12
    cmp r6, #0
    it lt
    movlt r0, r6                    @ the write's error
    blt hs_save_failed
    cmp r0, #0
    bge hs_save_done
hs_save_failed:                     @ try again after the next save job
    str r0, [r4, #8]
    ldr r0, [r4, #0]
    orr r0, r0, #F_DIRTY
    str r0, [r4, #0]
hs_save_done:
    add sp, #HANDLE
    pop {r4-r6, pc}

hs_open:                            @ r2 mode, the handle at the caller's sp -> r0 (the 5th argument, 0, on the stack)
    push {r4, lr}
    add r3, sp, #8
    sub sp, #8
    movs r0, #0
    str r0, [sp]
    ldr r0, =FS
    movs r1, #FILE
    ldr r12, =OPEN
    blx r12
    add sp, #8
    pop {r4, pc}

@ ---------------------------------------------------------------- get and put

hs_get:                             @ r0 tag, r1 buffer, r2 its size -> r0 the record's length (bytes copied: up to the size), -1: none
    push {r4-r7, lr}
    mov r6, r1
    mov r7, r2
    mrs r5, primask
    cpsid i
    bl hs_find
    cmp r0, #0
    blt hs_get_done
    mov r4, r1                      @ the length
    cmp r7, r1
    it lo
    movlo r1, r7
    mov r2, r1
    adr.w r1, hs_file
    add r1, r0
    adds r1, #HDR + 2
    mov r0, r6
    bl hs_copy
    mov r0, r4
hs_get_done:
    msr primask, r5
    pop {r4-r7, pc}

hs_put:                             @ r0 tag (1..255), r1 data, r2 its length (0..255) -> r0 0, or -1: no room, a foreign file, a bad tag
    push {r4-r11, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mrs r11, primask
    cpsid i
    adr.w r9, hs_data
    adr.w r10, hs_file
    ldr r0, [r9, #0]
    tst r0, #F_FOREIGN
    bne hs_put_no
    subs r0, r4, #1
    cmp r0, #254
    bhi hs_put_no
    cmp r6, #255
    bhi hs_put_no
    mov r0, r4
    bl hs_find                      @ r0 its offset among the records, r1 its length
    ldrh r7, [r10, #6]              @ the records' length
    mov r8, r0
    cmp r0, #0
    blt hs_put_new
    cmp r1, r6
    bne hs_put_resize
    add r2, r10, #HDR + 2           @ the same length: new bytes in place, dirty only when they differ
    add r2, r0
    movs r3, #0
hs_put_cmp:
    cmp r3, r6
    beq hs_put_ok                   @ the same bytes
    ldrb r0, [r2, r3]
    ldrb r1, [r5, r3]
    adds r3, #1
    cmp r0, r1
    beq hs_put_cmp
    mov r0, r2
    mov r1, r5
    mov r2, r6
    bl hs_copy
    b hs_put_dirty
hs_put_resize:                      @ room for the new one without the old one?
    subs r0, r7, r1
    subs r0, #2
    adds r0, r6
    adds r0, #2
    cmp r0, #MAX
    bhi hs_put_no
    add r0, r10, #HDR               @ the old one out: the records after it move down
    add r0, r8                      @ dst
    adds r2, r1, #2                 @ its size
    adds r1, r0, r2                 @ src
    subs r7, r2                     @ the new length
    adds r3, r8, r2
    ldrh r2, [r10, #6]
    subs r2, r3                     @ bytes after it
    bl hs_copy
    b hs_put_append
hs_put_new:
    adds r0, r7, r6
    adds r0, #2
    cmp r0, #MAX
    bhi hs_put_no
hs_put_append:
    add r0, r10, #HDR
    add r0, r7
    strb r4, [r0], #1
    strb r6, [r0], #1
    mov r1, r5
    mov r2, r6
    bl hs_copy
    adds r7, #2
    add r7, r6
    strh r7, [r10, #6]
hs_put_dirty:
    ldr r0, [r9, #0]
    orr r0, r0, #F_DIRTY
    str r0, [r9, #0]
hs_put_ok:
    movs r0, #0
    b hs_put_done
hs_put_no:
    mov r0, #-1
hs_put_done:
    msr primask, r11
    pop {r4-r11, pc}

hs_find:                            @ r0 tag -> r0 its record's offset among the records and r1 its length, or r0 -1
    push {r4-r6, lr}
    adr.w r4, hs_file
    ldrh r5, [r4, #6]
    adds r4, #HDR
    movs r6, #0
hs_find_next:
    adds r2, r6, #2
    cmp r2, r5
    bhi hs_find_none                @ the end (a record cut short counts as none)
    ldrb r2, [r4, r6]
    adds r3, r4, r6
    ldrb r1, [r3, #1]
    cmp r2, r0
    beq hs_find_hit
    adds r6, #2
    add r6, r1
    b hs_find_next
hs_find_hit:
    mov r0, r6
    pop {r4-r6, pc}
hs_find_none:
    mov r0, #-1
    pop {r4-r6, pc}

@ ---------------------------------------------------------------- helpers

hs_copy:                            @ r0 dst, r1 src, r2 bytes, forwards (dst below src when they overlap); keeps r1
    push {r1, r3}
    cbz r2, 2f
1:  ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, #1
    bne 1b
2:  pop {r1, r3}
    bx lr

hs_zero:                            @ r0 address, r1 bytes (a multiple of 4)
    movs r2, #0
1:  subs r1, #4
    blt 2f
    str r2, [r0, r1]
    b 1b
2:  bx lr

hs_crc:                             @ r0 data, r1 bytes -> r0 its CRC-32 (reflected, 0xedb88320, as zlib.crc32)
    push {r4, lr}
    mov r2, #-1
    ldr r4, =0xedb88320
1:  cbz r1, 3f
    ldrb r3, [r0], #1
    eors r2, r3
    movs r3, #8
2:  lsrs r2, r2, #1
    it cs
    eorcs r2, r4
    subs r3, #1
    bne 2b
    subs r1, #1
    b 1b
3:  mvn r0, r2
    pop {r4, pc}

.ltorg
.balign 4
hs_data:                            @ +0 flags (F_*), +4 the load's status (0 empty, 1 good, 2 foreign, -1 unreadable, or the
    .word 0, 0, 0                   @ open's error), +8 the last failed save's error
hs_file:
    .space HDR + MAX
hs_stage:
    .space HDR + MAX
