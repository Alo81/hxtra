// io_mix.asm - the Output Mixer (HX_IO_MIX): while Global Settings > Ins/Outs > Mixer is On, each output jack pair (Main, Send,
// phones) plays its own mix of the two buses the paths end in: A, the Main bus (path A's Output on Main L/R; USB 1/2's playback
// is in it too), and B, the Send bus (path B's Output on Send; Send and FX Loop blocks' sends and USB 3/4's playback are in it).
// Each of the six jack channels is a row of four levels, {A L, A R, B L, B R}, linear, in its record at X_ROWS; a row not in use
// is left as the stock writer wrote it. tools/patch_usbmon.py sets the rows from HX_IO_MIX at build time.
// How: the Main writer's (0x2aa8) and the Send writer's (0x2aaa) wrappers keep their 16-sample inputs (X_MAIN, X_SEND); the
// phones' writer (0x2aab), which runs last in a block (sharc/usb-routing.md, "Which writer is which"), notes the phones' level
// (X_PH) and, after its ch 1, rewrites the jack words of each row in use (X_MIX): 32-bit fixed (FIX by 31), stride 2, clipped as
// the stock writers clip. Main's ch 1 is Main L, the Send's ch 0 Send L [verified on unit]; the phones' ch 0 is taken as L
// [hypothesis]. The Volume knob: bus A reaches the writers past Main's Level gains, so A carries Main's level already; B gets
// VOL_T (main_send.asm: Main's level this block) on the Main jacks, nothing on the Send jacks (as stock: the knob is not on the
// Send), and on the phones both get the phones' level, A with Main's taken out (PH / VOL_T, at most 1). A row on the phones is
// used only in a block where the phones' level was found (the Level gain that ran last before a phones writer wrote its input,
// as main_send.asm finds Main's); otherwise the phones stay stock. Every level change ramps over the block.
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

.section dm XM_DM_BASE
X_ON:     .space 1                      // the Mixer setting: 1 On
X_PHOK:   .space 1                      // 1 when this block's phones' level was found
X_PT:     .space 1                      // the phones' level this block (linear)
X_I0:     .space 1
X_SAVE:   .space 16
X_A:      .space 32                     // bus A this block: the Main writer's input, ch 0 (Main R) then ch 1 (Main L)
X_B:      .space 32                     // bus B: the Send writer's input, ch 0 (Send L) then ch 1 (Send R)
// a row, 10 words: the DM word holding its jack pair's buffer, its word in a frame (the channel), 1 when in use, its kind
// (0 Main, 1 Send, 2 phones), its last A and B factors (the ramp), its four levels {A L, A R, B L, B R}
X_ROWS:
XM_ROWS
X_ROWS_END:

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
    R0 = DM(X_ON);                      // I0 the instance; S_I1 its input
    R0 = PASS R0;
    IF EQ RTS;
    CALL X_SAVE_REGS;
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
    JUMP X_LOAD_REGS;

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
    // the row's factors: F2 for A, F3 for B (Main: 1, VOL_T; Send: 1, 1; phones: min(PT / VOL_T, 1), PT)
    R2 = UNITY;
    R3 = UNITY;
    R0 = DM(3, I5);
    R0 = PASS R0;
    IF NE JUMP x_notmain;
    F3 = DM(VOL_T);
    JUMP x_factors;
x_notmain:
    R1 = 1;
    COMP(R0, R1);
    IF EQ JUMP x_factors;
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
    I0 = X_A;                           // A R at +0, A L +16, B L +32, B R +48
    LCNTR = 16, DO x_l UNTIL LCE;
      F2 = F2 + F6;
      F3 = F3 + F7;
      F0 = DM(16, I0);
      F1 = DM(6, I5);
      F0 = F0 * F1;                     // A L
      F1 = DM(32, I0);
      F4 = DM(8, I5);
      F1 = F1 * F4;                     // B L
      F4 = DM(48, I0);
      F5 = DM(9, I5);
      F4 = F4 * F5;
      F1 = F1 + F4;                     // + B R
      F1 = F1 * F3;
      F4 = DM(I0, M4);
      F5 = DM(7, I5);
      F4 = F4 * F5;                     // A R
      F0 = F0 + F4;
      F0 = F0 * F2;
      F0 = F0 + F1;
      F0 = CLIP F0 BY F8;
      R0 = FIX F0 BY R9;
x_l:  DM(I1, M5) = R0;
x_next:
    R0 = I5;
    R1 = 10;
    R0 = R0 + R1;
    I5 = R0;
    R1 = X_ROWS_END;
    COMP(R0, R1);
    IF LT JUMP x_rowloop;
    I0 = DM(X_I0);
    RTS;

// the control function, at XM_CTRL_BASE in DDR2 right after usb_monitor.asm's (tools/block3.py ctrl_place)
.section pm XM_CTRL_BASE
X_CTRL:                                 // the Level gain's control function (pid R4, the value at R8): Mixer's bit off the code
    R2 = GAIN_PID;
    COMP(R4, R2);
    IF NE JUMP CTRL_80;
    I4 = R8;
    R0 = DM(0, I4);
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
