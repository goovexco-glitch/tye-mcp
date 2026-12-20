"""PNG tools with the Python standard library only: decode, box-filter resize, encode, and the
placeholder icon writer.

Supported images: 8-bit RGBA (colour type 6) and RGB (colour type 2, read as opaque RGBA),
non-interlaced. Anything else is refused with ValueError.

Usage (run with -I):
  py -3 -I tools/png_tools.py placeholder --size 512 --out assets/icon-512.png
  py -3 -I tools/png_tools.py resize --in assets/icon-512.png --size 400 --out assets/icon-400.png
  py -3 -I tools/png_tools.py info <file.png>

The placeholder is a plain solid hexagon on a transparent square. It carries no ty\\e mark; the
logo replaces it only after release.json owner_go.logo is set.
"""

import argparse
import math
import struct
import sys
import zlib

sys.dont_write_bytecode = True

SIGNATURE = b"\x89PNG\r\n\x1a\n"
PLACEHOLDER_RGB = (0x3B, 0x4A, 0x5C)      # plain slate grey-blue
PLACEHOLDER_RADIUS = 244.0 / 512.0        # circumradius as a share of the side


def _chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def png_size(data):
    """(width, height) from the IHDR chunk; raises ValueError when data is not a PNG."""
    if not data.startswith(SIGNATURE) or len(data) < 33 or data[12:16] != b"IHDR":
        raise ValueError("not a PNG file")
    return struct.unpack(">II", data[16:24])


def read_png(data):
    """Decode a PNG. Returns (width, height, rgba bytearray of width*height*4)."""
    if not data.startswith(SIGNATURE):
        raise ValueError("not a PNG file")
    pos = len(SIGNATURE)
    ihdr = None
    idat = bytearray()
    seen_end = False
    while pos + 8 <= len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        crc = data[pos + 8 + n:pos + 12 + n]
        if len(body) != n or len(crc) != 4:
            raise ValueError("truncated chunk %r" % kind)
        if struct.unpack(">I", crc)[0] != zlib.crc32(kind + body) & 0xFFFFFFFF:
            raise ValueError("CRC error in chunk %r" % kind)
        if kind == b"IHDR":
            ihdr = body
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            seen_end = True
            break
        pos += 12 + n
    if ihdr is None or len(ihdr) != 13 or not seen_end:
        raise ValueError("missing IHDR or IEND")
    w, h, depth, ctype, comp, filt, interlace = struct.unpack(">IIBBBBB", ihdr)
    if depth != 8 or ctype not in (2, 6) or comp != 0 or filt != 0 or interlace != 0:
        raise ValueError("only 8-bit RGB or RGBA, non-interlaced PNG files are supported")
    if w == 0 or h == 0:
        raise ValueError("empty image")
    bpp = 4 if ctype == 6 else 3
    stride = w * bpp
    raw = zlib.decompress(bytes(idat))
    if len(raw) != h * (stride + 1):
        raise ValueError("image data has the wrong length")
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    for y in range(h):
        ft = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif ft != 0:
            raise ValueError("unknown filter type %d" % ft)
        if bpp == 4:
            out[y * w * 4:(y + 1) * w * 4] = line
        else:
            row = out
            base = y * w * 4
            for x in range(w):
                row[base + 4 * x:base + 4 * x + 3] = line[3 * x:3 * x + 3]
                row[base + 4 * x + 3] = 255
        prev = line
    return w, h, out


def write_png(w, h, rgba):
    """Encode RGBA pixels as a PNG (filter Sub on every row, zlib level 9, no extra chunks)."""
    if len(rgba) != w * h * 4:
        raise ValueError("pixel buffer has the wrong length")
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        line = rgba[y * stride:(y + 1) * stride]
        raw.append(1)
        raw += bytes(line[:4])
        raw += bytes((line[i] - line[i - 4]) & 0xFF for i in range(4, stride))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))


def _weights(src, dst):
    """Box filter: for each output index, the list of (source index, coverage) pairs."""
    scale = src / float(dst)
    table = []
    for o in range(dst):
        a, b = o * scale, (o + 1) * scale
        items = []
        i = int(math.floor(a))
        while i < b and i < src:
            cov = min(b, i + 1) - max(a, i)
            if cov > 0:
                items.append((i, cov))
            i += 1
        total = sum(c for _, c in items)
        table.append([(i, c / total) for i, c in items])
    return table


def resize_box(w, h, rgba, nw, nh):
    """Area-average (box filter) resize with premultiplied alpha. Returns a new RGBA bytearray."""
    pre = []
    for p in range(w * h):
        r, g, b, a = rgba[4 * p:4 * p + 4]
        f = a / 255.0
        pre.append((r * f, g * f, b * f, float(a)))
    wx = _weights(w, nw)
    tmp = []
    for y in range(h):
        row = pre[y * w:(y + 1) * w]
        for taps in wx:
            r = g = b = a = 0.0
            for i, c in taps:
                pr, pg, pb, pa = row[i]
                r += pr * c
                g += pg * c
                b += pb * c
                a += pa * c
            tmp.append((r, g, b, a))
    wy = _weights(h, nh)
    out = bytearray(nw * nh * 4)
    for oy, taps in enumerate(wy):
        for x in range(nw):
            r = g = b = a = 0.0
            for i, c in taps:
                pr, pg, pb, pa = tmp[i * nw + x]
                r += pr * c
                g += pg * c
                b += pb * c
                a += pa * c
            k = 4 * (oy * nw + x)
            if a <= 0.0:
                out[k:k + 4] = b"\x00\x00\x00\x00"
                continue
            f = 255.0 / a
            out[k] = min(255, int(r * f + 0.5))
            out[k + 1] = min(255, int(g * f + 0.5))
            out[k + 2] = min(255, int(b * f + 0.5))
            out[k + 3] = min(255, int(a + 0.5))
    return out


def placeholder(size=512):
    """RGBA pixels of the placeholder: a pointy-top solid hexagon, centred, transparent corners.
    Edges are smoothed with exact horizontal coverage over 4 sub-rows per pixel row."""
    cx = cy = size / 2.0
    radius = PLACEHOLDER_RADIUS * size
    half_flat = radius * math.sqrt(3.0) / 2.0
    out = bytearray(size * size * 4)
    sub = 4
    for y in range(size):
        cov = [0.0] * size
        for s in range(sub):
            dy = abs(y + (s + 0.5) / sub - cy)
            if dy <= radius / 2.0:
                half = half_flat
            elif dy <= radius:
                half = (radius - dy) * math.sqrt(3.0)
            else:
                continue
            x0, x1 = cx - half, cx + half
            for x in range(max(0, int(math.floor(x0))), min(size, int(math.ceil(x1)))):
                c = min(x1, x + 1.0) - max(x0, float(x))
                if c > 0:
                    cov[x] += c / sub
        for x in range(size):
            a = int(min(1.0, cov[x]) * 255.0 + 0.5)
            if a:
                k = 4 * (y * size + x)
                out[k:k + 4] = bytes((PLACEHOLDER_RGB[0], PLACEHOLDER_RGB[1], PLACEHOLDER_RGB[2], a))
    return out


def placeholder_png(size=512):
    return write_png(size, size, placeholder(size))


def resized_png(data, size):
    w, h, px = read_png(data)
    return write_png(size, size, resize_box(w, h, px, size, size))


def corners_transparent(w, h, rgba):
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if rgba[4 * (y * w + x) + 3] != 0:
            return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Standard-library PNG tools for the tye-mcp icons.")
    sp = ap.add_subparsers(dest="cmd")
    p = sp.add_parser("placeholder")
    p.add_argument("--size", type=int, default=512)
    p.add_argument("--out", required=True)
    r = sp.add_parser("resize")
    r.add_argument("--in", dest="src", required=True)
    r.add_argument("--size", type=int, required=True)
    r.add_argument("--out", required=True)
    i = sp.add_parser("info")
    i.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "placeholder":
        data = placeholder_png(a.size)
    elif a.cmd == "resize":
        with open(a.src, "rb") as f:
            data = resized_png(f.read(), a.size)
    elif a.cmd == "info":
        with open(a.file, "rb") as f:
            w, h, px = read_png(f.read())
        print("%dx%d RGBA, corners transparent: %s" % (w, h, corners_transparent(w, h, px)))
        return 0
    else:
        ap.print_help()
        return 2
    with open(a.out, "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes)" % (a.out, len(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
