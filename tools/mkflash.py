"""Builds a 2 MB flash image for the emulator: real bootloader + firmware image + settings area. Output contains secrets; build/ is gitignored."""
import pathlib, sys
R = pathlib.Path(__file__).resolve().parent.parent
img = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else R/'stock/stock.bin').read_bytes(); out = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else R/'build/flash.bin')
f = bytearray(b'\xff' * 0x200000)
for off, data in ((0, (R/'backup/flash-000000-boot.bin').read_bytes()), (0x8000, img), (0x100000, img), (0x1F8000, (R/'backup/flash-1f0000-nv.bin').read_bytes()[0x8000:0x10000])): f[off:off+len(data)] = data
out.write_bytes(f); out.chmod(0o600); print(out, len(f))
