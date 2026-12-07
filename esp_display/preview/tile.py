"""Tile PBM screen shots into one PNG (3x, OLED blue on black): tile.py out.png a.pbm b.pbm ..."""
import struct
import sys
import zlib

SCALE, COLS, PAD = 3, 2, 6
ON, OFF, BG = (120, 200, 255), (0, 0, 0), (40, 40, 40)


def read_pbm(fn):
    t = open(fn).read().split()
    return [int(v) for v in t[3:]]


files = sys.argv[2:]
w, h = 128 * SCALE, 64 * SCALE
rows = (len(files) + COLS - 1) // COLS
TW, TH = COLS * (w + PAD) + PAD, rows * (h + PAD) + PAD
img = [[BG] * TW for _ in range(TH)]
for i, fn in enumerate(files):
    px = read_pbm(fn)
    ox, oy = PAD + (i % COLS) * (w + PAD), PAD + (i // COLS) * (h + PAD)
    for y in range(64):
        for x in range(128):
            c = ON if px[y * 128 + x] else OFF
            for dy in range(SCALE):
                row = img[oy + y * SCALE + dy]
                for dx in range(SCALE):
                    row[ox + x * SCALE + dx] = c
raw = b''.join(b'\0' + bytes(v for p in r for v in p) for r in img)


def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


with open(sys.argv[1], 'wb') as f:
    f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', TW, TH, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
