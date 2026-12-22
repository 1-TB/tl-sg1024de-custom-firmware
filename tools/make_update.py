"""Update format of the loader (src/update.h): which 4 KB blocks to send to turn one image into another."""
import struct, zlib
SLOTS, STASH, MANIFEST, LAST_BLOCK, KEY, MAGIC = 23, 0xDC000, 0xF3000, 0xDB, 0xF6E00, 0x55504431
block = lambda d, b: bytes(d[b * 4096:(b + 1) * 4096])
def crc_list(d): return [zlib.crc32(block(d, b)[0 if b else 16:]) for b in range(LAST_BLOCK + 1)]
def make(new, running_crcs):
    """slots to upload {slot: 4096 bytes}; the last one is the manifest"""
    assert zlib.crc32(new[16:0xF7000]) == struct.unpack_from('>I', new)[0], 'image CRC is wrong'
    assert set(new[STASH:MANIFEST + 4096]) == {255}, 'the update area of the new image must be blank'
    slots, entries = {}, b''
    for b, (old, now) in enumerate(zip(running_crcs, crc_list(new))):
        if old == now: continue
        data = block(new, b); assert bytes(new[KEY:KEY + 32]) not in data, 'this block contains the API key'
        if set(data) == {255}: entries += struct.pack('>BBHI', b, 0xFF, 0, 0); continue
        if len(slots) == SLOTS: raise ValueError(f'more than {SLOTS} blocks changed; split the update into steps')
        entries += struct.pack('>BBHI', b, len(slots), 0, zlib.crc32(data)); slots[len(slots)] = data
    if not entries: return {}
    body = struct.pack('>II', len(entries) // 8, struct.unpack_from('>I', new)[0]) + entries
    slots[SLOTS] = (struct.pack('>II', MAGIC, zlib.crc32(body)) + body).ljust(4096, b'\xff'); return slots
