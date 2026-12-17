# dtg2wav

Open-source unpacker for **DTAG-2 and DTAG-3 `.dtg` archives**, the raw files written by DTAG
sound and movement tags. The original unpacker, `ffsrdall.exe` (Mark Johnson,
Soundtags), is no longer distributed. `dtg2wav` is written in pure Python with
[numba](https://numba.pydata.org/).

For every chip it writes the same kinds of files that `ffsrdall` wrote:

| file | content |
|---|---|
| `<chip>.wav` | hydrophone audio, 16-bit PCM, all channels, native sample rate |
| `<chip>.swv` | sensor data in a WAV container: 12 channels of raw ADC counts in the order `swvread.m` expects (`ax ay az mx my mz press temp sws vb mb pb`) |
| `<chip>.txt` | chunk log, one row per chunk: `id config bytes samples kpps error` (the six columns `makecuetab.m` reads) |
| `<deployment>log.txt` | deployment log: every bad chunk with its block number and reason (bad header CRC / bad data CRC), the first and last audio sample of each chip, and the chip-to-chip overlap check |

It also writes `_dtg2wav/<chip>.json` and `_dtg2wav/summary.json` with the same numbers in
machine-readable form.

The container and codec were reverse-engineered from the data. [FORMAT.md](FORMAT.md) (DTAG-2) and [FORMAT_DTAG3.md](FORMAT_DTAG3.md) (DTAG-3)
describe the `.dtg` layouts as the code understands them.

We're releasing this openly in the hope it helps researchers and teams working on interspecies communication, including entrants to the XPRIZE Interspecies Communication challenge, get at decades of archived DTAG recordings.

## Install

Needs Python 3.9 or newer. `numpy` and `numba` are installed automatically.

```
pip install dtg2wav          # once published on PyPI
# or, from a checkout of this repository:
pip install .
```

## Usage

```
dtg2wav in.dtg -o out/
```

`INPUT` can be a single `.dtg` file, a deployment folder, a glob of chips, or a folder
tree. You can give several inputs. With more than one deployment, the output goes to
`<output>/<deployment>/`. The older `--input`/`-i` form still works:

```
dtg2wav deployment_folder/ -o decoded/deployment_folder/
dtg2wav --input archive_root/ --output decoded/ --jobs 5
```

Options:

| option | meaning |
|---|---|
| `-o`, `--output DIR` | output directory (required) |
| `-j`, `--jobs N` | decode N chips in parallel (default 1) |
| `--no-audio` | do not write `.wav` files |
| `--no-sensors` | do not write `.swv` files |
| `--overwrite` | redo chips that already have a `_dtg2wav/<chip>.json` (otherwise they are skipped, so an interrupted run can simply be restarted) |
| `--version` | print the version |

Source `.dtg` files are only opened for reading. Each chip is read into memory (about
0.5 GB for a full chip), and its WAV is streamed out. Outputs are written as `*.part`
and renamed when complete. A full 528 MiB chip becomes roughly 1.6 GB of WAV.

Two helper scripts are in `tools/` (not installed with the package):

* `python tools/manifest.py DECODED_ROOT` writes `decoded_manifest.csv`, one row per chip.
* `python tools/validate.py DECODED_ROOT MOVEMENT_DIR [PLOT_DIR]` compares the output
  with calibrated `*prh50.mat` files (needs `scipy`, plus `matplotlib` for plots).

## How it works

1. It strips the 26-byte file header and the 16-byte header of every 270,336-byte flash
   block, checks each block-header CRC, and drops abandoned flash blocks.
2. It walks the chunk stream (`A9 51` sync, 16-byte header) and checks the header CRC and
   the data CRC of every chunk. After a bad header it searches for the next header whose
   CRC is good. Chunks with errors are logged and left out of the `.wav` / `.swv`, which is
   what the `makecuetab.m` sample accounting assumes.
3. It decodes audio chunks. The codec is an early form of X3: first-difference prediction,
   one Rice code, and fixed-word-length and raw fallback blocks. Decoding is lossless and is
   checked against the stream itself, because every chunk repeats the last sample of the
   previous chunk. The decoder counts the places where that sample disagrees ("bad matches").
4. It copies sensor chunks to the `.swv` unchanged apart from byte order.

The audio sampling rate, channel count and codec block length come from the configuration
chunk at the start of each chip. The rate is cross-checked against the chunk time stamps,
and both are printed in the log.

## Tested on

* **DTAG-2** (file magic `DTAG 2.0`) and **DTAG-3** (file magic `DTAG 3.0`). DTAG-1 and DTAG-4 files are not supported.
* **DTAG-3 validation:** byte-identical `.wav` and `.swv` output to St Andrews `d3read.exe` 1.1 on a real chip (Videsen et al. 2017, `mn238b002.dtg`, 2 h 18 min of 120 kHz stereo audio plus 80-channel 20 Hz sensors); see [docs/validation_dtag3_videsen2017.md](docs/validation_dtag3_videsen2017.md).
* The public Tennessen et al. 2024 northern resident killer whale dataset: 165 chips from
  25 deployments, recorded in 2009-2014 on 6 different tags. The 2009 deployments are
  96 kHz and the 2010-2014 deployments are 192 kHz. All are 2-channel, 16-bit audio with
  50 Hz, 12-channel sensors.
* Run of 2026-11-27 with version 0.1.0 over all 165 chips (82.9 GB of `.dtg`):
  * **165 / 165 chips decoded**, 99.47 hours of audio, 234.8 GB of WAV.
  * Every chip walks to the end. What is left is erased flash only (0 bytes that are not
    0xFF across the corpus), and there were no unknown chunk types.
  * **Lossless check:** 65,234,896 audio chunks decoded, each ending on exactly the sample
    that the next chunk stores raw: **0 bad matches**, 0 undecodable chunks.
  * **Chip continuity:** 140 / 140 chip-to-chip joins have matching overlap samples.
  * **CRC log:** 88 chunks rejected (85 bad data CRC, 2 bad header CRC, 1 truncated). 24 of
    them are the cut-off last chunk of a chip, and 64 are mid-chip.
  * **Sensors:** sample counts equal the prh files exactly wherever the prh file covers the
    whole record. Decoded pressure against calibrated prh depth gives r >= 0.992 for every
    deployment (>= 0.997 for 24 of 25).

The per-deployment table is in [docs/validation_tennessen2024.md](docs/validation_tennessen2024.md).

## Tests

```
pip install -e ".[test]"
pytest
```

The golden tests decode two small fixtures, each the first 8 flash blocks (2.2 MB) of one
chip: `oo09_247a012` (96 kHz, 2009) and `oo11_248b011` (192 kHz, 2011). They check that the
`.wav`, `.swv`, `.txt` and log outputs match the original run. To also test a complete chip,
download `oo09_247a012.dtg` from
[Zenodo 13333019](https://doi.org/10.5281/zenodo.13333019) and run
`DTG2WAV_FULL_CHIP=/path/to/oo09_247a012.dtg pytest`.

## Known limitations

* Reverse-engineered from one tag generation and one recording setup (96/192 kHz,
  2 channels, 16 bit, 50 Hz sensors). Several header fields and most configuration words
  are not understood (listed in FORMAT.md). Other configurations may need work.
* Mono/stereo "Conditional" recording does not occur in this dataset. The decoder accepts a
  varying number of channels per chunk (missing channels are written as zeros), but that
  path has never seen real data.
* The `.txt` log reproduces the six columns `makecuetab.m` reads. The exact text layout and
  the `config` codes of the original `ffsrdall` log are unknown (`dtagfilesystem.doc`
  could not be found). Here `config` is 1 for configuration chunks and otherwise the raw
  flag byte (0 in all of this data). The error codes are dtg2wav's own:
  1 bad header CRC, 2 bad data CRC, 3 undecodable payload, 4 truncated chunk.
* The first frame of each `.wav` is the overlap sample (the last sample of the previous
  chip), so a chip's WAV has `sum(samples) + 1` frames. Whether `ffsrdall` kept that
  sample in the WAV is not known. Drop the first frame of every chip after the first when
  concatenating.
* No `.pk` files: nothing in the `.dtg` stream corresponds to one.
* The block time stamps give the tag's real-time clock, printed in the log as "tag clock".
  The files do not say which time zone the clock was set to.
* There is no bit-exact comparison against `ffsrdall` output, because no `ffsrdall`
  output for these deployments was available.
* A `.dtg` cut short in the middle of a flash block (for example a partial download) is not
  a supported input.

## Citing

If you use dtg2wav, please cite it (see [CITATION.cff](CITATION.cff)):

> Sullivan, K. (2026). *dtg2wav: an open-source decoder for DTAG-2 .dtg
> archives* (Version 0.1.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25280808

## Credits and data

**Data.** The test fixtures and the validation results come from:

> Tennessen, J. B., Holt, M. M. & Wright, B. M. (2024). *Males miss and females forgo:
> auditory masking from vessel noise impairs foraging efficiency and success in killer
> whales* [Data set]. Zenodo. (Creators as listed on the Zenodo records.)
>
> Tennessen, J. B. et al. (2024). Males miss and females forgo: Auditory masking from
> vessel noise impairs foraging efficiency and success in killer whales. *Global Change
> Biology*.

* DTAG archives, 2009-2010: https://doi.org/10.5281/zenodo.13333019
* DTAG archives, 2011-2014: https://doi.org/10.5281/zenodo.13328931
* Movement and foraging tables: https://doi.org/10.5281/zenodo.13308835

The dataset is licensed CC-BY-4.0. The fixtures in `tests/fixtures/` are unmodified
leading portions of two of its `.dtg` files, redistributed under CC-BY-4.0 with this credit.

**DTAG and X3.** DTAG tags, the `.dtg` format, `ffsrdall` and the X3 codec are the work of
Mark Johnson (Woods Hole Oceanographic Institution, later University of St Andrews) and
colleagues:

> Johnson, M., Partan, J., & Hurst, T. (2013). Low complexity lossless compression of
> underwater sound recordings. *J. Acoust. Soc. Am.* 133(3), 1387-1398.
> https://doi.org/10.1121/1.4776206

Soundtags documentation and tools (Mark Johnson, University of St Andrews / WHOI):
`readingd2files.pdf`, `d2tag2whale.pdf`, `x3toolbox`, `tagmatlab`
(https://soundtags.wp.st-andrews.ac.uk/dtags/dtag-toolbox/). No code from those toolboxes
is included here. `makecuetab.m` and `swvread.m` were used to work out the expected output
formats.

This decoder was developed with AI coding assistance (Fable 5.2) and validated byte-for-byte against reference decodes (see [docs/validation_tennessen2024.md](docs/validation_tennessen2024.md)).

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). The test fixtures are data, not code, and remain
CC-BY-4.0 (see Credits).
