// ddr2_bench.asm - a test image only (HX_DDR2_BENCH=1, fork issue #6): how fast our code runs from DDR2 against internal RAM,
// and what core reads of DDR2 data cost, on the unit. tools/patch_usbmon.py puts X_BENCH and its data in io_mix.asm's internal
// room (data after its own, code before its control function) and XB_EXT in DDR2 after X_CTRL; X_METER calls X_BENCH at the end of every block. Each test is
// timed with EMUCLK (core cycles) and kept as the least and the most over a window of 256 blocks; at each window's end the ten go
// into the frames' words 230..239 (src/m4/mixer_meter.s with MM_BENCH draws them in place of the strip's names and L bars):
//   0 a DO loop in DDR2, 64 passes of 4 adds; 1 64 adds in a row in internal RAM; 2 the same 64 adds in DDR2; 3 a DO loop in
//   DDR2 whose 40-add body is more than the 32-entry instruction cache holds, 8 passes; 4 the 64 x 4 loop in internal RAM, its
//   most replaced by MODE2 (bit 4 CADIS, bit 6 EXTCADIS: the cache off, the external cache off). Each test a call and return.
//   (The first bench, 2026-11-30, timed the EMUCLK pair and 64 sequential and scattered DDR2 reads in tests 0, 3 and 4:
//   docs/research/sharc/ddr2-speed.md.)
// Registers: as X_METER's (R0..R9, I1, I4, I5, M4, M5 free; L1, L4, L5 0).
//@@DATA
XB_MM:    .word 0x7FFFFFFF, 0, 0x7FFFFFFF, 0, 0x7FFFFFFF, 0, 0x7FFFFFFF, 0, 0x7FFFFFFF, 0   // this window's least and most, a test
XB_OUT:   .space 10                     // the last window's
XB_CNT:   .space 1
XG_R1:    .space 1                      // X_GSTART's save of R1
CC_FLAG:  .space 1                      // io_mix.asm's //BENCH line at xi_mix writes it (cold_count.asm reads it)
//@@CODE
X_GSTART:                               // at every input reader call: CC_FLAG = EMUCLK the first time in a block
    PUSH STS;
    DM(XG_R1) = R1;                     // no stack: I7 is the dispatcher's in process code
    R1 = DM(CC_FLAG);
    R1 = PASS R1;
    IF NE JUMP xg_x;
    DM(CC_FLAG) = EMUCLK;
xg_x:
    R1 = DM(XG_R1);
    POP STS;
    RTS;
.equ XB_N, 5
X_BENCH:
    R2 = EMUCLK;
    CALL XB_EXTLOOP;
    R3 = EMUCLK;
    R0 = R3 - R2;
    I4 = XB_MM;
    CALL xb_rec;
    R2 = EMUCLK;
    CALL XB_INT;
    R3 = EMUCLK;
    R0 = R3 - R2;
    I4 = XB_MM + 2;
    CALL xb_rec;
    R2 = EMUCLK;
    CALL XB_EXT;
    R3 = EMUCLK;
    R0 = R3 - R2;
    I4 = XB_MM + 4;
    CALL xb_rec;
    R2 = EMUCLK;
    CALL XB_EXTBIG;
    R3 = EMUCLK;
    R0 = R3 - R2;
    I4 = XB_MM + 6;
    CALL xb_rec;
    R2 = EMUCLK;
    CALL XB_INTLOOP;
    R3 = EMUCLK;
    R0 = R3 - R2;
    I4 = XB_MM + 8;
    CALL xb_rec;
    R0 = DM(XB_CNT);
    R1 = 1;
    R0 = R0 + R1;
    R1 = 255;
    R0 = R0 AND R1;
    DM(XB_CNT) = R0;
    IF NE JUMP xb_frames;
    I4 = XB_MM;                         // a window's end: out, and a new window
    I5 = XB_OUT;
    LCNTR = XB_N, DO xb_l3 UNTIL LCE;
      R0 = DM(0, I4);
      DM(I5, 1) = R0;
      R0 = DM(1, I4);
      DM(I5, 1) = R0;
      R0 = 0x7FFFFFFF;
      DM(0, I4) = R0;
      R0 = 0;
      DM(1, I4) = R0;
xb_l3: MODIFY(I4, 2);
    R0 = MODE2;
    DM(XB_OUT + 9) = R0;
xb_frames:
    R8 = DM(FRAME_PTR);
    I4 = R8;
    CALL xb_frame;
    R1 = DM(FRAME_STRIDE);
    R8 = R8 + R1;
    I4 = R8;
    JUMP xb_frame;

xb_frame:                               // I4 a frame buffer: XB_OUT into words 230..239 when it is a frame
    R0 = DM(0, I4);
    R1 = MAGIC;
    COMP(R0, R1);
    IF NE RTS;
    R0 = DM(255, I4);
    R1 = TRAIL;
    COMP(R0, R1);
    IF NE RTS;
    R0 = I4;
    R1 = 230;
    R0 = R0 + R1;
    I1 = R0;
    I5 = XB_OUT;
    LCNTR = 10, DO xf_b UNTIL LCE;
      R0 = DM(I5, 1);
xf_b: DM(I1, 1) = R0;
    RTS;

xb_rec:                                 // R0 cycles, I4 a test's {least, most}
    R1 = DM(0, I4);
    R1 = MIN(R1, R0);
    DM(0, I4) = R1;
    R1 = DM(1, I4);
    R1 = MAX(R1, R0);
    RTS (DB);
    DM(1, I4) = R1;
    NOP;

XB_INTLOOP:                             // 64 passes of 4 adds, internal
    LCNTR = 64, DO xil UNTIL LCE;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
xil:  R4 = R4 + R5;
    RTS;

XB_INT:                                 // 64 adds, internal
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    RTS;
//@@DDR2
XB_EXTLOOP:                             // 64 passes of 4 adds, in DDR2
    LCNTR = 64, DO xel UNTIL LCE;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
xel:  R4 = R4 + R5;
    RTS;
XB_EXTBIG:                              // 8 passes of 40 adds, in DDR2: more than the cache's 32 entries
    LCNTR = 8, DO xeb UNTIL LCE;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
      R4 = R4 + R5;
xeb:  R4 = R4 + R5;
    RTS;
XB_EXT:                                 // the same 64 adds, in DDR2
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    R4 = R4 + R5;
    RTS;
