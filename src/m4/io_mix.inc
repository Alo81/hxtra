@ io_mix.inc - the default: no Output Mixer. tools/features/usb_monitor.py passes its own when HX_IO_MIX is on (tools/features/io_mixer.py). No MIDI Learn either.
.equ IO_MIX, 0
.equ LEARN, 0
.equ PANEL, 0                       @ Panel MIDI (src/m4/panel_midi.s), with MIDI Learn: PM_CC is its pm_cc
.equ PM_CC, 0
