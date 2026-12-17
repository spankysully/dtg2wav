# DTAG-3 validation: Videsen et al. 2017 humpback calf tags

**Data:** Videsen, S. K. A., Bejder, L., Johnson, M. & Madsen, P. T. (2017). Data from: High
suckling rates and acoustic crypsis of humpback whale neonates maximise potential for
mother-calf energy transfer. Dryad, https://doi.org/10.5061/dryad.m8j17 - file 'mn238b.zip'
(977,487,379 bytes), which holds two raw chips, 'mn238b001.dtg' (631,242,796 bytes) and
'mn238b002.dtg' (620,757,036 bytes).

**Chip tested:** 'mn238b002.dtg', SHA-256
3f55e48a7adae1b3de2bdc292347e575cd0d7291a0abda10355048046bc8dac6

* 'DTAG 3.0', DEVID 2551,80f1,1503,1e17,a596, firmware d3_v12_mf.bin, chip 0 blocks 304-599
  (296 blocks of 2 MiB), recording start 2014-08-26 08:33:33 UTC, end 10:51:30 UTC
  ("max samples").
* 316,539 chunks: 302,706 X3 audio, 13,794 sensor, plus config XML. 6 chunks with a bad data
  CRC (4 of them fail to decode and are zeroed, as d3read does); no bad block or chunk headers.
* Audio: 2 channels, 16-bit, 120 kHz (240 kHz decimated by 2), X3 BLKLEN 16 / RICE1 /
  first difference; 993,221,176 frames = 8,276.84 s (2 h 17 min 57 s).
* Sensors: 80-channel sequence, 16-bit, 20 Hz; 165,528 samples.

**Reference:** d3read.exe 1.1 from https://soundtags.wp.st-andrews.ac.uk/files/2013/01/d3usb.zip,
run on Windows (a copy with its two console _getch() calls patched out so that it can run
unattended; the decoding code is untouched). Output: mn238b002.wav (3,972,884,748 bytes),
mn238b002.swv (26,484,524 bytes), mn238b002.xml.

**Result (dtg2wav DTAG-3 decoder, 48 s on the same PC):**

| file | d3read.exe SHA-256 | dtg2wav SHA-256 |
|---|---|---|
| mn238b002.wav | 6d77f94bdb1e6e30194f773c7cdbcbdac30ec3b900c82ed53591b7de8d9dd267 | identical |
| mn238b002.swv | 111b6b20f4c5981797c5192144a9de8d859324974671bc4a8a8aee2bea888f14 | identical |

Both files are byte-for-byte identical, headers included. d3read's '.xml' report is not
reproduced (dtg2wav writes the raw configuration XML to '_config.xml' instead).

Fixes the real data forced on the first static-analysis version:
* chunks with a bad data CRC are decoded and written, not skipped;
* blocks with a bad header are read, not dropped;
* the X3 codec settings live in the cfg named by the wav cfg's CODEC attribute;
* WAV header: rate = FS without EXP, d3read's wrapped RIFF size;
* TIMECHK gap check: tolerance is at least 2 samples (otherwise every 20 Hz sensor
  chunk with 1 us of jitter was "filled").
