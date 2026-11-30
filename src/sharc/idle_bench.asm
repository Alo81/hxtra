// idle_bench.asm - a test image only (HX_DDR2_BENCH=1 HX_BENCH_ASM=src/sharc/idle_bench.asm, fork issue #6): where the DSP's
// time goes. Each block is split three ways:
//   - the block's graph: from the first input reader call (io_mix.asm xi_mix, X_GSTART) to X_METER at the phones' writer,
//     timed with EMUCLK;
//   - idle: the stock idle loop's own figure, DM 0xc2fd5 (main at 0x1736c3 spins 5,000,000 passes between two EMUCLK reads and
//     stores 3.0e9 / cycles, a float: 100 = never interrupted; docs/research/KIT_UNIT_MEASUREMENTS.md, 1,509 cycles a point);
//   - the rest (interrupts and the background work between blocks): 100% less the two.
// Over a window of 4096 blocks (about 1.4 s), frame words 230..239 (drawn by the meter strip with MM_BENCH):
//   0 idle now x100, 1 idle least x100, 2 idle most x100 (each as it was at a block's end in the window),
//   3 graph least, 4 graph most, 5 graph mean (cycles), 6 block period least, 7 most (cycles between X_METER calls),
//   8 windows since start, 9 the idle figure's updates in the window (one per 5,000,000 idle passes).
// Registers: as X_METER's (R0..R9, I1, I4, I5, M4, M5 free; L1, L4, L5 0).
//@@DATA
CC_FLAG:  .space 1                      // EMUCLK at the block's first input reader call; 0 between blocks
IB_MM:    .word 0x7FFFFFFF, 0, 0x7FFFFFFF, 0, 0x7FFFFFFF, 0   // this window's least and most: idle x100, graph, period
IB_SUM:   .space 1                      // this window's graph cycles
IB_END:   .space 1                      // EMUCLK at the last block's end
IB_LAST:  .space 1                      // the idle word as last seen (its bits)
IB_UPD:   .space 1                      // its changes this window
IB_CNT:   .space 1                      // blocks in this window
IB_WIN:   .space 1                      // windows
IB_OUT:   .space 10                     // the last window's
IB_R1:    .space 1                      // X_GSTART's save of R1
//@@CODE
X_GSTART:                               // at every input reader call: the block's start, the first time. No stack: in a
    PUSH STS;                           // primitive's process code I7 is the dispatcher's, not a C stack (an I7 push
    DM(IB_R1) = R1;                     // here hung the unit at boot, HXtra_idle_1)
    R1 = DM(CC_FLAG);
    R1 = PASS R1;
    IF NE JUMP ib_g;
    DM(CC_FLAG) = EMUCLK;
ib_g:
    R1 = DM(IB_R1);
    POP STS;
    RTS;

X_BENCH:
    R2 = EMUCLK;                        // the block's end
    R3 = DM(CC_FLAG);
    R0 = 0;
    DM(CC_FLAG) = R0;
    R0 = R2 - R3;                       // graph cycles
    I4 = IB_MM + 2;
    CALL ib_rec;
    R1 = DM(IB_SUM);
    R1 = R1 + R0;
    DM(IB_SUM) = R1;
    R3 = DM(IB_END);                    // block period
    DM(IB_END) = R2;
    R0 = R2 - R3;
    I4 = IB_MM + 4;
    CALL ib_rec;
    R4 = DM(0xc2fd5);                   // idle: count its updates, and keep it x100
    R1 = DM(IB_LAST);
    COMP(R4, R1);
    IF EQ JUMP ib_same;
    DM(IB_LAST) = R4;
    R1 = DM(IB_UPD);
    R1 = R1 + 1;
    DM(IB_UPD) = R1;
ib_same:
    R1 = 0x42C80000;                    // 100.0
    F4 = F4 * F1;
    R0 = FIX F4;
    DM(IB_OUT + 0) = R0;
    I4 = IB_MM;
    CALL ib_rec;
    R0 = DM(IB_CNT);
    R0 = R0 + 1;
    R1 = 4095;
    R0 = R0 AND R1;
    DM(IB_CNT) = R0;
    IF NE JUMP ib_frames;
    I4 = IB_MM;                         // a window's end: out, and a new window
    I5 = IB_OUT + 1;
    LCNTR = 3, DO ib_l UNTIL LCE;
      R0 = DM(0, I4);
      DM(I5, 1) = R0;
      R0 = DM(1, I4);
      DM(I5, 1) = R0;
      R0 = 0x7FFFFFFF;
      DM(0, I4) = R0;
      R0 = 0;
      DM(1, I4) = R0;
ib_l: MODIFY(I4, 2);
    R0 = DM(IB_OUT + 3);                // least, most, least, most -> graph least, most, mean, period least, most
    R1 = DM(IB_OUT + 4);
    R2 = DM(IB_OUT + 5);
    R3 = DM(IB_OUT + 6);
    DM(IB_OUT + 3) = R0;
    DM(IB_OUT + 4) = R1;
    DM(IB_OUT + 6) = R2;
    DM(IB_OUT + 7) = R3;
    R0 = DM(IB_SUM);
    R0 = LSHIFT R0 BY -12;
    DM(IB_OUT + 5) = R0;
    R0 = 0;
    DM(IB_SUM) = R0;
    R0 = DM(IB_WIN);
    R0 = R0 + 1;
    DM(IB_WIN) = R0;
    DM(IB_OUT + 8) = R0;
    R0 = DM(IB_UPD);
    DM(IB_OUT + 9) = R0;
    R0 = 0;
    DM(IB_UPD) = R0;
ib_frames:
    R8 = DM(FRAME_PTR);
    I4 = R8;
    CALL ib_frame;
    R1 = DM(FRAME_STRIDE);
    R8 = R8 + R1;
    I4 = R8;
    JUMP ib_frame;

ib_frame:                               // I4 a frame buffer: IB_OUT into words 230..239 when it is a frame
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
    I5 = IB_OUT;
    LCNTR = 10, DO ib_b UNTIL LCE;
      R0 = DM(I5, 1);
ib_b: DM(I1, 1) = R0;
    RTS;

ib_rec:                                 // R0 a value, I4 its {least, most}
    R1 = DM(0, I4);
    R1 = MIN(R1, R0);
    DM(0, I4) = R1;
    R1 = DM(1, I4);
    R1 = MAX(R1, R0);
    RTS (DB);
    DM(1, I4) = R1;
    NOP;
//@@DDR2
