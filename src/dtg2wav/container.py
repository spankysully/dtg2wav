# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""DTAG-2 .dtg container: file header, flash blocks, chunk stream."""
import datetime as _dt
from dataclasses import dataclass, field

import numpy as np

from . import codec

MAGIC = b"DTAG 2.0"
FILE_HDR_LEN = 26
BLOCK_LEN = 0x42000          # 270,336 bytes
BLOCK_HDR_LEN = 16
BLOCK_PAYLOAD = BLOCK_LEN - BLOCK_HDR_LEN
BLOCK_MAGIC = (0x9A, 0x15)
NTP_UNIX = 2208988800        # seconds between 1900-01-01 and 1970-01-01

# chunk type = (flags << 8) | source id
ID_AUDIO = (0x10, 0x30)
ID_SENSOR = (0x20,)
FLAG_CONFIG = 0x40


def rtc_to_str(sec):
    """Block time stamp (seconds since 1900-01-01, tag real-time clock)."""
    if sec <= NTP_UNIX:
        return "n/a"
    t = _dt.datetime(1970, 1, 1) + _dt.timedelta(seconds=int(sec) - NTP_UNIX)
    return t.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Chip:
    path: str
    size: int
    tag_id: int
    date: tuple                 # (year, month, day) from the file header
    hdr_bytes: bytes
    first_block: int            # 0-based flash block numbers covered by the file
    last_block: int
    nblocks_hdr: int
    nblocks: int                # blocks physically present in the file
    block_num: np.ndarray
    block_time: np.ndarray
    block_ok: np.ndarray        # header CRC good and block in use
    bad_blocks: list            # (index, reason)
    stream: np.ndarray          # concatenated payload of the good blocks (+4 pad bytes)
    stream_len: int
    trailing: int               # bytes after the last whole block
    notes: list = field(default_factory=list)


def read_chip(path):
    raw = np.fromfile(path, dtype=np.uint8)
    size = len(raw)
    if size < FILE_HDR_LEN or raw[:8].tobytes() != MAGIC:
        raise ValueError(f"{path}: not a DTAG 2.0 file (magic {raw[:8].tobytes()!r})")
    h = raw[:FILE_HDR_LEN].tobytes()
    tag_id = h[8]
    date = ((h[9] << 8) | h[10], h[11], h[12])
    first_block = ((h[18] << 8) | h[19]) - 1
    last_block = ((h[20] << 8) | h[21]) - 1
    nblocks_hdr = int.from_bytes(h[22:26], "big")
    nblocks = (size - FILE_HDR_LEN) // BLOCK_LEN
    trailing = size - FILE_HDR_LEN - nblocks * BLOCK_LEN
    notes = []
    if nblocks != nblocks_hdr:
        notes.append(f"file header says {nblocks_hdr} blocks, file holds {nblocks}")
    if trailing and raw[size - trailing:].tobytes() != bytes([0xAA, 0xAA]):
        notes.append(f"{trailing} unexpected bytes after the last whole block ignored")
    blocks = raw[FILE_HDR_LEN:FILE_HDR_LEN + nblocks * BLOCK_LEN].reshape(nblocks, BLOCK_LEN)
    bh = blocks[:, :BLOCK_HDR_LEN].astype(np.int64)
    block_num = (bh[:, 6] << 8) | bh[:, 7]
    block_time = (bh[:, 8] << 24) | (bh[:, 9] << 16) | (bh[:, 10] << 8) | bh[:, 11]
    block_ok = np.zeros(nblocks, dtype=bool)
    bad = []
    flat = blocks.reshape(-1)
    for k in range(nblocks):
        o = k * BLOCK_LEN
        if flat[o] != BLOCK_MAGIC[0] or flat[o + 1] != BLOCK_MAGIC[1]:
            if np.all(blocks[k] == 0xFF):
                bad.append((k, "erased block (all 0xFF)"))
            elif not np.any(blocks[k, :BLOCK_HDR_LEN]):
                bad.append((k, "abandoned flash block (header all zero; data continues in next block)"))
            else:
                bad.append((k, "bad block magic"))
            continue
        crc = codec.crc16(flat, o, 14, codec.CRC_TABLE)
        if crc != ((int(flat[o + 14]) << 8) | int(flat[o + 15])):
            bad.append((k, "bad block header CRC"))
            continue
        if block_num[k] == 0 and not (k == 0 and first_block == 0):
            bad.append((k, "block number 0 (abandoned flash block, data rewritten in next block)"))
            continue
        block_ok[k] = True
    good = np.nonzero(block_ok)[0]
    if len(good):
        d = np.diff(block_num[good])
        for i in np.nonzero(d <= 0)[0]:
            notes.append(f"block numbers not increasing at file block {good[i + 1]}")
    stream = np.empty(len(good) * BLOCK_PAYLOAD + 4, dtype=np.uint8)
    stream[-4:] = 0
    if len(good):
        stream[:-4].reshape(len(good), BLOCK_PAYLOAD)[:] = blocks[good, BLOCK_HDR_LEN:]
    return Chip(path=str(path), size=size, tag_id=tag_id, date=date, hdr_bytes=h,
                first_block=first_block, last_block=last_block, nblocks_hdr=nblocks_hdr,
                nblocks=nblocks, block_num=block_num, block_time=block_time,
                block_ok=block_ok, bad_blocks=bad, stream=stream,
                stream_len=len(stream) - 4, trailing=trailing, notes=notes)


def scan(chip):
    """Return (table, tail_offset); table columns:
    offset, type, nbytes, nsamples, time_ms, error, skipped_bytes."""
    cap = chip.stream_len // 64 + 1024
    tab = np.zeros((cap, 7), dtype=np.int64)
    n, tail = codec.scan_chunks(chip.stream, chip.stream_len, codec.CRC_TABLE, tab)
    return tab[:n].copy(), int(tail)
