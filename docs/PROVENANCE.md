# Provenance and license notes (for Kyle, review before publishing)

Prepared 2026-12-16. This file records where the decoder came from and why the
repository keeps GPL-3.0-or-later. Delete it before publishing if you prefer.

## What the sources say

* `ml/audio_features/TASK_dtg_parser.md` (the brief for the 2026-11-27 decoder session):
  * "Official PDFs and MATLAB toolboxes are for implementation reference."
  * "Reuse the Rice/Golomb + predictor core (and `crc16.m`) as a starting point."
  * "Adapt `x3decodeframe` / `x3uncompress` / Rice unpacking from `x3toolbox` (or the
    psiphi75 ports) to each `0x0030` payload."
  * "GPLv3 is the natural license (all official DTAG / X3 tools are GPL-3)."
* `FORMAT_NOTES.md` (now FORMAT.md): the format was worked out from the archives "with the
  X3 paper and the `x3toolbox` / `tagmatlab` sources as hints."
* `README.md` of the original folder: "No code from those toolboxes is included here;
  `makecuetab.m` and `swvread.m` were used to work out the expected output formats."

## What the code shows

* The code is numba/numpy Python with its own byte-level bit reader. It does not follow the
  structure, state handling or naming of the MATLAB toolbox (`bunpackv.m` / `bunpackrice.m`
  work on 16-bit word streams with a saved bit pointer).
* The CRC is CRC-16/MCRF4XX (reflected 0x1021). FORMAT notes say explicitly that this is
  *not* the unreflected CCITT CRC of `x3toolbox/crc16.m`, so the CRC was not taken from it.
* The early-X3 codec differs from the published X3 in block length (25 vs 20), number of
  Rice codes (one vs three), block-type bits (1 vs 2), sign mapping, sub-frame tags and
  per-chunk restart. Those differences had to be found in the data.
* The `.dtg` container (file header, 270,336-byte flash blocks, abandoned blocks) is not
  described in `x3toolbox` or `tagmatlab`. `readingd2files.pdf` (Mark Johnson, 2008, 3 pages)
  only explains how to run `ffsrdall.exe` and which output files it writes (.SWV, .WAV,
  .TXT, tagidlog.txt, and the 1-sample overlap check between chips). It has no byte layout.

## Conclusion

The decoder looks like an independent reimplementation informed by the X3 paper and by
reading the GPL toolbox sources and docs, not a translation of toolbox code. Whether the
authoring session copied any toolbox code cannot be proven from the files alone, because
the brief suggested adapting it and the notes say the sources were used "as hints".

GPL-3.0-or-later is kept. It is safe either way, it is what the original folder already
declared, and it matches the draft note to the dataset authors, which describes the decoder
as GPL-3.0. Switching to MIT would only be reasonable if Kyle confirms no toolbox code was
adapted.
