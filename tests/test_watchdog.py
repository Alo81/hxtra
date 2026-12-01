"""HX_WATCHDOG (tools/features/watchdog.py): the module assembles with and without the test hang, and arms the WWDT with a
reset at its longest timeout."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'features'))


def source():
    return open(os.path.join(ROOT, 'src', 'm4', 'watchdog.s'), encoding='utf-8').read()


def test_it_arms_a_reset_at_the_longest_timeout():
    s = source()
    assert '.equ WWDT, 0x40080000' in s
    assert re.search(r'ldr r0, =0xffffff\s+str r0, \[r1, #4\]', s)          # TC
    assert re.search(r'movs r0, #3\s+str r0, \[r1, #0\]', s)                 # MOD: WDEN | WDRESET


def test_the_feed_is_two_writes_with_interrupts_off():
    s = source()
    feed = s[s.index('wd_feed:'):s.index('wd_done:')]
    assert feed.index('cpsid i') < feed.index('#0xaa') < feed.index('#0x55') < feed.index('msr primask')


def test_the_hooks_are_the_led_tick_and_the_save_job():
    import watchdog
    assert (watchdog.LED_TICK_CALL, watchdog.LED_SLEEP) == (0x28db7f44, 0x28e24c58)
    assert (watchdog.SAVE_JOB_LIT, watchdog.SAVE_JOB) == (0x28e1ef5c, 0x28e1ee69)
    assert watchdog.WEB is False
