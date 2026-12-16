# Test fixtures

Each `.dtg` here is the **first 8 flash blocks** of a chip from the Tennessen et al. 2024
northern resident killer whale DTAG-2 dataset, cut on a flash-block boundary and otherwise
unmodified:

| fixture | source chip | record | rate | size |
|---|---|---|---|---|
| `oo09_247a012/oo09_247a012.dtg` | `oo09_247a012.dtg` (90,832,924 bytes) | Zenodo [10.5281/zenodo.13333019](https://doi.org/10.5281/zenodo.13333019) | 96 kHz, 2009 | 2,162,714 bytes |
| `oo11_248b011/oo11_248b011.dtg` | `oo11_248b011.dtg` (37,306,396 bytes) | Zenodo [10.5281/zenodo.13328931](https://doi.org/10.5281/zenodo.13328931) | 192 kHz, 2011 | 2,162,714 bytes |

The file header of each slice still records the block count of the full chip, so dtg2wav
prints the note "file header says N blocks, file holds 8". The last chunk of each slice is
cut off and logged as a truncated chunk. Both are expected.

Credit: Tennessen, J. B., Holt, M. M. & Wright, B. M. (2024), *Males miss and females forgo:
auditory masking from vessel noise impairs foraging efficiency and success in killer whales*
[Data set], Zenodo. Licensed [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
