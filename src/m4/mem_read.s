@ mem_read.s - test builds only: HX Edit's editor service gets one more command, CMD, whose parameter is 8 bytes {u32 address,
@ u32 length} (little-endian); the reply is {0x66: seq, 0x67: 0, 0x68: bin32} holding those bytes of memory as they are when
@ read, so a computer can take a snapshot of the running unit for the emulator (tools/hx_memread.py). A length of 1..MAX inside
@ one of RANGES (the SDRAM, the M4's SRAMs, the boot ROM) is read; any other request gets the dispatcher's error reply, so a
@ wrong address cannot fault the unit. The bytes go through a small buffer of this module's, a word at a time when the address
@ and length allow, in CHUNK pieces to the stream, holding its lock as every reply does. tools/features/mem_read.py chains
@ mr_register after the editor's command registration at boot.
.syntax unified
.thumb
.include "usb.inc"                  @ CMD: this feature's line in tools/usb_commands.py
.equ SERVICE, 6                     @ the editor
.equ REGISTER, 0x28e165f1           @ (command, {first, then, 0}): the editor's command table
.equ NO_PARAMS, 0x28e19205          @ returns 0: the second call, as the command replies in the first
.equ WRITER, 0x28e157c9             @ (service) -> the service's reply writer {context, write(context, bytes, n)}
.equ PREFIX_LEN, 0x28e157ed         @ (service) -> the word counting the bytes it holds
.equ PREFIX, 0x28e15811             @ (service) -> those bytes
.equ PREFIX_RESET, 0x28e15835       @ (service): empties it
.equ REPLY_HEAD, 0x28e15879         @ (writer, seq, status): the reply map's head, up to the result's key
.equ LOCK, 0x28e24c01               @ (stream - 8): the stream's lock, held around a reply's writes
.equ UNLOCK, 0x28e24bb1
.equ MAX, 0x10000                   @ bytes a request
.equ CHUNK, 1024                    @ bytes copied and sent at a time
.equ BIN32, 0xc6
.equ FIXSTR8, 0xa8                  @ MessagePack heads of an 8-byte parameter: hx_ctl packs bytes as a string
.equ STR8, 0xd9
.equ BIN8, 0xc4

mr_register:                        @ after the editor registers its commands at boot: CMD too
    push {r4, lr}
    sub sp, #16
    adr.w r0, mr_cmd
    orr r0, r0, #1
    ldr r1, =NO_PARAMS
    movs r2, #0
    str r0, [sp, #4]
    str r1, [sp, #8]
    str r2, [sp, #12]
    movs r0, #CMD
    add r1, sp, #4
    ldr r3, =REGISTER
    blx r3
    add sp, #16
    pop {r4, pc}

mr_cmd:                             @ r0 the stream, r1 the request {its bytes, their count, the parameter's offset, seq} -> r0
    push {r4-r10, lr}               @ the stream's result, or -3 for the dispatcher's error reply
    sub sp, #16                     @ [sp] the headers
    mov r10, r0
    mov r8, r1
    ldr r2, [r1]
    ldr r3, [r1, #4]
    ldr r4, [r1, #8]
    cmp r4, r3
    bhs mr_bad
    ldrb r0, [r2, r4]
    adds r4, #1
    cmp r0, #FIXSTR8
    beq mr_param
    cmp r0, #STR8
    it ne
    cmpne r0, #BIN8
    bne mr_bad
    cmp r4, r3
    bhs mr_bad
    ldrb r0, [r2, r4]
    adds r4, #1
    cmp r0, #8
    bne mr_bad
mr_param:                           @ the 8 bytes at r2 + r4, at any address
    adds r0, r4, #8
    cmp r0, r3
    bhi mr_bad
    add r0, r2, r4
    bl mr_u32
    mov r5, r0                      @ the address
    add r0, r2, r4
    adds r0, #4
    bl mr_u32
    mov r6, r0                      @ the length
    subs r0, r6, #1
    cmp r0, #MAX
    bhs mr_bad                      @ 0, or above MAX
    adds r7, r5, r6                 @ the end
    bcs mr_bad                      @ past 4 GB
    adr.w r0, mr_ranges
mr_range:
    ldr r1, [r0], #8
    cmp r1, #0
    beq mr_bad
    cmp r5, r1
    blo mr_range
    ldr r1, [r0, #-4]
    cmp r7, r1
    bhi mr_range
    movs r0, #SERVICE               @ the reply's head, through the service's writer
    ldr r3, =WRITER
    blx r3
    mov r4, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_LEN
    blx r3
    mov r7, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX
    blx r3
    mov r9, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_RESET
    blx r3
    mov r0, r4
    ldrh r1, [r8, #0xc]
    movs r2, #0
    ldr r3, =REPLY_HEAD
    blx r3
    movs r0, #BIN32
    strb r0, [sp]
    lsrs r0, r6, #24
    strb r0, [sp, #1]
    lsrs r0, r6, #16
    strb r0, [sp, #2]
    lsrs r0, r6, #8
    strb r0, [sp, #3]
    strb r6, [sp, #4]
    ldr r0, [r4]
    ldr r3, [r4, #4]
    mov r1, sp
    movs r2, #5
    blx r3
    sub.w r0, r10, #8
    ldr r3, =LOCK
    blx r3
    movs r0, #0
    strh r0, [sp]
    movs r0, #SERVICE
    strh r0, [sp, #2]
    ldr r0, [r7]
    add r0, r6
    str r0, [sp, #4]                @ the message: the prefix and the bytes
    mov r1, sp
    movs r2, #8
    bl mr_write
    mov r1, r9
    ldr r2, [r7]
    bl mr_write
mr_send:                            @ r5 the next byte, r6 the bytes left
    cbz r6, mr_sent
    mov r2, r6
    cmp r2, #CHUNK
    it hi
    movhi r2, #CHUNK
    adr.w r1, mr_buf
    orr r0, r5, r2
    tst r0, #3
    bne mr_bytes
    movs r3, #0
mr_words:
    ldr r0, [r5, r3]
    str r0, [r1, r3]
    adds r3, #4
    cmp r3, r2
    blo mr_words
    b mr_copied
mr_bytes:
    movs r3, #0
mr_byte:
    ldrb r0, [r5, r3]
    strb r0, [r1, r3]
    adds r3, #1
    cmp r3, r2
    blo mr_byte
mr_copied:
    add r5, r2
    sub r6, r2
    bl mr_write
    b mr_send
mr_sent:
    mov r0, r10
    movs r1, #0
    ldr r3, [r10]
    ldr r3, [r3, #0xc]
    blx r3                          @ the message is complete
    mov r4, r0
    sub.w r0, r10, #8
    ldr r3, =UNLOCK
    blx r3
    mov r0, r4
    b mr_done
mr_bad:
    mvn r0, #2                      @ -3, as the stock commands refuse a parameter
mr_done:
    add sp, #16
    pop {r4-r10, pc}

mr_u32:                             @ r0 -> the little-endian word there, at any address (r0, r1 only)
    ldrb r1, [r0, #3]
    lsls r1, r1, #8
    push {r2}
    ldrb r2, [r0, #2]
    orrs r1, r2
    lsls r1, r1, #8
    ldrb r2, [r0, #1]
    orrs r1, r2
    lsls r1, r1, #8
    ldrb r2, [r0]
    orr r0, r1, r2
    pop {r2}
    bx lr

mr_write:                           @ r1 bytes, r2 how many: to the stream, r10
    mov r0, r10
    ldr r3, [r10]
    ldr r3, [r3, #4]
    bx r3

.ltorg
.align 2
mr_ranges:                          @ {start, end} the reads may take, then 0 (LPC4350; docs/resource-limits.md)
    .word 0x10000000, 0x10020000    @ local SRAM, 128 KB: the image's 0x10000000 segment (the functions tests call ROM)
    .word 0x10080000, 0x10092000    @ local SRAM, 72 KB
    .word 0x10400000, 0x10410000    @ the boot ROM, 64 KB
    .word 0x20000000, 0x20010000    @ AHB SRAM, 64 KB
    .word 0x28000000, 0x2a000000    @ the SDRAM, 32 MB: the app's code and data, a RAM run's hooks at 0x29000000
    .word 0
mr_buf:
    .space CHUNK
