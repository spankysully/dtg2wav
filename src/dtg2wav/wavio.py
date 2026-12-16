# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""Minimal streaming 16-bit PCM WAV writer (plain 44-byte RIFF header)."""
import struct

import numpy as np


class WavWriter:
    def __init__(self, path, fs, nch):
        self.path = path
        self.fs = int(fs)
        self.nch = int(nch)
        self.frames = 0
        self.f = open(path, "wb")
        self.f.write(self._header(0))

    def _header(self, nbytes):
        if nbytes > 0xFFFFFFFF - 36:
            raise ValueError("WAV data exceeds 4 GB")
        ba = self.nch * 2
        return (b"RIFF" + struct.pack("<I", 36 + nbytes) + b"WAVEfmt " +
                struct.pack("<IHHIIHH", 16, 1, self.nch, self.fs, self.fs * ba, ba, 16) +
                b"data" + struct.pack("<I", nbytes))

    def write(self, x):
        """x: int16 array, shape (frames, nch)."""
        x = np.ascontiguousarray(x, dtype="<i2")
        if x.ndim != 2 or x.shape[1] != self.nch:
            raise ValueError("bad shape")
        self.f.write(x.tobytes())
        self.frames += x.shape[0]

    def close(self):
        self.f.seek(0)
        self.f.write(self._header(self.frames * self.nch * 2))
        self.f.close()
