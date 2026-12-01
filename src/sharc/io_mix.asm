// io_mix.asm - the Output Mixer (HX_IO_MIX): while Global Settings > Ins/Outs > Mixer is On, each output jack pair (Main, Send,
// phones) plays its own mix of the two buses the paths end in: A, the Main bus (path A's Output on Main L/R; USB 1/2's playback
// is in it too), and B, the Send bus (path B's Output on Send; Send and FX Loop blocks' sends and USB 3/4's playback are in it).
// Each of the six jack channels is a row of four levels, {A L, A R, B L, B R}, linear, in its record at X_ROWS; a row not in use
// is left as the stock writer wrote it. tools/patch_usbmon.py sets the rows' first levels from HX_IO_MIX at build time (with
// HX_IO_MIX=1, stock routing: Main and the phones from A, the Send from B); the M4 changes each level at run time with a level
// code (X_CTRL, xc_lvl).
// How: the Main writer's (0x2aa8) and the Send writer's (0x2aaa) wrappers keep their 16-sample inputs (X_MAIN, X_SEND); the
// phones' writer (0x2aab), which runs last in a block (sharc/usb-routing.md, "Which writer is which"), notes the phones' level
// (X_PH) and, after its ch 1, rewrites the jack words of each row in use (X_MIX): 32-bit fixed (FIX by 31), stride 2, clipped as
// the stock writers clip. Main's ch 0 is Main L [verified on unit, 2026-11-29: the mixer's L/R came out swapped on Main and on
// bus A with ch 1 taken as L], the Send's ch 0 Send L [verified on unit]; the phones' ch 0 is taken as L
// [hypothesis]. The Volume knob turns every jack: bus A reaches the writers past Main's Level gains, so A carries Main's level
// already, and B gets VOL_T (main_send.asm: Main's level this block) on Main, the Send and, in phones mode 1, the phones. In phones
// mode 0 (X_PHM) the phones take their own level instead, A with Main's taken out (PH / VOL_T, at most 1); a row on the phones is
// then used only in a block where the phones' level was found (the Level gain that ran last before a phones writer wrote its
// input, as main_send.asm finds Main's), and otherwise the phones stay stock. Every level change ramps over the block.
// The meters (src/m4/mixer_meter.s shows them): after the phones' ch 1, the end of a block, X_METER takes each jack channel's
// peak from its words as they leave (whether a row rewrote them or the stock writer left them), and the Input Mixer's reads give
// each input's at the jack (read every block, the Input Mixer On or not). Each meter is a peak that falls DECAY a block (about
// 13 dB a second) and a clip hold: CLIP_HOLD blocks (1 s) from the last block an output reached OUT_CLIP or an input 1.0. The ten
// go to the M4 in the tail of the DSP's outgoing frame (m4/dsp-link.md): the stock send code keeps its two buffers at
// DM(FRAME_PTR) + k * DM(FRAME_STRIDE), k 0 and 1; in each whose first word is MAGIC and last TRAIL, word MTR_W is MTR_TAG and a
// block count, then MTR_W + 1 + i meter i's peak, bit 31 set while it holds a clip.
// The mode word: the M4 adds MIX_CODE * 1000 to Path A Out's code while Mixer is On; X_CTRL takes it off into X_ON and hands the
// rest to CTRL_80 (usb_monitor.asm).
// tools/patch_usbmon.py appends it after main_send.asm (whose S_I1, G_I0, G_I2, VOL_T and the .equs of both it uses), with its
// data and code right after main_send.asm's (XM_DM_BASE, XM_PM_BASE), X_CTRL in DDR2 after CTRL_80 (XM_CTRL_BASE).
.equ MAIN_BUF, 0xc5b4f                  // DM words holding SP4A's (Main), SP4B's (Send) and SP6A's (phones) buffers this block
.equ PHONES_BUF, 0xc5b51
.equ MIX_CODE, 16                       // the M4's code: trim + 1000 * (mode + 1 + MIX_CODE * Mixer)
.equ MIX_MIN, 0x4682A000                // 16720.0: a code with Mixer On (17000 + 1000 * mode + trim, the trim -60..+18)
.equ MIX_STEP, 0x467A0000               // 16000.0
.equ TINY, 0x35800000                   // 2^-20: Main's level under it counts as none, and the phones' A ratio as 1
.equ LVL_MIN, 0x497423F8                // 999999.5: a level code, 1000000 + 128 * crosspoint + step (tools/patch_usbmon.py level_code)
.equ LVL_BASE, 0x49742400               // 1000000.0
.equ N_XP, 24                           // crosspoints: 6 rows of 4 sources; crosspoint N_XP is the phones' mode (step 0 or 1)
.equ STEP_0DB, 61                       // step n > 0 is n - 61 dB: -60..+12; step 0 is silence
.equ DB2LOG2, 0x3E2A1499                // 1 / 6.0206: dB to powers of 2
.equ P1, 0x3F317218                     // 2^f ~ 1 + f (P1 + f (P2 + f P3)) for -1 < f <= 0 (fx_gate.asm's)
.equ P2, 0x3E75FDF0
.equ P3, 0x3D635847
.equ ONE, 0x3F800000
.equ ORIG_2A94, 0x8cdbb                 // the Main jack reader's stock process code, and the Return reader's
.equ ORIG_2A97, 0x8cdca
.equ CHAIN_2A94, XI_CHAIN_2A94          // what each reader's registry entry was before: Input SC's wrapper, or the stock code
.equ CHAIN_2A97, XI_CHAIN_2A97          // (tools/patch_usbmon.py reads it)
.equ ORIG_9C4E, 0x8ea31                 // the Poly engine's stock process code (HX_POLY_IDLE: ENTRY_9C4E)
.equ POLY_CNT, 0x198                    // its state's frame countdown
.equ N_IN, 8                            // the Input Mixer's crosspoints: 2 rows of 4 inputs, after N_XP; then its On
.equ ROW, 11                            // X_ROWS' words a row
.equ N_ROWS, 6                          // then each row's output level
.equ TWO, 0x40000000
.equ N_MTR, 10                          // the meters: the six X_ROWS rows' jack channels, then the inputs Main L, Main R, Return L, Return R
.equ DECAY, 0x3F7FDF3B                  // 0.9995 a block: about 13 dB a second
.equ CLIP_HOLD, 3000                    // blocks: 1 s
.equ OUT_CLIP, 0x7FFF0000               // a jack word this high is full scale (the writers clip at 0x3f7ffffe, 0x7fffff80 fixed)
.equ FRAME_PTR, 0xc4cc5                 // the stock send code's two frame buffers (m4/dsp-link.md)
.equ FRAME_STRIDE, 0xc4cc7
.equ MAGIC, 0xFACEF00D
.equ TRAIL, 0xD00FECAF
.equ MTR_W, 219                         // frame words 219..229: free beside the GR meter's (200, 216..218, 250, 251)
.equ MTR_TAG, 0x4D000000

.section dm XM_DM_BASE
X_ON:     .space 1                      // the Mixer setting: 1 On
X_PHOK:   .space 1                      // 1 when this block's phones' level was found
X_PT:     .space 1                      // the phones' level this block (linear)
X_PHM:    .space 1                      // the phones' mode: 0 their own level (Headphones), 1 the knob, as Main
X_I0:     .space 1
X_SAVE:   .space 16
X_A:      .space 32                     // bus A this block: the Main writer's input, ch 0 (Main L) then ch 1 (Main R)
X_B:      .space 32                     // bus B: the Send writer's input, ch 0 (Send L) then ch 1 (Send R)
// a row, 11 words: the DM word holding its jack pair's buffer, its word in a frame (the channel), 1 when in use, its kind
// (0 Main, 1 Send, 2 phones), its last A and B factors (the ramp), its four levels {A L, A R, B L, B R}, its output level
X_ROWS:
XM_ROWS
X_ROWS_END:
// the Input Mixer: the Input block's L and R each a mix of the four inputs {Main L, Main R, Return L, Return R}
X_INON:   .space 1                      // 1 On: the Input blocks' jack readers give their row, not their input
X_INRD:   .space 1                      // 1 when this block's four inputs are read: the phones' writer, last in a block, clears it
X_IST:    .word 2, 0, 0, 5, 0, 0, 0, 1  // the readers' own states: Main L and Main R (channel, crossfade, peak), Return L and R
X_IN:     .float 1.0, 0.0, 0.0, 0.0     // L's levels {Main L, Main R, Return L, Return R}, linear
          .float 0.0, 1.0, 0.0, 0.0     // R's
X_ISAVE:  .space 8
X_PK:     .space N_MTR                  // the meters' peaks (linear), then their clip holds (blocks left)
X_HOLD:   .space N_MTR
X_MCNT:   .space 1                      // blocks metered
//POLYX_POLY:   .space 1                      // HX_POLY_IDLE: 1 while every Poly-engine block is bypassed (ENTRY_9C4E)
//POLYX_PSAVE:  .space 2                      // ENTRY_9C4E's I4 and MODE1
// the four inputs this block, 16 samples each, are kept in X_A and X_B (64 words): those are free until the output writers,
// which run after every Input block

.section pm XM_PM_BASE
X_SAVE_REGS:                            // SIMD off; R0 and R1 the caller's to keep
    DM(X_SAVE + 0) = R2;
    DM(X_SAVE + 1) = R3;
    DM(X_SAVE + 2) = R4;
    DM(X_SAVE + 3) = R5;
    DM(X_SAVE + 4) = R6;
    DM(X_SAVE + 5) = R7;
    DM(X_SAVE + 6) = I4;
    DM(X_SAVE + 7) = L4;
    DM(X_SAVE + 8) = I5;
    DM(X_SAVE + 9) = L5;
    DM(X_SAVE + 10) = M5;
    DM(X_SAVE + 11) = I1;
    DM(X_SAVE + 12) = L1;
    DM(X_SAVE + 13) = R8;
    RTS (DB);
    DM(X_SAVE + 14) = R9;
    DM(X_SAVE + 15) = M4;

X_LOAD_REGS:
    R2 = DM(X_SAVE + 0);
    R3 = DM(X_SAVE + 1);
    R4 = DM(X_SAVE + 2);
    R5 = DM(X_SAVE + 3);
    R6 = DM(X_SAVE + 4);
    R7 = DM(X_SAVE + 5);
    I4 = DM(X_SAVE + 6);
    L4 = DM(X_SAVE + 7);
    I5 = DM(X_SAVE + 8);
    L5 = DM(X_SAVE + 9);
    M5 = DM(X_SAVE + 10);
    I1 = DM(X_SAVE + 11);
    L1 = DM(X_SAVE + 12);
    R8 = DM(X_SAVE + 13);
    RTS (DB);
    R9 = DM(X_SAVE + 14);
    M4 = DM(X_SAVE + 15);

X_MAIN:                                 // from the Main writer's wrapper, SIMD off, R0 and R1 saved: I0 the instance, I1 its input
    R1 = X_A;
    JUMP x_keep;
X_SEND:                                 // from the Send writer's wrapper, the same
    R1 = X_B;
x_keep:
    R0 = DM(X_ON);
    R0 = PASS R0;
    IF EQ RTS;
    CALL X_SAVE_REGS;
    R0 = DM(0, I0);
    R2 = 1;
    R0 = R0 AND R2;
    R0 = LSHIFT R0 BY 4;
    R0 = R0 + R1;
    I4 = R0;                            // this channel's copy
    L4 = 0;
    L1 = 0;
    LCNTR = 16, DO xk_l UNTIL LCE;
      R0 = DM(I1, 1);
xk_l: DM(I4, 1) = R0;
    JUMP X_LOAD_REGS;

X_PH:                                   // from the phones' writer's wrapper after the stock writer, SIMD off, R0 and R1 saved:
    R0 = 0;                             // I0 the instance; S_I1 its input
    DM(X_INRD) = R0;                    // the end of a block: the Input Mixer reads the inputs again in the next
    CALL X_SAVE_REGS;
    R0 = DM(X_ON);
    R0 = PASS R0;
    IF EQ JUMP xp_meter;
    R0 = DM(0, I0);
    R2 = 1;
    R0 = R0 AND R2;
    IF NE JUMP xp_look;
    R2 = 0;
    DM(X_PHOK) = R2;                    // ch 0: a new block
xp_look:
    R1 = DM(G_I2);
    R2 = DM(S_I1);
    COMP(R1, R2);
    IF NE JUMP xp_ch;                   // the last gain did not write this input
    I4 = DM(G_I0);
    R2 = DM(0, I4);                     // its target, as a word: a positive float orders as an integer
    R1 = 0;
    R2 = MAX(R2, R1);
    R1 = UNITY;
    R2 = MIN(R2, R1);
    DM(X_PT) = R2;
    R2 = 1;
    DM(X_PHOK) = R2;
xp_ch:
    R0 = PASS R0;
    IF NE CALL X_MIX;                   // after ch 1, the last writer in a block
xp_meter:
    R0 = DM(0, I0);
    R1 = 1;
    R0 = R0 AND R1;
    IF NE CALL X_METER;                 // after ch 1: every jack word of the block is written
    JUMP X_LOAD_REGS;

X_METER:                                // the jack channels' meters, and the ten into the frames; I0 kept
    I5 = X_ROWS;
    L5 = 0;
    L1 = 0;
    L4 = 0;
    M5 = 2;                             // the jack words' stride
    I4 = X_PK;
    R6 = -31;
xm_row:
    I1 = DM(0, I5);                     // the DM word holding its jack pair's buffer
    R0 = DM(0, I1);
    R1 = DM(1, I5);
    R0 = R0 + R1;
    I1 = R0;                            // its channel's first word
    R2 = 0;
    LCNTR = 16, DO xm_l UNTIL LCE;
      R0 = DM(I1, M5);
      R0 = ABS R0;
xm_l: R2 = MAX(R2, R0);
    R1 = 0;
    R3 = OUT_CLIP;
    COMP(R2, R3);
    IF GE R1 = PASS R3;
    F0 = FLOAT R2 BY R6;
    CALL xm_put;
    R0 = I5;
    R1 = ROW;
    R0 = R0 + R1;
    I5 = R0;
    R1 = X_ROWS_END;
    COMP(R0, R1);
    IF LT JUMP xm_row;
    R0 = DM(X_MCNT);
    R1 = 1;
    R0 = R0 + R1;
    DM(X_MCNT) = R0;
    R1 = 0xFFFFFF;
    R0 = R0 AND R1;
    R1 = MTR_TAG;
    R7 = R0 OR R1;                      // the tag word
    R8 = DM(FRAME_PTR);
    I4 = R8;
    CALL xm_frame;
    R1 = DM(FRAME_STRIDE);
    R8 = R8 + R1;
    I4 = R8;
    CALL xm_frame;
//BENCH    CALL X_BENCH;                    // ddr2_bench.asm, in a test image with HX_DDR2_BENCH
    RTS;

xm_frame:                               // I4 a frame buffer: the tag R7 and the ten meters into its tail when it is a frame
    R0 = DM(0, I4);
    R1 = MAGIC;
    COMP(R0, R1);
    IF NE RTS;
    R0 = DM(255, I4);
    R1 = TRAIL;
    COMP(R0, R1);
    IF NE RTS;
    DM(MTR_W, I4) = R7;
    R0 = I4;
    R1 = MTR_W + 1;
    R0 = R0 + R1;
    I1 = R0;
    I5 = X_PK;
    LCNTR = N_MTR, DO xf_l UNTIL LCE;
      R1 = DM(N_MTR, I5);               // its clip hold
      R0 = DM(I5, 1);
      R1 = PASS R1;
      IF NE R0 = BSET R0 BY 31;
xf_l: DM(I1, 1) = R0;
    RTS;

xm_put:                                 // F0 a meter's peak this block, R1 nonzero for a clip, I4 its X_PK word: the meter on, I4 past
    F2 = DM(0, I4);
    R3 = DECAY;
    F2 = F2 * F3;
    F2 = MAX(F2, F0);
    DM(0, I4) = F2;
    R2 = DM(N_MTR, I4);
    R3 = 1;
    R2 = R2 - R3;
    R3 = 0;
    R2 = MAX(R2, R3);
    R3 = CLIP_HOLD;
    R1 = PASS R1;
    IF NE R2 = PASS R3;
    DM(N_MTR, I4) = R2;
    MODIFY(I4, 1);
    RTS;

X_MIX:                                  // every row in use: its jack words from buses A and B; I0 kept
    DM(X_I0) = I0;
    I5 = X_ROWS;
    L5 = 0;
    M5 = 2;                             // the jack words' stride
    M4 = 1;
    R9 = 31;
    F8 = 0.99999988;                    // the writers' clip, 0x3f7ffffe
x_rowloop:
    R0 = DM(2, I5);
    R0 = PASS R0;
    IF EQ JUMP x_next;                  // not in use: as the stock writer left it
    // the row's factors: F2 for A, F3 for B. The knob on every jack: A carries Main's level already, B gets VOL_T (Main, Send,
    // and the phones in mode 1); the phones in mode 0: min(PT / VOL_T, 1), PT
    R2 = UNITY;
    F3 = DM(VOL_T);
    R0 = DM(3, I5);
    R1 = 2;
    COMP(R0, R1);
    IF NE JUMP x_factors;               // Main or Send
    R0 = DM(X_PHM);
    R0 = PASS R0;
    IF NE JUMP x_factors;               // the phones on the knob, as Main
    R0 = DM(X_PHOK);
    R0 = PASS R0;
    IF EQ JUMP x_next;                  // no phones' level this block: the phones stay stock
    F3 = DM(X_PT);
    F1 = DM(VOL_T);
    R0 = TINY;
    COMP(F1, F0);
    IF LT JUMP x_factors;               // no Main level to take out: A as it is
    F0 = RECIPS F1;                     // 1 / VOL_T, two Newton steps
    F4 = F0 * F1;
    F5 = 2.0;
    F4 = F5 - F4;
    F0 = F0 * F4;
    F4 = F0 * F1;
    F4 = F5 - F4;
    F0 = F0 * F4;
    F0 = F0 * F3;                       // PT / VOL_T
    F2 = MIN(F0, F2);
x_factors:
    F0 = DM(10, I5);                    // the output's own level, on the whole row
    F2 = F2 * F0;
    F3 = F3 * F0;
    // the ramp: from the row's last factors to these over the block's 16 samples
    F0 = DM(4, I5);
    F1 = DM(5, I5);
    DM(4, I5) = F2;
    DM(5, I5) = F3;
    F4 = 0.0625;
    F2 = F2 - F0;
    F6 = F2 * F4;                       // A's step
    F3 = F3 - F1;
    F7 = F3 * F4;                       // B's step
    F2 = F0;
    F3 = F1;
    I4 = DM(0, I5);                     // the DM word holding its jack pair's buffer
    R0 = DM(0, I4);
    R1 = DM(1, I5);
    R0 = R0 + R1;
    I1 = R0;                            // its channel's first word
    L1 = 0;
    I0 = X_A;                           // A L at +0, A R +16, B L +32, B R +48
    LCNTR = 16, DO x_l UNTIL LCE;
      F2 = F2 + F6;
      F3 = F3 + F7;
      F0 = DM(16, I0);
      F1 = DM(7, I5);
      F0 = F0 * F1;                     // A R
      F1 = DM(32, I0);
      F4 = DM(8, I5);
      F1 = F1 * F4;                     // B L
      F4 = DM(48, I0);
      F5 = DM(9, I5);
      F4 = F4 * F5;
      F1 = F1 + F4;                     // + B R
      F1 = F1 * F3;
      F4 = DM(I0, M4);
      F5 = DM(6, I5);
      F4 = F4 * F5;                     // A L
      F0 = F0 + F4;
      F0 = F0 * F2;
      F0 = F0 + F1;
      F0 = CLIP F0 BY F8;
      R0 = FIX F0 BY R9;
x_l:  DM(I1, M5) = R0;
x_next:
    R0 = I5;
    R1 = ROW;
    R0 = R0 + R1;
    I5 = R0;
    R1 = X_ROWS_END;
    COMP(R0, R1);
    IF LT JUMP x_rowloop;
    I0 = DM(X_I0);
    RTS;

// The Input Mixer. Every Input block reads its inputs with two Main jack readers (0x2a94: I0 its instance, DM(0, I0) the channel,
// 2 Main L, 5 Main R; the two ADC words merged by a crossfade kept in DM(1..2, I0)) and Return readers (0x2a97: DM(0, I0) 0 L,
// else R), each writing 16 samples at I2, then routes one of them by its Input select. While Input Mixer is On (X_INON), each
// reader call runs as stock (CHAIN_2A94 / CHAIN_2A97: Input Sidechain's arm when it is built, else the stock reader), then
// rewrites its 16 samples with the mix for its side, L for Main L and Return L, R for the others; so whichever input the select
// routes, the block's L and R are X_IN's rows, and its meters, Level, gate and output follow. The four inputs are read once a
// block (the first reader call after X_PH), by the stock readers' code with X_IST's own states, so the Main inputs' crossfade
// moves on once a block, as stock.
// Off, a reader call runs as stock and leaves its samples so, but the four inputs are still read once a block, for their meters.
ENTRY_2A94:                             // its stock code sets every register it reads first
    R0 = 0;
    JUMP xi_mix;
ENTRY_2A97:
    R0 = 1;
xi_mix:                                 // R0 0 for a Main reader, 1 for a Return reader
//BENCH    CALL X_GSTART;                   // the bench file's: the block's graph has started (CC_FLAG not 0 until X_BENCH)
    DM(X_ISAVE + 0) = MODE1;
    DM(X_ISAVE + 1) = I0;
    DM(X_ISAVE + 2) = I2;
    DM(X_ISAVE + 3) = I4;
    DM(X_ISAVE + 4) = I5;
    DM(X_ISAVE + 5) = L4;
    DM(X_ISAVE + 6) = L5;
    DM(X_ISAVE + 7) = R0;
    R0 = PASS R0;
    IF NE JUMP xi_r;
    CALL CHAIN_2A94;                    // this instance as stock: its own state moves on, and Input SC arms
    JUMP xi_read;
xi_r:
    CALL CHAIN_2A97;
xi_read:
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    R0 = DM(X_INRD);
    R0 = PASS R0;
    IF NE JUMP xi_rows;                 // read already this block
    R0 = 1;
    DM(X_INRD) = R0;
    I0 = X_IST;
    I2 = X_A;
    CALL ORIG_2A94;
    I0 = X_IST + 3;
    I2 = X_A + 16;
    CALL ORIG_2A94;
    I0 = X_IST + 6;
    I2 = X_A + 32;
    CALL ORIG_2A97;
    I0 = X_IST + 7;
    I2 = X_A + 48;
    CALL ORIG_2A97;
    L4 = 0;
    L5 = 0;
    I4 = X_PK + 6;                      // the inputs' meters
    I5 = X_A;
    CALL xi_meter;
    CALL xi_meter;
    CALL xi_meter;
    CALL xi_meter;
xi_rows:
    R0 = DM(X_INON);
    R0 = PASS R0;
    IF EQ JUMP xi_out;                  // Off: the samples as the stock call left them
    I0 = DM(X_ISAVE + 1);
    R0 = DM(0, I0);                     // this instance's channel
    R1 = DM(X_ISAVE + 7);
    R2 = 4;
    R3 = 0;                             // L's row, at X_IN; R's at X_IN + 4
    R1 = PASS R1;
    IF NE JUMP xi_ret_side;
    R1 = 3;
    COMP(R0, R1);                       // Main: 0..2 the first ADC buffer's channels (Main L), 3..5 the second's (Main R)
    IF GE R3 = R2;
    JUMP xi_side;
xi_ret_side:
    R0 = PASS R0;                       // Return: 0 L, else R
    IF NE R3 = R2;
xi_side:
    R2 = X_IN;
    R3 = R3 + R2;
    I4 = R3;
    L4 = 0;
    L5 = 0;
    R8 = DM(I4, 1);
    R9 = DM(I4, 1);
    R10 = DM(I4, 1);
    R11 = DM(I4, 1);
    I4 = X_A;
    I5 = DM(X_ISAVE + 2);               // this call's 16 samples
    LCNTR = BLOCK, DO xi_l UNTIL LCE;
      R0 = DM(0, I4);
      F0 = F0 * F8;
      R1 = DM(16, I4);
      F1 = F1 * F9;
      F0 = F0 + F1;
      R1 = DM(32, I4);
      F1 = F1 * F10;
      F0 = F0 + F1;
      R1 = DM(48, I4);
      F1 = F1 * F11;
      F0 = F0 + F1;
      MODIFY(I4, 1);
xi_l: DM(I5, 1) = R0;
xi_out:
    I0 = DM(X_ISAVE + 1);
    R0 = DM(X_ISAVE + 2);
    R1 = BLOCK;
    R0 = R0 + R1;
    I2 = R0;                            // past its 16 samples, as the stock reader leaves it
    I4 = DM(X_ISAVE + 3);
    I5 = DM(X_ISAVE + 4);
    L4 = DM(X_ISAVE + 5);
    L5 = DM(X_ISAVE + 6);
    MODE1 = DM(X_ISAVE + 0);
    RTS;

xi_meter:                               // I5 an input's 16 samples, I4 its X_PK word: its meter on; both past
    F2 = 0.0;
    LCNTR = BLOCK, DO xim_l UNTIL LCE;
      F0 = DM(I5, 1);
      F0 = ABS F0;
xim_l: F2 = MAX(F2, F0);
    R1 = 0;
    F3 = 1.0;
    COMP(F2, F3);
    IF GE R1 = PASS R3;
    F0 = PASS F2;
    JUMP xm_put;

// the control function, at XM_CTRL_BASE in DDR2 right after usb_monitor.asm's (tools/block3.py ctrl_place)
.section pm XM_CTRL_BASE
X_CTRL:                                 // the Level gain's control function (pid R4, the value at R8): Mixer's bit off the code
    R2 = GAIN_PID;
    COMP(R4, R2);
    IF NE JUMP CTRL_80;
    I4 = R8;
    R0 = DM(0, I4);
    R2 = LVL_MIN;
    COMP(F0, F2);
    IF GE JUMP xc_lvl;                  // a level, kept here: the gain never sees it
    R2 = CODE_MIN;
    COMP(F0, F2);
    IF LE JUMP CTRL_80;                 // not ours: as it came
    R1 = 0;
    R2 = MIX_MIN;
    COMP(F0, F2);
    IF LT JUMP xc_set;
    R2 = MIX_STEP;
    F0 = F0 - F2;
    DM(0, I4) = R0;                     // the code without Mixer's bit, for CTRL_80
    R1 = 1;
xc_set:
    DM(X_ON) = R1;
    JUMP CTRL_80;

xc_lvl:                                 // F0 the code: 1000000 + 128 * crosspoint + step; C scratch only (R0, R1, R2, R8, R12, I4)
    R2 = LVL_BASE;
    F0 = F0 - F2;
    R2 = HALF;
    F0 = F0 + F2;
    R0 = TRUNC F0;
    R1 = 127;
    R8 = R0 AND R1;                     // the step
    R0 = LSHIFT R0 BY -7;               // the crosspoint
    R1 = N_XP;
    COMP(R0, R1);
    IF GT JUMP xc_in;                   // the Input Mixer's, or none
    IF EQ JUMP xc_phm;
    R1 = 3;
    R12 = R0 AND R1;                    // its source
    R0 = LSHIFT R0 BY -2;               // its row: X_ROWS + ROW * row + 6 + source
    R1 = R0 + R0;
    R1 = R1 + R0;
    R0 = LSHIFT R0 BY 3;
    R0 = R0 + R1;
    R0 = R0 + R12;
    R1 = X_ROWS + 6;
    R0 = R0 + R1;
    I4 = R0;
xc_conv:
    R0 = PASS R8;
    IF EQ JUMP xc_put;                  // step 0: silence (0.0)
    R1 = STEP_0DB;
    R8 = R8 - R1;
    F1 = FLOAT R8;                      // dB, -60..+12
    R2 = DB2LOG2;
    F1 = F1 * F2;
    R2 = TWO;
    F1 = F1 - F2;                       // log2 less 2, at most 0
    R2 = HALF;
    F2 = F1 - F2;
    R0 = TRUNC F2;                      // n, so that f = x - n is in [-0.5, 0.5], where the series is within 0.1 %
    F2 = FLOAT R0;
    F1 = F1 - F2;
    R2 = P3;
    F2 = F1 * F2;
    R12 = P2;
    F2 = F2 + F12;
    F2 = F1 * F2;
    R12 = P1;
    F2 = F2 + F12;
    F2 = F1 * F2;
    R12 = ONE;
    F2 = F2 + F12;
    R1 = 2;
    R0 = R0 + R1;
    F2 = SCALB F2 BY R0;
    R0 = PASS R2;
xc_put:
    DM(0, I4) = R0;
    JUMP xc_ret;
xc_in:                                  // N_XP + 1 + k: X_IN's level k (L's four, then R's); N_XP + 1 + N_IN: Input Mixer On
    R1 = N_XP + 1 + N_IN;
    COMP(R0, R1);
    IF GT JUMP xc_out;                  // an output's level, or none
    IF EQ JUMP xc_inon;
    R1 = X_IN - N_XP - 1;
    R0 = R0 + R1;
    I4 = R0;
    JUMP xc_conv;
xc_inon:
    DM(X_INON) = R8;                    // step 0 Off, 1 On
    JUMP xc_ret;
xc_out:                                 // N_XP + 2 + N_IN + row: that row's output level (word 10)
    R1 = N_XP + 2 + N_IN;
    R0 = R0 - R1;
    IF LT JUMP xc_ret;
    R1 = N_ROWS - 1;
    COMP(R0, R1);
//POLY    IF GT JUMP xc_poly;
    IF GT JUMP xc_ret;                  // none of ours
    R1 = R0 + R0;
    R1 = R1 + R0;
    R0 = LSHIFT R0 BY 3;
    R0 = R0 + R1;
    R1 = X_ROWS + 10;
    R0 = R0 + R1;
    I4 = R0;
    JUMP xc_conv;
xc_phm:
    DM(X_PHM) = R8;
xc_ret:
    R0 = 0;
    I12 = DM(M7, I6);
    JUMP (M14, I12) (DB);
    NOP;
    RFRAME;

// Poly Idle (HX_POLY_IDLE; tools/patch_usbmon.py keeps these //POLY lines only then): the Poly engine (primitive 0x9c4e: Poly
// Wham, Pitch, Capo, Detune, Bass Wham, both 12-strings, Infinite Sustain, Poly Sustain) runs on, bypassed or not, and every
// [4] blocks its process function (0x172263, through 0x8ea31 and 0x17b118) posts a frame to a pitch analysis task that costs
// about 27% of the DSP (docs/research/sharc/ddr2-speed.md, round 7). It posts when its countdown, word POLY_CNT of its state
// (DM(DM(2, I3)), I3 its member record), is 0, and counts it down otherwise. While the M4 says every Poly-engine block is
// bypassed (src/m4/poly_idle.s, code N_XP + 2 + N_IN + N_ROWS), ENTRY_9C4E sets the countdown to 1 before each call: the
// engine keeps running on its input, so its buffers stay current, and posts again on the first call after the flag clears.
//POLYxc_poly:                                // the code past the outputs' levels: Poly Idle, step 0 or 1
//POLY    R1 = N_ROWS;
//POLY    COMP(R0, R1);
//POLY    IF NE JUMP xc_ret;
//POLY    DM(X_POLY) = R8;
//POLY    JUMP xc_ret;
//POLYENTRY_9C4E:                             // primitive 0x9c4e's process: R0 and I4 only, I4 and MODE1 kept
//POLY    R0 = DM(X_POLY);
//POLY    R0 = PASS R0;
//POLY    IF EQ JUMP ORIG_9C4E;
//POLY    DM(X_PSAVE + 0) = I4;
//POLY    DM(X_PSAVE + 1) = MODE1;
//POLY    BIT CLR MODE1 PEYEN | BDCST9;
//POLY    NOP;
//POLY    I4 = DM(2, I3);
//POLY    R0 = DM(0, I4);
//POLY    I4 = R0;
//POLY    R0 = 1;
//POLY    DM(POLY_CNT, I4) = R0;
//POLY    MODE1 = DM(X_PSAVE + 1);
//POLY    I4 = DM(X_PSAVE + 0);
//POLY    JUMP ORIG_9C4E;
