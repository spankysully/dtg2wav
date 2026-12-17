# dtg2wav - open-source decoder for DTAG ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""DTAG-3 ('DTAG 3.0') container + X3 decoder, compatible with d3read.exe v1.1.

Worked out from a static analysis of the St Andrews d3read.exe v1.1 (Mark Johnson,
2011-2013) and checked bit-for-bit against its output on a real DTAG-3 recording
(Videsen et al. 2017, Dryad doi:10.5061/dryad.m8j17, chip mn238b002.dtg).
See FORMAT_DTAG3.md.

By default the decoder copies d3read's behaviour exactly, quirks included:
chunks with a bad data CRC are still decoded, blocks with a bad header are still
read, undecodable X3 chunks become zeros, time gaps are zero-filled (TIMECHK),
and the WAV header is written the way d3read writes it.
"""
import math
import os
import re
import struct
from fractions import Fraction

import numpy as np

try:  # same optional speed-up the DTAG-2 path uses
    from numba import njit
except Exception:  # pragma: no cover
    def njit(*a, **k):
        def wrap(f):
            return f
        return wrap if not (a and callable(a[0])) else a[0]

MAGIC = b"DTAG 3.0"
FILE_HDR_LEN = 42
BLK_HDR_LEN = 22
BLK_MAGIC = 0x5ABC
BLK_DEFAULT_LEN = 0x42000          # d3read's default when no good block header was seen yet
CH_HDR_LEN = 18
CH_MAGIC = 0xA952
CH_MAX_BYTES = 4999                # d3read rejects longer chunks
X3_MAX_OUT_BYTES = 20000           # d3read: "X3: too many samples in chunk for output buffer"
WAV_SPLIT_SAMPLES = 0x7FFF7C90     # d3read starts '<base>.<suffix>x' after this many samples
TERMINATOR = b"\xAA\xAA"

# d3read's Rice table (@0x4078c0): idx -> 0, 1, -1, 2, -2, ... 18, -18, then whatever
# follows it in .data (0, 0, 0, 7 pointers, 0, 6 pointers). Index 56 onwards overlaps
# a run-time buffer (the data directory string), so we stop there.
RICE_TAB = np.array([0] + [(i + 1) >> 1 if i & 1 else -(i >> 1) for i in range(1, 37)] +
                    [0, 0, 0, 4229600, 4229603, 4229609, 4229614, 4229621, 4229628, 4229635,
                     0, 4229984, 4229991, 4229996, 4230001, 4230008, 4230014, 0, 0],
                    dtype=np.int64)


# ----------------------------------------------------------------- CRCs
def _tab(poly, reflected):
    t = []
    for i in range(256):
        if reflected:
            c = i
            for _ in range(8):
                c = (c >> 1) ^ poly if c & 1 else c >> 1
        else:
            c = i << 8
            for _ in range(8):
                c = ((c << 1) ^ poly) if c & 0x8000 else c << 1
        t.append(c & 0xFFFF)
    return t


_T_REFL = _tab(0x8408, True)    # d3read table @0x407400 (0x0000,0x1189,0x2312...)
_T_NORM = _tab(0x1021, False)   # d3read table @0x407000 (0x0000,0x1021,0x2042...)
_T_NORM_NP = np.array(_T_NORM, dtype=np.int64)


def crc_file_header(b):
    """crc16b(): CRC-16/MCRF4XX (reflected 0x1021, init FFFF) - file header."""
    c = 0xFFFF
    for x in b:
        c = (c >> 8) ^ _T_REFL[(c ^ x) & 0xFF]
    return c & 0xFFFF


def crc_ccitt(b):
    """crc16byte1(): CRC-16/CCITT-FALSE (0x1021, init FFFF) - block + chunk headers."""
    c = 0xFFFF
    for x in b:
        c = ((c << 8) & 0xFFFF) ^ _T_NORM[((c >> 8) ^ x) & 0xFF]
    return c


@njit(cache=True)
def _crc2(buf, p0, n, tab):
    a = 0xFFFF
    b = 0xFFFF
    for i in range(n >> 1):
        a = ((a << 8) & 0xFFFF) ^ tab[((a >> 8) ^ buf[p0 + 2 * i]) & 0xFF]
        b = ((b << 8) & 0xFFFF) ^ tab[((b >> 8) ^ buf[p0 + 2 * i + 1]) & 0xFF]
    return (a << 16) | b


def crc_payload(b):
    """crc16byte2(): two interleaved CCITT-FALSE CRCs (even bytes, odd bytes).

    Returns (crc_even << 16) | crc_odd; only floor(len/2) byte pairs are used.
    """
    a = np.frombuffer(bytes(b), np.uint8)
    return int(_crc2(a, 0, len(a), _T_NORM_NP))


# ----------------------------------------------------------- container
def is_dtag3(path):
    with open(path, "rb") as f:
        return f.read(8) == MAGIC


def parse_file_header(h):
    if len(h) < FILE_HDR_LEN:
        raise ValueError("short DTAG-3 file header")
    if h[:8] != MAGIC:
        raise ValueError("not a DTAG 3.0 file: %r" % h[:8])
    crc_ok = crc_file_header(h[:40]) == struct.unpack(">H", h[40:42])[0]
    return {
        "version": h[:8].decode("ascii"),
        "unknown8": struct.unpack(">H", h[8:10])[0],
        "unknown10": struct.unpack(">I", h[10:14])[0],
        "unknown14": struct.unpack(">H", h[14:16])[0],
        "unknown16": struct.unpack(">I", h[16:20])[0],
        "devid": "%04x,%04x,%04x,%04x,%04x" % struct.unpack(">5H", h[20:30]),
        "start_chip": h[30], "start_block": struct.unpack(">H", h[31:33])[0],
        "end_chip": h[33], "end_block": struct.unpack(">H", h[34:36])[0],
        "nblocks": struct.unpack(">I", h[36:40])[0],
        "crc_ok": crc_ok,
    }


def parse_block_header(b):
    """Return (status, dict). status: 'ok', 'erased' (FF FF), 'magic', 'crc'."""
    magic = (int(b[0]) << 8) | int(b[1])
    if magic == 0xFFFF:
        return "erased", None
    if magic != BLK_MAGIC:
        return "magic", None
    if crc_ccitt(bytes(b[:20])) != ((int(b[20]) << 8) | int(b[21])):
        return "crc", None
    return "ok", {
        "unknown2": bytes(b[2:6]).hex(), "flags6": int(b[6]),
        "length": (int(b[7]) << 16) | (int(b[8]) << 8) | int(b[9]),
        "unknown10": (int(b[10]) << 8) | int(b[11]), "unknown12": int(b[12]),
        "chip": int(b[13]), "block": (int(b[14]) << 8) | int(b[15]),
        "rtc": struct.unpack(">I", bytes(b[16:20]))[0],   # unix seconds (UTC)
    }


class Chip3:
    """De-blocked DTAG-3 file: header dict, chunk stream, per-block info."""

    def __init__(self, header, stream, blocks, bad_blocks, terminator_ok, last_block_start):
        self.header = header
        self.stream = stream            # np.uint8
        self.blocks = blocks            # list of (stream_offset, header dict or None)
        self.bad_blocks = bad_blocks    # list of (file offset, reason)
        self.terminator_ok = terminator_ok
        self.last_block_start = last_block_start   # stream offset of the last block


def read_chip3(path):
    """Concatenate block payloads like d3read's fileread()/get_BH().

    A block whose header has a bad magic or CRC is NOT dropped: d3read prints
    "block flush disabled - attempting to read block with bad header" and reads
    it with the length of the last good header. 'FF FF' ends the data.
    """
    data = np.fromfile(path, dtype=np.uint8)
    hdr = parse_file_header(data[:FILE_HDR_LEN].tobytes())
    end = len(data)
    term_ok = data[-2:].tobytes() == TERMINATOR
    if term_ok:
        end -= 2
    pos = FILE_HDR_LEN
    pieces, blocks, bad = [], [], []
    blen = BLK_DEFAULT_LEN
    sofs = 0
    while pos + BLK_HDR_LEN <= end:
        status, bh = parse_block_header(data[pos:pos + BLK_HDR_LEN])
        if status == "erased":
            break
        if status == "ok":
            if bh["length"] > BLK_HDR_LEN:
                blen = bh["length"]
        else:
            bad.append((int(pos), status))
        payload = data[pos + BLK_HDR_LEN:min(pos + blen, end)]
        blocks.append((sofs, bh))
        pieces.append(payload)
        sofs += len(payload)
        pos += blen
    stream = np.concatenate(pieces) if pieces else np.zeros(0, np.uint8)
    last = blocks[-1][0] if blocks else 0
    return Chip3(hdr, stream, blocks, bad, term_ok, last)


def _bitdiff(a, b):
    return bin((a ^ b) & 0xFFFF).count("1")


def parse_chunk_header(s, pos):
    """get_CH(): sync with <= 2 wrong bits is repaired before the CRC check."""
    if pos + CH_HDR_LEN > len(s):
        return None
    h = bytearray(s[pos:pos + CH_HDR_LEN].tobytes())
    magic, cid, nb, ns, ts, tus, hc = struct.unpack(">HHHHIIH", bytes(h))
    repaired = False
    if magic != CH_MAGIC and _bitdiff(magic, CH_MAGIC) <= 2:
        h[0], h[1] = 0xA9, 0x52
        repaired = True
    ok_magic = magic == CH_MAGIC or repaired
    return {"magic": magic, "id": cid, "nbytes": nb, "nsamples": ns,
            "t_s": ts, "t_us": tus, "hdr_crc": hc, "repaired": repaired,
            "hdr_ok": ok_magic and crc_ccitt(bytes(h[:16])) == hc}


def _find(s, byte, start):
    idx = np.flatnonzero(s[start:] == byte)
    return int(start + idx[0]) if len(idx) else -1


def iter_chunks(stream, last_block_start=None):
    """Yield (offset, header, payload bytes or None, status) like get_chunk().

    status: 'ok' or 'data_crc' (payload present - d3read still passes such
    chunks on to the decoder), 'hdr' or 'trunc' (no payload).
    """
    n = len(stream)
    if last_block_start is None:
        last_block_start = n
    pos = 0
    while pos + CH_HDR_LEN <= n:
        if stream[pos:pos + 4].tobytes() == b"\xff" * 4:
            return                                            # erased tail
        h = parse_chunk_header(stream, pos)
        if not (h["hdr_ok"] and h["nbytes"] <= CH_MAX_BYTES):
            # lookfornextCH(): search forward for 0xA9 + valid header
            j = pos + 1
            while True:
                j = _find(stream, 0xA9, j)
                if j < 0 or j + CH_HDR_LEN > n:
                    yield pos, h, None, "hdr"
                    return
                hh = parse_chunk_header(stream, j)
                if hh["hdr_ok"] and hh["nbytes"] <= CH_MAX_BYTES:
                    break
                j += 1
            yield pos, h, None, "hdr"
            pos = j
            continue
        p0 = pos + CH_HDR_LEN
        p1 = p0 + h["nbytes"]
        if p1 + 4 > n:
            yield pos, h, None, "trunc"
            return
        dcrc = (int(stream[p1]) << 24) | (int(stream[p1 + 1]) << 16) | (int(stream[p1 + 2]) << 8) | int(stream[p1 + 3])
        ok = h["nbytes"] == 0 or int(_crc2(stream, p0, h["nbytes"], _T_NORM_NP)) == dcrc
        if not ok and dcrc == 0xFFFFFFFF and pos >= last_block_start:
            return                                            # d3read: end of data
        yield pos, h, stream[p0:p1].tobytes(), ("ok" if ok else "data_crc")
        pos = p1 + 4


# ------------------------------------------------------------- config
_CFG_RE = re.compile(r"<CFG\b([^>]*?)(/>|>(.*?)</CFG\s*>)", re.S)
_ATTR_RE = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
_CHILD_RE = re.compile(r"<(\w+)\b([^>]*?)(?:/>|>(.*?)</\1\s*>)", re.S)


def parse_config_xml(text):
    """Return {cfg_id: {"attrs": {...}, "params": {TAG: text}, "src": id}}."""
    cfgs = {}
    for m in _CFG_RE.finditer(text):
        attrs = dict(_ATTR_RE.findall(m.group(1)))
        if "ID" not in attrs:
            continue
        params, src = {}, None
        for c in _CHILD_RE.finditer(m.group(3) or ""):
            tag, cattrs, body = c.group(1), dict(_ATTR_RE.findall(c.group(2))), (c.group(3) or "").strip()
            if tag == "SRC" and "ID" in cattrs:
                src = int(cattrs["ID"])
            params.setdefault(tag, body)
        cfg = cfgs.setdefault(int(attrs["ID"]), {"attrs": {}, "params": {}, "src": None})
        cfg["attrs"].update(attrs)
        cfg["params"].update(params)
        if src is not None:
            cfg["src"] = src
    return cfgs


def _int(v, default=None):
    if v is None:
        return default
    m = re.search(r"-?\d+", str(v))
    return int(m.group()) if m else default


def x3_params(cfgs, cid):
    """X3 settings for a wav cfg: its CODEC attribute names the X3 cfg."""
    own = cfgs[cid]["params"]
    codec = _int(cfgs[cid]["attrs"].get("CODEC"))
    p = dict(cfgs[codec]["params"]) if codec in cfgs else {}
    for a, b in own.items():
        p.setdefault(a, b)
    f = str(p.get("FILTER", "1")).strip().lower()
    filt = 2 if f in ("2", "diff2", "ddiff") else (0 if f in ("0", "none") else 1)
    return {"blklen": _int(p.get("BLKLEN"), 20), "nchs": _int(p.get("NCHS"), 1),
            "code": _int(p.get("CODE"), 2), "filter": filt, "nbits": _int(p.get("NBITS"), 16)}


def wav_params(cfg):
    """WAV_set(): FS, NBITS, NCHS, SUFFIX, EXP, TIMECHK (default 1)."""
    p = cfg["params"]
    return {"fs_hdr": _int(p.get("FS"), 120000), "exp": _int(p.get("EXP"), 0),   # WAV_open() defaults
            "nbits": _int(p.get("NBITS"), 16), "nchs": _int(p.get("NCHS"), 1),
            "suffix": (p.get("SUFFIX") or "wav").strip(), "timechk": _int(p.get("TIMECHK"), 1)}


# ------------------------------------------------ x87 (64-bit mantissa) maths
def _ext(x):
    """Round a Fraction to the x87 80-bit format (64-bit mantissa, nearest-even)."""
    if x == 0:
        return Fraction(0)
    s = -1 if x < 0 else 1
    x = abs(x)
    k = 63 - (x.numerator.bit_length() - x.denominator.bit_length())
    y = x * (Fraction(2) ** k)
    while y >= 2 ** 64:
        k -= 1
        y /= 2
    while y < 2 ** 63:
        k += 1
        y *= 2
    q, r = divmod(y.numerator, y.denominator)
    rem2 = 2 * r
    if rem2 > y.denominator or (rem2 == y.denominator and q & 1):
        q += 1
    return s * Fraction(q) / (Fraction(2) ** k)


def _trunc(x):
    return int(x)  # Fraction -> int truncates toward zero (fistp with RC=11)


_C_1E6 = Fraction(1e-06)      # the doubles d3read uses (@0x4090e8, 0x408f40)
_C_005 = Fraction(0.005)


class _TimeCheck:
    """save_report(): zero-fill gaps between chunk time stamps (TIMECHK=1)."""

    def __init__(self, fs_hdr, exp):
        self.fs = Fraction(float(_ext(Fraction(fs_hdr) * Fraction(math.pow(10.0, exp)))))
        self.tol = max(_trunc(_ext(self.fs * _C_005)), 2)   # WAV_set(): at least 2 samples
        self.k_us = _ext(self.fs * _C_1E6)
        self.cnt = 0
        self.ref = (0, 0)
        self.prev_ns = 0
        self._cache = {}

    def _diff(self, t_s, t_us):
        ds = (t_s - self.ref[0]) & 0xFFFFFFFF
        ds = ds - (1 << 32) if ds & 0x80000000 else ds
        dus = (t_us - self.ref[1]) & 0xFFFFFFFF
        dus = dus - (1 << 32) if dus & 0x80000000 else dus
        a = _trunc(_ext(ds * self.fs))
        b = self._cache.get(dus)
        if b is None:
            b = self._cache[dus] = _trunc(_ext(_ext(dus * self.k_us) + Fraction(1, 2)))
        return a + b

    def before_write(self, t_s, t_us, nsamples):
        """Return how many zero frames to write before this chunk."""
        fill = 0
        if self.cnt != 0:
            diff = self._diff(t_s, t_us) - self.prev_ns
            if abs(diff) > self.tol:
                if 0 < diff <= 19999:
                    fill = diff
                    self.cnt = diff
                else:
                    self.cnt = 0
        self.ref = (t_s, t_us)
        self.prev_ns = nsamples
        self.cnt += nsamples
        return fill


class D3WavWriter:
    """wavopen()/WAV_write()/wavclose() as d3read does them.

    * fmt rate = the FS parameter as given (EXP is not applied), e.g. 20000 for
      the 20 Hz sensor file.
    * RIFF size = ((NBITS * nsamples_total) mod 2^32 >> 3) + 36 and data size =
      2 * nsamples_total, both 32-bit (nsamples_total = frames x channels); the
      RIFF field wraps for files > 512 MB, exactly like d3read.
    * after 0x7FFF7C90 samples the file is closed and '<base>.<suffix>x' started.
    """

    def __init__(self, base, wp):
        self.base = base
        self.wp = wp
        self.nbytes = 3 if wp["nbits"] == 24 else 2
        self.f = None
        self.split = False
        self.total = 0
        self.paths = []

    def _open(self):
        path = "%s.%s%s" % (self.base, self.wp["suffix"], "x" if self.split else "")
        self.f = open(path, "wb")
        self.paths.append(path)
        nch, fs, nb = self.wp["nchs"], self.wp["fs_hdr"], self.wp["nbits"]
        self.f.write(b"RIFF" + b"\0\0\0\0" + b"WAVE" + b"fmt " + struct.pack("<I", 16) +
                     struct.pack("<HHIIHH", 1, nch, fs & 0xFFFFFFFF, (fs * nch * nb // 8) & 0xFFFFFFFF,
                                 (nch * nb // 8) & 0xFFFF, nb) + b"data" + b"\0\0\0\0")
        self.total = 0

    def _close(self):
        if self.f is None:
            return
        self.f.seek(4)
        self.f.write(struct.pack("<I", ((((self.wp["nbits"] * self.total) & 0xFFFFFFFF) >> 3) + 36) & 0xFFFFFFFF))
        self.f.seek(40)
        self.f.write(struct.pack("<I", (2 * self.total) & 0xFFFFFFFF))
        self.f.close()
        self.f = None

    def write_samples(self, x):
        """x: int array (frames, nch) of already-wrapped samples."""
        x = np.asarray(x)
        if self.f is not None and self.total > WAV_SPLIT_SAMPLES:
            self._close()
            self.split = True
        if self.f is None:
            self._open()
        if self.nbytes == 2:
            self.f.write(np.ascontiguousarray(x, dtype="<i2").tobytes())
        else:
            v = np.ascontiguousarray(x, dtype="<i4").view(np.uint8).reshape(-1, 4)[:, :3]
            self.f.write(v.tobytes())
        self.total += x.size

    def write_raw_be(self, payload):
        """Uncompressed chunk: big-endian words -> little-endian (byteswap2/3)."""
        if self.f is not None and self.total > WAV_SPLIT_SAMPLES:
            self._close()
            self.split = True
        if self.f is None:
            self._open()
        if self.nbytes == 2:
            w = len(payload) // 2
            self.f.write(np.frombuffer(payload[:2 * w], ">u2").astype("<u2").tobytes())
            self.total += w
        else:
            w = len(payload) // 3
            self.f.write(np.frombuffer(payload[:3 * w], np.uint8).reshape(-1, 3)[:, ::-1].tobytes())
            self.total += w

    def write_zeros(self, frames):
        if self.f is None:
            self._open()
        self.f.write(bytes(frames * self.wp["nchs"] * self.nbytes))
        self.total += frames * self.wp["nchs"]

    def close(self):
        self._close()

# ------------------------------------------------------------- X3 codec
@njit(cache=True)
def _get(buf, st, nb):
    """Read nb bits MSB-first. st = [bitpos, endbit, err]."""
    v = 0
    for _ in range(nb):
        p = st[0]
        if p >= st[1]:
            st[2] = 1
            return 0
        v = (v << 1) | ((buf[p >> 3] >> (7 - (p & 7))) & 1)
        st[0] = p + 1
    return v


@njit(cache=True)
def _blkdecode(buf, st, w, k, n, code, filt, rawbits):
    """x3blkdecode(): one block into w[k:k+n]; returns samples decoded or 0."""
    nbits = 0
    integ = True
    if _get(buf, st, 1) == 0:
        nb = _get(buf, st, 4)
        if nb > 0:
            nbits = nb + 1
        else:
            n = _get(buf, st, 5) + 1          # short (usually last) block
            if _get(buf, st, 1) == 0:
                nbits = _get(buf, st, 4) + 1
    if k + n > w.shape[0]:
        return 0
    if nbits == 0:                          # Rice: unary 1s, '0', code suffix bits
        for i in range(n):
            q = 0
            while _get(buf, st, 1) == 1:
                q += 1
                if q > 64:
                    return 0
            idx = (q << code) | _get(buf, st, code)
            if idx >= RICE_TAB.shape[0]:    # past what d3read's table holds statically
                st[2] = 2
                return 0
            w[k + i] = RICE_TAB[idx]
    else:
        if nbits == 16:
            nbits = rawbits
            integ = False
        half = 1 << (nbits - 1)
        for i in range(n):
            v = _get(buf, st, nbits)
            w[k + i] = v - (half << 1) if v >= half else v
    if st[2]:
        return 0
    if integ:
        if filt == 1:
            for i in range(n):
                w[k + i] += w[k + i - 1]
        elif filt == 2:
            for i in range(n):
                w[k + i] += 2 * w[k + i - 1] - w[k + i - 2]
    return n


@njit(cache=True)
def x3_decode_chunk(buf, nsamp, nchs, blklen, code, filt, rawbits, out):
    """X3_decode(): out[c, 0..nsamp] gets nsamp+1 samples (index 0 = overlap
    with the previous chunk).  Returns active-channel bitmap, or -1 on error."""
    st = np.zeros(3, np.int64)
    st[1] = buf.shape[0] * 8
    bitmap = _get(buf, st, 4)
    total = nsamp + 1
    for c in range(nchs):
        for i in range(total):
            out[c, i] = 0
    if bitmap & ((1 << nchs) - 1) == 0:
        return 0
    n0 = _get(buf, st, 4) + 2
    if n0 > total:
        return -1
    half = 1 << (rawbits - 1)
    for c in range(nchs):
        if (bitmap >> c) & 1:
            for i in range(n0):
                v = _get(buf, st, rawbits)
                out[c, i] = v - (half << 1) if v >= half else v
    k = n0
    remaining = nsamp - n0
    while remaining >= 0:
        n = blklen
        for c in range(nchs):
            if (bitmap >> c) & 1:
                n = _blkdecode(buf, st, out[c], k, n, code, filt, rawbits)
                if n <= 0:
                    return -1
        k += n
        remaining -= n
    if st[2]:
        return -1
    return bitmap



def wrap_bits(x, nbits):
    m = 1 << nbits
    return ((x + (m >> 1)) % m) - (m >> 1)


# -------------------------------------------------------------- driver
def unpack_chip3(path, outdir, write_audio=True, write_sensors=True):
    """Decode one DTAG-3 .dtg the way d3read.exe does.

    Writes <base>.<SUFFIX> for every FTYPE="wav" cfg (audio .wav, sensors .swv),
    raw payloads for txt/bin cfgs, <base>_config.xml (the configuration XML as
    stored in the file) and <base>_chunks.csv.
    """
    os.makedirs(outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    obase = os.path.join(outdir, base)
    chip = read_chip3(path)
    cfg_text = []
    cfgs = {}
    stats = {"format": "DTAG 3.0", "file_header": chip.header, "blocks": len(chip.blocks),
             "bad_blocks": chip.bad_blocks, "terminator_ok": chip.terminator_ok,
             "chunks": 0, "bad_hdr_chunks": 0, "bad_crc_chunks": 0, "x3_failed": 0,
             "x3_dropped": 0, "overlap_mismatch": 0, "gap_fills": [], "per_cfg": {}}
    writers, tchk, last, other, log = {}, {}, {}, {}, []
    first_rtc = next((b["rtc"] for _, b in chip.blocks if b), None)
    for off, h, payload, status in iter_chunks(chip.stream, chip.last_block_start):
        stats["chunks"] += 1
        cid = h["id"]
        log.append("%d,%d,%d,%d,%d,%d,%s" % (off, cid, h["nbytes"], h["nsamples"], h["t_s"], h["t_us"], status))
        if payload is None:
            stats["bad_hdr_chunks"] += 1
            continue
        if status == "data_crc":
            stats["bad_crc_chunks"] += 1                # d3read decodes these anyway
        if cid == 0:                                   # configuration XML text
            cfg_text.append(payload.decode("ascii", "replace"))
            cfgs = parse_config_xml("".join(cfg_text))
            continue
        pc = stats["per_cfg"].setdefault(str(cid), {"chunks": 0, "frames": 0})
        pc["chunks"] += 1
        cfg = cfgs.get(cid)
        if cfg is None:
            continue
        ftype = cfg["attrs"].get("FTYPE", "").lower()
        if ftype == "wav":
            codec = cfg["attrs"].get("CODEC")
            if (codec is not None and not write_audio) or (codec is None and not write_sensors):
                continue
            wp = wav_params(cfg)
            if codec is not None:
                p = x3_params(cfgs, cid)
                if p["nchs"] * h["nsamples"] * (3 if p["nbits"] > 16 else 2) > X3_MAX_OUT_BYTES:
                    stats["x3_dropped"] += 1           # d3read reports an error, writes nothing
                    continue
                out = np.zeros((p["nchs"], h["nsamples"] + 1), np.int64)
                r = x3_decode_chunk(np.frombuffer(payload, np.uint8), h["nsamples"], p["nchs"],
                                    p["blklen"], p["code"], p["filter"], p["nbits"], out)
                if r < 0:
                    stats["x3_failed"] += 1
                    out[:] = 0                         # "replacing it with zeros"
                elif cid in last and not np.array_equal(last[cid], out[:, 0]):
                    stats["overlap_mismatch"] += 1     # "Last sample mismatch"
                if r >= 0:
                    last[cid] = out[:, -1].copy()
                frames = wrap_bits(out[:, 1:], p["nbits"]).T
            if cid not in writers:
                writers[cid] = D3WavWriter(obase, wp)
                tchk[cid] = _TimeCheck(wp["fs_hdr"], wp["exp"]) if wp["timechk"] else None
            w = writers[cid]
            if tchk[cid] is not None:
                fill = tchk[cid].before_write(h["t_s"], h["t_us"], h["nsamples"])
                if fill:
                    w.write_zeros(fill)
                    stats["gap_fills"].append([cid, off, fill])
            n0 = w.total
            if codec is not None:
                w.write_samples(frames)
            else:
                w.write_raw_be(payload)
            pc["frames"] += (w.total - n0) // max(wp["nchs"], 1)
        elif ftype in ("bin", "txt") and write_sensors:
            suffix = (cfg["params"].get("SUFFIX") or ftype).strip()
            f = other.get(cid)
            if f is None:
                f = other[cid] = open("%s.%s" % (obase, suffix), "wb")
            f.write(payload)                           # NOTE: not seen in real data yet
    for w in writers.values():
        w.close()
    for f in other.values():
        f.close()
    if cfg_text:
        with open(obase + "_config.xml", "w", encoding="ascii", errors="replace", newline="\n") as f:
            f.write("".join(cfg_text))
    with open(obase + "_chunks.csv", "w", newline="\n") as f:
        f.write("offset,id,nbytes,nsamples,t_s,t_us,status\n" + "\n".join(log) + "\n")
    stats["first_block_rtc"] = first_rtc
    stats["outputs"] = sorted(os.path.basename(p) for w in writers.values() for p in w.paths)
    stats["configs"] = {str(k): v for k, v in cfgs.items()}
    return stats
