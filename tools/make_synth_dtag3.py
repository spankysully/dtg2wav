# dtg2wav - synthetic DTAG-3 writer for self-tests
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""Write a synthetic 'DTAG 3.0' .dtg that follows FORMAT_DTAG3.md.

This is the inverse of src/dtg2wav/dtag3.py, so it can only show that the
decoder is self-consistent with *our reading* of d3read.exe - it is NOT a
substitute for a real tag file.
"""
import struct
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/tools/", 1)[0] + "/src")
from dtg2wav.dtag3 import crc_ccitt, crc_file_header, crc_payload  # noqa: E402


class Bits:
    def __init__(self):
        self.v, self.n = 0, 0

    def put(self, val, nb):
        self.v = (self.v << nb) | (int(val) & ((1 << nb) - 1))
        self.n += nb

    def bytes(self):
        pad = (-self.n) % 16          # pad to whole 16-bit words
        v = self.v << pad
        return v.to_bytes((self.n + pad) // 8, "big")


def _rice_idx(d):
    return 2 * d - 1 if d > 0 else -2 * d


def _enc_block(bs, d, raw, code, force_short):
    n = len(d)
    idx = [_rice_idx(int(x)) for x in d]
    if force_short:
        bs.put(0, 1); bs.put(0, 4); bs.put(n - 1, 5)
    if max(idx) <= 36:
        rice = sum((i >> code) + 1 + code for i in idx)
    else:
        rice = None
    mx = max(abs(int(x)) for x in d)
    nb = max(1, int(mx).bit_length() + 1)
    if rice is not None and rice <= nb * n:
        bs.put(1, 1)
        for i in idx:
            for _ in range(i >> code):
                bs.put(1, 1)
            bs.put(0, 1)
            bs.put(i & ((1 << code) - 1), code)
        return
    if nb >= 16 or (nb == 1 and not force_short):
        if nb == 1:
            nb = 2
        else:                                 # raw block, no integration
            bs.put(0, 1); bs.put(15 if not force_short else 15, 4)
            for x in raw:
                bs.put(int(x), 16)
            return
    bs.put(0, 1); bs.put(nb - 1, 4)
    for x in d:
        bs.put(int(x), nb)


def encode_chunk(x, blklen=20, code=2, n0=2):
    """x: int array (nch, nsamp+1), x[:,0] = overlap sample."""
    nch, total = x.shape
    bs = Bits()
    bs.put((1 << nch) - 1, 4)
    bs.put(n0 - 2, 4)
    for c in range(nch):
        for i in range(n0):
            bs.put(int(x[c, i]), 16)
    k = n0
    while k < total:
        n = min(blklen, total - k)
        short = n != blklen
        for c in range(nch):
            seg = x[c, k:k + n].astype(np.int64)
            d = seg - x[c, k - 1:k + n - 1].astype(np.int64)
            _enc_block(bs, d, seg, code, short)
        k += n
    return bs.bytes()


def chunk(cid, payload, nsamp, t_s, t_us):
    h = struct.pack(">HHHHII", 0xA952, cid, len(payload), nsamp, t_s, t_us)
    h += struct.pack(">H", crc_ccitt(h))
    return h + payload + struct.pack(">I", crc_payload(payload) if payload else 0)


def file_bytes(stream, blklen=4096, chipno=1, t0=1500000000, corrupt_block=None):
    pay = blklen - 22
    nblk = -(-len(stream) // pay)
    stream = stream + b"\xff" * (nblk * pay - len(stream))
    hdr = b"DTAG 3.0" + bytes(12) + struct.pack(">5H", 0x0123, 0x4567, 0x89ab, 0xcdef, 0x0001)
    hdr += bytes([chipno]) + struct.pack(">H", 0) + bytes([chipno]) + struct.pack(">H", nblk - 1)
    hdr += struct.pack(">I", nblk)
    hdr += struct.pack(">H", crc_file_header(hdr))
    out = [hdr]
    for b in range(nblk):
        bh = struct.pack(">H", 0x5ABC) + bytes(4) + bytes([0]) + blklen.to_bytes(3, "big")
        bh += struct.pack(">HBBHI", 0, 0, chipno, b, t0 + b)
        bh += struct.pack(">H", crc_ccitt(bh))
        body = stream[b * pay:(b + 1) * pay]
        if b == corrupt_block:
            bh = bh[:20] + bytes([bh[20] ^ 0xFF, bh[21]])
        out.append(bh + body)
    out.append(b"\xaa\xaa")
    return b"".join(out)


# same layout as a real DTAG-3 (d3_v12 firmware): wav cfg -> CODEC = X3 cfg id
XML = ('<CFG ID="2" FTYPE="X3"><SRC ID="5"/><BLKLEN>20</BLKLEN><NCHS>2</NCHS><CODE>2</CODE>'
       '<FILTER>1</FILTER><NBITS>16</NBITS></CFG>\n'
       '<CFG ID="1" FTYPE="wav" CODEC="2"><SRC ID="2"/><FS>96000</FS><NBITS>16</NBITS>'
       '<NCHS>2</NCHS><SUFFIX>wav</SUFFIX></CFG>\n'
       '<CFG ID="4" FTYPE="wav"><SRC ID="3"/><FS>20000</FS><NBITS>16</NBITS><NCHS>8</NCHS>'
       '<SUFFIX>swv</SUFFIX><EXP>-3</EXP></CFG>\n')


def make(path, nchunks=60, nsamp=1000, seed=1, corrupt_block=None, corrupt_payload=None):
    rng = np.random.default_rng(seed)
    n = nchunks * nsamp
    t = np.arange(n) / 96000.0
    a = (3000 * np.sin(2 * np.pi * 440 * t) + rng.normal(0, 3, n)).astype(np.int64)
    b = (rng.normal(0, 2, n)).astype(np.int64)
    b[n // 3:n // 3 + 500] += (25000 * np.sin(np.arange(500) / 3)).astype(np.int64)  # loud click
    b[n // 2] = 32767; b[n // 2 + 1] = -32768                                         # full-scale jump
    x = np.clip(np.vstack([a, b]), -32768, 32767)
    xs = XML.encode("ascii")
    s = chunk(0, xs[:100], 0, 0, 0) + chunk(0, xs[100:], 0, 0, 0)
    prev = np.zeros((2, 1), np.int64)
    for i in range(nchunks):
        seg = np.hstack([prev, x[:, i * nsamp:(i + 1) * nsamp]])
        s += chunk(1, encode_chunk(seg), nsamp, 1500000000 + i // 96, (i % 96) * 10416)
        if i % 10 == 0:   # 20 Hz sensor chunks, 1 sample x 8 channels, 50 ms apart
            s += chunk(4, struct.pack(">8h", *range(i, i + 8)), 1, 1500000000 + i // 200, (i // 10) * 50000 % 1000000)
        prev = seg[:, -1:]
    with open(path, "wb") as f:
        b = bytearray(file_bytes(s, corrupt_block=corrupt_block))
        if corrupt_payload is not None:
            b[corrupt_payload] ^= 0x01
        f.write(bytes(b))
    return x


if __name__ == "__main__":
    make(sys.argv[1])
