# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""dtg2wav: unpack DTAG-2 and DTAG-3 ``.dtg`` archives to .wav / .swv / .txt."""
import os as _os

# keep numba's on-disk cache off network shares
if "NUMBA_CACHE_DIR" not in _os.environ:
    _base = _os.environ.get("LOCALAPPDATA") or _os.path.join(_os.path.expanduser("~"), ".cache")
    _os.environ["NUMBA_CACHE_DIR"] = _os.path.join(_base, "dtg2wav", "numba_cache")

__version__ = "0.1.0"
