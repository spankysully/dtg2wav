import os
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from dtg2wav import dtag3  # noqa: E402
import make_synth_dtag3 as ms  # noqa: E402


def _wav(p):
    b = open(p, "rb").read()
    nch, fs = struct.unpack("<HI", b[22:28])
    return fs, nch, b, np.frombuffer(b[44:], "<i2").reshape(-1, nch)


def test_crc_check_values():
    assert dtag3.crc_ccitt(b"123456789") == 0x29B1        # CRC-16/CCITT-FALSE
    assert dtag3.crc_file_header(b"123456789") == 0x6F91  # CRC-16/MCRF4XX


def test_x87_time_maths():
    tc = dtag3._TimeCheck(120000, 0)
    assert tc.tol == 600
    tc2 = dtag3._TimeCheck(20000, -3)
    assert float(tc2.fs) == 20.0 and tc2.tol == 2     # d3read clamps the tolerance to >= 2


def test_roundtrip_bit_exact():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "sy01_001a001.dtg")
    x = ms.make(p)
    assert dtag3.is_dtag3(p)
    st = dtag3.unpack_chip3(p, d)
    assert st["file_header"]["crc_ok"] and st["terminator_ok"]
    assert st["bad_hdr_chunks"] == 0 and st["x3_failed"] == 0 and st["overlap_mismatch"] == 0
    assert st["gap_fills"] == []
    fs, nch, raw, y = _wav(os.path.join(d, "sy01_001a001.wav"))
    assert (fs, nch) == (96000, 2)
    assert struct.unpack("<I", raw[4:8])[0] == len(raw) - 8
    assert np.array_equal(y.T.astype(np.int64), x)
    fs, nch, raw, s = _wav(os.path.join(d, "sy01_001a001.swv"))
    assert (fs, nch) == (20000, 8)          # d3read writes FS as given, EXP not applied
    assert s.shape == (6, 8) and s[1].tolist() == list(range(10, 18))


def test_bad_block_header_is_still_read():
    """d3read reads a block with a bad header anyway (no data lost)."""
    d = tempfile.mkdtemp()
    p = os.path.join(d, "sy01_001b001.dtg")
    x = ms.make(p, corrupt_block=5)
    st = dtag3.unpack_chip3(p, d)
    assert len(st["bad_blocks"]) == 1
    fs, nch, raw, y = _wav(os.path.join(d, "sy01_001b001.wav"))
    assert np.array_equal(y.T.astype(np.int64), x)


def test_bad_data_crc_chunk_is_still_decoded():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "sy01_001c001.dtg")
    x = ms.make(p, corrupt_payload=42 + 22 + 9000)
    st = dtag3.unpack_chip3(p, d)
    assert st["bad_crc_chunks"] == 1
    fs, nch, raw, y = _wav(os.path.join(d, "sy01_001c001.wav"))
    assert y.shape[0] == x.shape[1]          # same length: chunk decoded (or zeroed), not dropped


def test_gap_fill():
    """A missing chunk is zero-filled when TIMECHK is on (d3read default)."""
    tc = dtag3._TimeCheck(96000, 0)
    assert tc.before_write(100, 0, 1000) == 0
    assert tc.before_write(100, 10417, 1000) == 0          # on time
    assert tc.before_write(100, 31250, 1000) == 1000       # one chunk missing
    s = dtag3._TimeCheck(20000, -3)                        # 20 Hz sensors, 12 samples/chunk
    assert s.before_write(1409042013, 851248, 12) == 0
    assert s.before_write(1409042014, 451249, 12) == 0     # +1 sample of jitter: within tolerance
    assert s.before_write(1409042015, 651249, 12) == 12    # a missing sensor chunk
