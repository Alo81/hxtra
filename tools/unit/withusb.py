"""withusb.py SCRIPT ARGS...: run a tools/ script with pyusb's libusb1 backend taken from the libusb-package wheel (pip install
libusb-package): on Windows pyusb often finds no libusb on its own. Not needed where libusb is installed (macOS: brew)."""
import runpy, sys, functools
import libusb_package, usb.backend.libusb1 as b
b.get_backend = functools.partial(b.get_backend, find_library=libusb_package.find_library)
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.path.insert(0, __import__('os').path.dirname(script))
runpy.run_path(script, run_name='__main__')
