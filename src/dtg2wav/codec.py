# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""Low level, numba-compiled parts: CRC-16, chunk scanner, early-X3 audio decoder.

See FORMAT_NOTES.md for the layout these routines implement.
"""
import numpy as np
from numba import njit

SYNC0 = 0xA9
SYNC1 = 0x51
HDR_LEN = 16

# error codes used in the chunk table / .txt log
ERR_OK = 0
ERR_HDR_CRC = 1      # bad header CRC (or lost sync)
ERR_DATA_CRC = 2     # bad data CRC
ERR_DECODE = 3       # CRCs fine but the payload could not be decoded
ERR_TRUNC = 4        # chunk runs past the end of the data


def _make_table():
    t = np.zeros(256, dtype=np.uint16)
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
        t[i] = c
    return t


CRC_TABLE = _make_table()


@njit(cache=True, nogil=True)
def crc16(buf, start, n, table):
    """CRC-16, reflected poly 0x1021 (0x8408), init 0xFFFF, no final xor
    (a.k.a. CRC-16/MCRF4XX).  Used for block headers, chunk headers and
    chunk payloads in DTAG-2 files."""
    c = 0xFFFF
    for i in range(start, start + n):
        c = (c >> 8) ^ table[(c ^ buf[i]) & 0xFF]
    return c


@njit(cache=True, nogil=True)
def _hdr_ok(buf, pos, n, table):
    if pos + HDR_LEN > n:
        return False
    if buf[pos] != SYNC0 or buf[pos + 1] != SYNC1:
        return False
    hc = (buf[pos + 12] << 8) | buf[pos + 13]
    return crc16(buf, pos, 12, table) == hc


@njit(cache=True, nogil=True)
def scan_chunks(buf, n, table, tab):
    """Walk the de-blocked chunk stream.

    tab[k] = (offset, type, nbytes, nsamples, time_ms, error, skipped_bytes)
    Returns (nchunks, tail_offset).  Bytes from tail_offset to n are 0xFF
    (erased flash) or could not be parsed.
    """
    pos = 0
    k = 0
    kmax = tab.shape[0]
    while pos + HDR_LEN <= n and k < kmax:
        if _hdr_ok(buf, pos, n, table):
            typ = (buf[pos + 2] << 8) | buf[pos + 3]
            ln = (buf[pos + 4] << 8) | buf[pos + 5]
            ns = (buf[pos + 6] << 8) | buf[pos + 7]
            t = (buf[pos + 8] << 24) | (buf[pos + 9] << 16) | (buf[pos + 10] << 8) | buf[pos + 11]
            dc = (buf[pos + 14] << 8) | buf[pos + 15]
            tab[k, 0] = pos
            tab[k, 1] = typ
            tab[k, 2] = ln
            tab[k, 3] = ns
            tab[k, 4] = t
            tab[k, 6] = 0
            if pos + HDR_LEN + ln > n:
                tab[k, 5] = ERR_TRUNC
                k += 1
                pos = n
                break
            if crc16(buf, pos + HDR_LEN, ln, table) == dc:
                tab[k, 5] = ERR_OK
                pos += HDR_LEN + ln
            else:
                # The header is good so the length is trustworthy *unless* a
                # valid header starts inside the payload (data lost in flash).
                tab[k, 5] = ERR_DATA_CRC
                nxt = pos + HDR_LEN + ln
                if not (nxt + HDR_LEN > n or _hdr_ok(buf, nxt, n, table)):
                    j = pos + 2
                    while j < nxt and not _hdr_ok(buf, j, n, table):
                        j += 1
                    nxt = j
                pos = nxt
            k += 1
            continue
        # not at a valid header: erased tail, or lost sync
        j = pos
        allff = True
        while j < n:
            if buf[j] != 0xFF:
                allff = False
                break
            j += 1
        if allff:
            break
        j = pos + 1
        while j + HDR_LEN <= n and not _hdr_ok(buf, j, n, table):
            j += 1
        if j + HDR_LEN > n:
            # nothing parseable left
            break
        tab[k, 0] = pos
        tab[k, 1] = (buf[pos + 2] << 8) | buf[pos + 3]
        tab[k, 2] = 0
        tab[k, 3] = 0
        tab[k, 4] = 0
        tab[k, 5] = ERR_HDR_CRC
        tab[k, 6] = j - pos
        k += 1
        pos = j
    return k, pos


@njit(cache=True, nogil=True)
def _bits(buf, pos, nb):
    """nb (1..24) bits, MSB first, starting at absolute bit position pos."""
    b = pos >> 3
    v = (np.int64(buf[b]) << 24) | (np.int64(buf[b + 1]) << 16) | (np.int64(buf[b + 2]) << 8) | np.int64(buf[b + 3])
    return (v >> (32 - (pos & 7) - nb)) & ((1 << nb) - 1)


@njit(cache=True, nogil=True)
def decode_audio_chunk(buf, start, nbytes, ns, N, out, sub):
    """Decode one audio chunk payload (early X3).

    out[c, 0..ns] receives ns+1 samples of sub-frame c (sample 0 repeats the
    last sample of the previous chunk).  sub[c] receives the 16-bit sub-frame
    tag.  Returns the number of sub-frames (channels) found, or a negative
    number on a decode error.  buf must have >= 4 readable bytes after the
    payload.
    """
    pos = start * 8
    end = (start + nbytes) * 8
    maxch = out.shape[0]
    nsub = 0
    total = ns + 1
    while end - pos >= 16:
        if nsub >= maxch:
            return -2
        if end - pos < 20 + 16 * min(total, N + 1):
            return -1
        sub[nsub] = _bits(buf, pos, 16)
        code = _bits(buf, pos + 16, 4)
        pos += 20
        if code != 9:
            return -3
        # first block: 1 pass-through sample + N samples, all raw 16 bit
        k = 0
        first = min(total, N + 1)
        acc = 0
        for i in range(first):
            v = _bits(buf, pos, 16)
            pos += 16
            if v >= 32768:
                v -= 65536
            out[nsub, k] = v
            acc = v
            k += 1
        while k < total:
            nbl = min(N, total - k)
            if pos + 5 > end:
                return -1
            if _bits(buf, pos, 1) == 0:
                # fixed word length block: 4 bit word length, then nbl signed
                # first differences of that length
                nb = _bits(buf, pos + 1, 4)
                pos += 5
                if nb == 0:
                    # word length code 0: nbl raw 16-bit samples (no integrator)
                    if pos + nbl * 16 > end:
                        return -1
                    for i in range(nbl):
                        v = _bits(buf, pos, 16)
                        pos += 16
                        if v >= 32768:
                            v -= 65536
                        acc = v
                        out[nsub, k] = acc
                        k += 1
                    continue
                if pos + nbl * nb > end:
                    return -1
                half = 1 << (nb - 1)
                full = 1 << nb
                for i in range(nbl):
                    v = _bits(buf, pos, nb)
                    pos += nb
                    if v >= half:
                        v -= full
                    acc += v
                    if acc > 32767:
                        acc -= 65536
                    elif acc < -32768:
                        acc += 65536
                    out[nsub, k] = acc
                    k += 1
            else:
                # Rice block: unary run of 1s, a 0, then 2 suffix bits
                pos += 1
                for i in range(nbl):
                    q = 0
                    while True:
                        if pos + 3 > end:
                            return -1
                        if _bits(buf, pos, 1) == 0:
                            pos += 1
                            break
                        pos += 1
                        q += 1
                    u = (q << 2) | _bits(buf, pos, 2)
                    pos += 2
                    if u & 1:
                        v = (u + 1) >> 1
                    else:
                        v = -(u >> 1)
                    acc += v
                    if acc > 32767:
                        acc -= 65536
                    elif acc < -32768:
                        acc += 65536
                    out[nsub, k] = acc
                    k += 1
        nsub += 1
    # 0..15 padding bits, must be zero
    if end > pos and _bits(buf, pos, end - pos) != 0:
        return -4
    if nsub == 0:
        return -1
    return nsub


@njit(cache=True, nogil=True)
def decode_audio_batch(buf, offs, lens, nss, N, nch, pcm, firsts, lasts, subs, status):
    """Decode a batch of audio chunks.

    pcm[(rows), nch] receives nss[i] new samples per good chunk, consecutively.
    firsts[i, c] / lasts[i, c]: pass-through sample and final sample per chunk.
    status[i] = number of sub-frames (>0) or negative decode error.
    Returns the number of rows written.
    """
    maxns = 0
    for i in range(len(offs)):
        if nss[i] > maxns:
            maxns = nss[i]
    tmp = np.zeros((nch, maxns + 1), dtype=np.int32)
    sub = np.zeros(nch, dtype=np.int64)
    row = 0
    for i in range(len(offs)):
        ns = nss[i]
        r = decode_audio_chunk(buf, offs[i], lens[i], ns, N, tmp, sub)
        status[i] = r
        if r <= 0:
            continue
        for c in range(nch):
            if c < r:
                subs[i, c] = sub[c]
                firsts[i, c] = tmp[c, 0]
                lasts[i, c] = tmp[c, ns]
                for j in range(ns):
                    pcm[row + j, c] = tmp[c, j + 1]
            else:
                subs[i, c] = -1
                for j in range(ns):
                    pcm[row + j, c] = 0
        row += ns
    return row
