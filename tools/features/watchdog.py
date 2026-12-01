"""Watchdog (HX_WATCHDOG): a test image's way back from a hang without a hand on the power. The LPC4350's windowed watchdog,
which the stock firmware never uses, is armed on the LED task's first tick at its longest timeout (0xffffff WDCLK ticks of the
12 MHz IRC / 4, about 5.6 s) with a reset on expiry, and fed from that tick every 256 ms while the settings save job (the work
queue's task, every ~3 s) has run within the last 45 s (120 s after boot, before its first run). A stuck LED task resets the
unit in about 6 s, a stuck work queue in about 50 s; the reset is a core reset, which boots the installed (stock) firmware,
as a power-cycle does. The stock restart (0x28d92a9c: RGU_RESET_CTRL0 = 1, CORE_RST) resets the watchdog too, so update mode,
the RAM loader and Line 6 Updater all run without it. For test images only (not on the web page): a long job on the work queue
(a backup restore, a big IR import) could outlast the 45 s. HX_WATCHDOG_TEST=1 makes the save job hang on its third run, to
see the reset happen."""
import os

FLAG = 'HX_WATCHDOG'
WEB = False
ORDER = 40
LED_TICK_CALL, LED_SLEEP = 0x28db7f44, 0x28e24c58               # the LED task's 1 ms sleep (breathing_line.py)
SAVE_JOB_LIT, SAVE_JOB = 0x28e1ef5c, 0x28e1ee69                 # the settings save job's pointer, posted every 300 ticks


def apply(p):
    test = int(bool(os.environ.get('HX_WATCHDOG_TEST')))
    m = p.module('src/m4/watchdog.s', {'watchdog.inc': f'.equ WD_TEST, {test}\n'})
    p.chain_bl(LED_TICK_CALL, LED_SLEEP, after=m['wd_tick'])
    p.chain_ptr(SAVE_JOB_LIT, SAVE_JOB, after=m['wd_beat'])
