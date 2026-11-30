"""preset.py list | current | load N: the current setlist's presets, the current one, or load preset N (0-based, as
selecting it on the unit; N may be the current preset, which reloads it). Over the editor channel (tools/hx_ctl.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import hx_ctl  # noqa: E402

if __name__ == '__main__':
    a = sys.argv[1:] or ['current']
    c = hx_ctl.HxCtl(timeout=5.0)
    try:
        if a[0] == 'list':
            for k, n in enumerate(hx_ctl.preset_names(c.preset_list())):
                print(k, n)
        elif a[0] == 'current':
            print(c.current())
        elif a[0] == 'load':
            print(c.select(int(a[1])))
        else:
            sys.exit(__doc__)
    finally:
        c.close()
