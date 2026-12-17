# DTAG-3 '.dtg' format, as read by d3read.exe v1.1 (notes for dtg2wav)

**Status: reverse-engineered from the St Andrews 'd3read.exe' (d3usb.zip, PE32, built
May 2013, banner "D3 DTG file extractor, Mark Johnson V1.01 September 2011, Version 1.1"),
and validated bit-for-bit against d3read.exe on a real recording** (see
'docs/validation_dtag3_videsen2017.md'). The binary still has its symbol table
(dtgparse.c, x3codec.c, wavhandler.c, ...), so the function names below are the real ones.
Fields marked unknown are not understood.

All multi-byte integers are big-endian.

## 1. File = 42-byte header + flash blocks + 'AA AA'

| off | size | meaning |
|---|---|---|
| 0 | 8 | ASCII 'DTAG 3.0' (anything else: "Incompatible input file version - try ffsrdall.exe") |
| 8 | 2 | unknown (read, not used) |
| 10 | 4 | unknown (read, not used) |
| 14 | 2 | unknown (read, not used) |
| 16 | 4 | unknown (read, not used) |
| 20 | 10 | DEVID, 5 x 16-bit (d3read prints '%04x,...'; e.g. '2551,80f1,1503,1e17,a596') |
| 30 | 1 | start chip |
| 31 | 2 | start block |
| 33 | 1 | end chip |
| 34 | 2 | end block |
| 36 | 4 | NBLOCKS |
| 40 | 2 | CRC of bytes 0..39: **CRC-16/MCRF4XX** (reflected 0x8408, init FFFF) - same CRC as DTAG-2 |

The last 2 bytes of the file must be 'AA AA' (d3read checks this first).

## 2. Flash block = 22-byte header + payload

| off | size | meaning |
|---|---|---|
| 0 | 2 | magic '5A BC' ('FF FF' = erased, end of data) |
| 2 | 4 | unknown (not read; equals DEVID words 3-4 in the Videsen data) |
| 6 | 1 | flag byte (0x10 in real data; use unknown) |
| 7 | 3 | block length in bytes **including** this header (0x200000 = 2 MiB in real data; d3read's default before the first good header is 0x42000) |
| 10 | 2 | unknown (= block number in real data) |
| 12 | 1 | unknown |
| 13 | 1 | chip number |
| 14 | 2 | block number |
| 16 | 4 | RTC, Unix seconds UTC ("Reported recording start time ... UTC") |
| 20 | 2 | CRC of bytes 0..19: **CRC-16/CCITT-FALSE** (0x1021 unreflected, init FFFF) |

There is no "first chunk offset" field: chunks run straight across blocks. A block whose
header has a bad magic or CRC is **still read** (d3read: "block flush disabled - attempting
to read block with bad header"), using the length of the last good header.

## 3. Chunks (18-byte header, payload, 4-byte data CRC)

| off | size | meaning |
|---|---|---|
| 0 | 2 | sync 'A9 52' (DTAG-2 used A9 51); up to 2 wrong bits are repaired before the CRC check |
| 2 | 2 | configuration id the chunk belongs to (0 = configuration XML) |
| 4 | 2 | payload length in bytes (> 4999 is treated as a bad header) |
| 6 | 2 | samples per channel |
| 8 | 4 | time, Unix seconds |
| 12 | 4 | time, microseconds |
| 16 | 2 | CRC-16/CCITT-FALSE of bytes 0..15 |
| 18 | n | payload |
| 18+n | 4 | data CRC: two CCITT-FALSE CRCs, one over the even payload bytes (high 16 bits), one over the odd bytes (low 16); skipped when n = 0 |

* A chunk with a bad **data** CRC is reported and then **decoded and written anyway**.
  'FF FF FF FF' in the last block marks the end of data instead.
* A bad **header** makes d3read search for the next 0xA9 that starts a valid header.

Same family as SoundTrap '.sud' chunks (PAMGuard ChunkHeader: 0xA952, id, len, samples,
TimeS, TimeOffsetUs) but with 18 bytes instead of 20 and the CRC layout above.

## 4. Configuration (id 0) = XML

Chunks with id 0 carry XML text, one element per chunk. Real example (DTAG-3 firmware
'd3_v12_mf.bin', Videsen 2017 'mn238b'), abridged:

    <CFG ID="3"> <PROC> SENSOR </PROC> <NSEQ> 80 </NSEQ> <FS UNITS="mHz"> 20000 </FS> ... </CFG>
    <CFG ID="4" FTYPE="wav"> <SRC ID="3" /> <FS> 20000 </FS> <NBITS> 16 </NBITS>
                             <NCHS> 80 </NCHS> <SUFFIX> swv </SUFFIX> <EXP> -3 </EXP> </CFG>
    <CFG ID="5"> <PROC> AUDIO </PROC> <CHANBITMAP> 3 </CHANBITMAP> <FS UNIT="Hz"> 240000 </FS> ... </CFG>
    <CFG ID="8"> <SRC ID="5" /> <PROC> DECM </PROC> <DF> 2 </DF> <NF> 36 </NF> </CFG>
    <CFG ID="6" FTYPE="X3"> <SRC ID="8" /> <BLKLEN> 16 </BLKLEN> <NCHS> 2 </NCHS> <CODE> 1 </CODE>
                            <CODENAME> RICE1 </CODENAME> <FILTER> 1 </FILTER> <NBITS> 16 </NBITS> ... </CFG>
    <CFG ID="7" FTYPE="wav" CODEC="6"> <SRC ID="6" /> <FS> 120000 </FS> <NBITS> 16 </NBITS>
                                       <NCHS> 2 </NCHS> <SUFFIX> wav </SUFFIX> </CFG>

Data chunks carry the id of a FTYPE="wav" cfg: id 7 = X3 audio (CODEC="6" names the X3
cfg holding the codec settings), id 4 = uncompressed sensors (big-endian 16-bit, all
channels interleaved). Other FTYPEs: 'txt', 'bin', 'X3', 'xml'.

Parameters read by d3read v1.1 (all atoi/atol):
* X3: BLKLEN, NCHS, CODE (Rice suffix bits), FILTER (1 = first difference, 2 = second
  difference), NBITS (raw word length, 16 or 24), CONTIG
* WAV: FS (default 120000), NBITS, NCHS, SUFFIX, EXP (default 0; rate = FS x 10^EXP),
  TIMECHK (default **1**), BLKLEN
* BIN: NBITS, NCHS, SUFFIX, FORMAT, NSAMPS, OTHER
* TXT: SUFFIX, FORMAT, quotes, PROC

d3read writes its own '<base>.xml' (the cfgs plus HOST, INPUTFILE, DEVID, STARTADDR,
ENDADDR, NBLOCKS, CUE, EVENT and WAVBLK records). dtg2wav writes the configuration XML
exactly as stored in the file to '<base>_config.xml' instead (see section 7).

## 5. X3 audio payload (x3codec.c: X3_decode / x3blkdecode)

Bit stream MSB-first, byte by byte. Each chunk holds nsamples + 1 samples per channel;
sample 0 is the last sample of the previous chunk (checked: "Last sample mismatch").

    4 bits   active-channel bitmap (bit 0 = channel 1). 0 -> chunk is all zeros.
    4 bits   n0 - 2: number of raw start samples (real data: 0 -> 2)
    for each active channel: n0 raw NBITS-bit two's-complement samples
    then, until nsamples+1 samples are decoded, for each active channel one block of BLKLEN:
      '1'                       Rice block, CODE suffix bits: q ones, a '0', CODE bits r;
                                idx = q<<CODE | r; value = table[idx] = 0, 1, -1, 2, -2 ... 18, -18
                                (d3read does not check idx; past 36 it reads whatever follows
                                the table in memory - dtg2wav copies the static part)
      '0' + 4 bits nb, nb > 0   word length nb+1 (2..15): signed differences;
                                nb+1 = 16 -> raw NBITS-bit samples, no integration
      '0' + '0000'              escape: 5 bits = block length - 1 (short last block), then
                                '1' Rice, or '0' + 4 bits = word length - 1 (1..16, 16 = raw)
    differences are integrated per FILTER (x[k] += x[k-1], or x[k] += 2x[k-1] - x[k-2]),
    carrying on from the previous block / raw samples of the same channel.

Output: interleaved, inactive channels written as zeros, sample values wrapped to NBITS.
If decoding runs past the end of the payload, d3read prints "x3codec: failed to decode
chunk - replacing it with zeros" and writes nsamples zero frames. A chunk that would need
more than 20000 output bytes is not written at all.

Compared with DTAG-2 ("early X3", FORMAT.md): 4-bit channel bitmap and n0 field instead of
the 16-bit sub-frame tag + '1001'; 1-bit block type kept; fixed-length code is nb+1 not nb;
escape code for short blocks; same Rice sign mapping (odd = positive) and unary-with-ones.

## 6. WAV writer (wavhandler.c) - needed for bit-exact files

* Plain 44-byte header. **fmt rate = FS as given** - EXP is not applied (the 20 Hz sensor
  file says 20000 Hz in its header), byte rate = FS x NCHS x NBITS/8.
* At close: RIFF size = ((NBITS x S) mod 2^32 >> 3) + 36 and data size = 2 x S (32-bit),
  where S = samples written (frames x channels). The RIFF field therefore wraps for files
  over 512 MB (3,972,884,748-byte file: RIFF field 214,788,356). Data size is correct.
* Before a write, if S > 0x7FFF7C90 the file is closed and '<base>.<suffix>x' is started.
* TIMECHK (default on): fs = FS x 10^EXP (double), tolerance = max(trunc(0.005 fs), 2)
  samples. Before each chunk, with the previous chunk's time (s, us) and nsamples:
  diff = trunc(ds x fs) + trunc(dus x fs x 1e-6 + 0.5) - prev_nsamples (x87 80-bit maths,
  truncation). If |diff| > tolerance and 0 < diff <= 19999, diff zero frames are written
  first ("need to fill N samples"); otherwise the time reference just restarts.

## 7. What dtg2wav writes for a DTAG-3 chip

* '<base>.wav', '<base>.swv' (one file per FTYPE="wav" cfg, named by SUFFIX): byte-identical
  to d3read.exe 1.1.
* '<base>_config.xml': the configuration XML text as stored in the chip. Not the same file
  as d3read's '<base>.xml' (which also has CUE/WAVBLK/EVENT records and the input path).
* '<base>_chunks.csv': every chunk with offset, id, size, samples, time and CRC status.
* txt/bin cfgs: raw payload bytes to '<base>.<SUFFIX>' (no such chunks in the test chip,
  so d3read's exact txt/bin formatting is not reproduced yet).

## 8. Still open

* Unknown header fields above. Second-difference FILTER, 24-bit audio, the TIMECHK gap fill
  and the '.wavx' split are implemented from the disassembly but did not occur in the
  test chip.
* d3read's '.xml' report and txt/bin handlers are not reproduced.
