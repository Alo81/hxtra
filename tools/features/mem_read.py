"""Memory read (test builds only): HX Edit's editor service answers one more command with the bytes of memory at an address,
so tools/hx_memread.py can take a snapshot of the running unit (the SDRAM, the M4's SRAMs, the boot ROM) for an emulator to run
the stock code from (src/m4/mem_read.s). Nothing changes on the HX Stomp itself; never in a web build or a release: a snapshot
holds the firmware and the unit's settings."""

import usb_commands

FLAG = 'HX_MEM_READ'
MENU = False
WEB = False

CMD = usb_commands.by_feature()['mem_read']
REGISTER_ALL_CALL, REGISTER_ALL = 0x28d96adc, 0x28e1661c       # the boot's call of the editor's command registrations
# The firmware functions src/m4/mem_read.s calls, by their first bytes
CALLED = (
    (0x28e165f0, '7b28 0dd8', 'the editor command table setter'),                   # cmp r0, #0x7b; bhi
    (0x28e19204, '0020 7047', 'the no-parameter check'),                            # movs r0, #0; bx lr
    (0x28e157c8, '0228 07d0 054b a3f1 0802', 'the reply writer getter'),
    (0x28e157ec, '0228 07d0 054b a3f1 0c02', 'the reply prefix length getter'),
    (0x28e15810, '0228 07d0 054b a3f1 6402', 'the reply prefix getter'),
    (0x28e15834, '0228 0c4b 4ff0 0002', 'the reply prefix reset'),
    (0x28e15878, '70b5 82b0 8323', "the reply map's head"),
    (0x28e24c00, '5ff8 00f0 bd34 0010', 'the lock'),
    (0x28e24bb0, '5ff8 00f0 d134 0010', 'the unlock'),
)


def apply(p):
    for va, stock, what in CALLED:
        p.expect(va, bytes.fromhex(stock), what)
    m = p.module('src/m4/mem_read.s', inc={'usb.inc': usb_commands.inc('mem_read')})
    p.chain_bl(REGISTER_ALL_CALL, REGISTER_ALL, after=m['mr_register'])
