# DTAG-2 `.dtg` format, as understood by dtg2wav

**Status: reverse-engineered, not official.** Everything here was worked out from the
Tennessen et al. 2024 archives (first on `oo09_247a011/012.dtg`, then checked on all 165
chips, 6 different tags, 96 and 192 kHz - see `README.md` for the results) with the X3 paper and the `x3toolbox` /
`tagmatlab` sources as hints. Field names are mine. Anything marked *unknown* really is.

All multi-byte integers are **big-endian**.

## 1. File = header + flash blocks

```
offset 0      26-byte file header
offset 26     N blocks of 0x42000 (270,336) bytes each
end           2 bytes AA AA
```

A full chip is 2048 blocks: 26 + 2048 x 270,336 + 2 = 553,648,156 bytes. First/last chips
of a deployment hold fewer blocks (the file only contains the blocks that were used).

### File header (26 bytes)

| off | size | meaning |
|---|---|---|
| 0 | 8 | ASCII `DTAG 2.0` |
| 8 | 1 | tag ID (0xF3 = 243 for `oo09_247a`) |
| 9 | 2 | year (0x07D9 = 2009) |
| 11 | 1 | month |
| 12 | 1 | day |
| 13 | 1 | *unknown* (0) |
| 14 | 2 | *unknown* (differs per chip; not one of the CRCs I tried) |
| 16 | 2 | *unknown* (`01 01`) |
| 18 | 2 | first flash block number in this file, 1-based |
| 20 | 2 | last flash block number in this file, 1-based |
| 22 | 4 | number of blocks in this file |

Block numbers run on across the chips of a deployment (chip 2 starts at block 2048).

### Block (270,336 bytes) = 16-byte header + 270,320 bytes of payload

| off | size | meaning |
|---|---|---|
| 0 | 2 | magic `9A 15` |
| 2 | 1 | tag ID again |
| 3 | 3 | *unknown* (`1B D5 00` in `oo09_247a`) |
| 6 | 2 | flash block number, 0-based |
| 8 | 4 | tag real-time clock, seconds since 1900-01-01 (NTP epoch). Time zone of the tag clock is not recorded in the file. |
| 12 | 2 | offset of the first chunk header that starts in this block, counted from byte 14 of the block (payload offset + 2) |
| 14 | 2 | CRC-16 of bytes 0..13 |

Blocks whose header is all zero are **abandoned flash blocks**: the tag gave up on that
block (payload is zeros and/or 0xFF) and wrote the same data again into the next block.
They must be dropped, after which block numbers skip by one. (Two chips of `oo10_256a`
also contain runs of hundreds of all-zero blocks where the data really is missing.) Not handling these (and the
16-byte block headers that land in the middle of chunks) is what makes a naive
"sync word + length" walk lose sync.

The **chunk stream** is the concatenation of the payloads of all good blocks. Chunks
straddle block boundaries freely. The stream ends in 0xFF (erased flash).

## 2. CRC

One CRC is used everywhere (block header, chunk header, chunk payload):
CRC-16, polynomial 0x1021 **reflected** (0x8408), initial value 0xFFFF, no final XOR
(catalogued as CRC-16/MCRF4XX). Stored big-endian. This is *not* the unreflected CCITT
CRC of `x3toolbox/crc16.m`.

## 3. Chunks

```
+0   2   sync A9 51
+2   1   flags   (0x40 = configuration chunk; nothing else seen)
+3   1   source id   (0x30 = audio, 0x20 = sensors; makecuetab.m also accepts 0x10 as audio)
+4   2   payload length in bytes
+6   2   number of samples (per channel) in the payload
+8   4   time stamp, milliseconds since the tag was started
+12  2   CRC-16 of bytes 0..11            ("header CRC")
+14  2   CRC-16 of the payload            ("data CRC")
+16  ... payload
```

The last chunk of a chip is normally cut off by the chip change (bad data CRC); it is
written again at the start of the next chip.

### Configuration chunks (first two chunks of every chip)

Payload is a list of 16-bit words. Only some are understood:

* audio (`0x4030`), 14 words, e.g. `96 16 2 3 3072 1 1 25 2 1 10 1 2 -183`:
  word 0 = sampling rate in kHz, word 1 = bits, word 2 = channels, word 7 = codec block
  length N. The rest is *unknown*.
* sensor (`0x4020`), 7 words, e.g. `20 12 16 1 0 0 0`: word 0 = sample period in ms
  (50 Hz), word 1 = channels, word 2 = bits.

### Sensor chunks

`samples x channels` signed 16-bit words, sample by sample (10 samples x 12 channels =
240 bytes every 200 ms). Channel order is the one `swvread.m` documents:
`ax ay az mx my mz pressure temperature sws vb mb pb`. Values are raw ADC counts in
two's complement (the salt-water switch, for example, sits near 0 in air).

### Audio chunks: "early X3"

The payload is a bit stream, MSB first. It holds one **sub-frame per channel**, back to
back with no padding between them; the payload is zero-padded to a whole number of
16-bit words at the end.

Each sub-frame carries `nsamples + 1` samples: sample 0 repeats the last sample of the
previous chunk (this is the "1 sample overlap" the official guide tells you to check
between chips; it exists between every pair of chunks).

```
16 bits   sub-frame tag: 0x0101 for channel 1, 0x0501 for channel 2  (exact meaning unknown)
 4 bits   1001                                                        (meaning unknown)
(N+1) x 16 bits   sample 0 (overlap) and the first N samples, raw two's complement
then blocks of N samples (the last one shorter if needed) until nsamples+1 are read:
   '1'                      Rice block: N codewords, each = q ones, a zero, 2 bits r
                            u = 4q + r ;  d = (u+1)/2 if u is odd, -u/2 if u is even
   '0' + 4-bit n, n = 1..15 N signed n-bit words d
   '0' + 0000               N raw 16-bit samples (no prediction)
```

`d` is the first difference; samples are rebuilt with a running sum (`x[k] = x[k-1] + d`)
that carries on through the sub-frame, including across raw blocks.

With N = 25 and 900 samples per chunk that is one raw block of 26 followed by 35 coded
blocks per channel. In the data the encoder uses the Rice block when every |d| is small
(roughly < 10), otherwise the smallest word length that fits (5 bits and up).

Differences from the published X3 (Johnson, Partan & Hurst 2013; `x3toolbox`):
no 20-byte frame header and no XML; block length 25 instead of 20; a single Rice code
(2 suffix bits, unary part written with ones) instead of three; 1-bit block type instead
of 2-bit; sign mapping is the opposite way round (odd = positive); every chunk restarts
from raw samples so chunks decode independently.

## 4. What was not worked out

* The unknown header fields listed above, and most of the configuration words.
* `.pk` files: nothing in the stream looks like a separate peak/summary record. If
  `ffsrdall` wrote `.pk` files it computed them from the audio.
* Mono/stereo "Conditional" recording: not present in these 165 chips (every audio chunk
  has two sub-frames), so that path in the decoder is untested.
* How `ffsrdall` numbered the `config` column of its `.txt` log, apart from what
  `makecuetab.m` needs (config chunks = 1; 4 = "fill chunk", never seen here).

## 5. How dtg2wav maps the stream to output files

* Audio chunks (`0x0030`, and `0x0010` if present) with good header and data CRCs are
  decoded and appended to `<chip>.wav`. The first frame written is the overlap sample of
  the first good audio chunk.
* Sensor chunks (`0x0020`) with good CRCs and the expected length
  (`samples x channels x 2` bytes) are byte-swapped from big-endian to little-endian and
  appended to `<chip>.swv`.
* Every chunk found, good or bad, gets one row in `<chip>.txt`:
  `id config bytes samples kpps error`, where `id` is the source id in decimal
  (48 = 0x30 audio, 32 = 0x20 sensor), `config` is 1 for configuration chunks and
  otherwise the raw flag byte, and `kpps` is the chunk time stamp in ms.
* Chunks that fail are listed in `<deployment>log.txt` with the flash block number that
  holds the chunk header.

## 6. Provenance of this description

This description was reverse-engineered from the Tennessen et al. 2024 `.dtg` files. It is
not an official specification. The official 2008 guide `readingd2files.pdf`
(Mark Johnson) explains how to run `ffsrdall.exe` and what output files it writes, but it
does not describe the byte layout. The X3 paper (Johnson, Partan & Hurst 2013) describes
the later X3 codec, which differs from the early X3 found here as listed in section 3.
