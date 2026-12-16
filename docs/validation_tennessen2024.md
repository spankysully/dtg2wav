# Validation on the Tennessen et al. 2024 DTAG-2 dataset

Produced on 2026-11-27 by `tools/validate.py` from the dtg2wav 0.1.0 run over all
25 deployments (165 chips). Each deployment is compared with its calibrated
`*prh50.mat` file and dive table (`TT`) from the same dataset
(Zenodo 10.5281/zenodo.13308835, CC-BY-4.0).

Columns: chips; audio sample rate (Hz); decoded audio (s); time-stamp span (s); prh record
length (s); max dive end cue (s); whether decoded duration >= max dive end cue; sensor
duration (s); sensor samples in the .swv and in the prh file; missing sensor seconds;
offset of the prh file in the record (s); correlation of decoded pressure with prh depth;
chunk errors (all, and mid-chip only); bad matches; chip boundaries matching / total;
failed chips.

| deployment | chips | fs | audio_s | span_s | prh_s | tt_max_end_s | dur_ge_tt | sensor_s | swv_n | prh_n | missing_sensor_s | prh_offset_s | depth_corr | errors | mid_chip_errors | bad_matches | boundaries_ok | boundaries | failures |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| oo09_234a | 4 | 96000 | 16464.4 | 16464.4 | 16464.2 | 14088.8 | True | 16464.2 | 823210 | 823210 | 0.0 | 0.0 | 0.99999 | 1 | 0 | 0 | 3 | 3 | 0 |
| oo09_235a | 4 | 96000 | 19126.7 | 19126.8 | 19126.6 | 18778.6 | True | 19126.6 | 956330 | 956330 | 0.0 | 0.0 | 1.0 | 11 | 10 | 0 | 3 | 3 | 0 |
| oo09_237c | 2 | 96000 | 4930.1 | 4930.1 | 4930.0 | 4141.4 | True | 4930.0 | 246500 | 246500 | 0.0 | 0.0 | 0.99999 | 1 | 0 | 0 | 1 | 1 | 0 |
| oo09_237d | 4 | 96000 | 12110.3 | 12110.3 | 12110.0 | 11807.2 | True | 12110.0 | 605500 | 605500 | 0.0 | 0.0 | 1.0 | 2 | 1 | 0 | 3 | 3 | 0 |
| oo09_239a | 2 | 96000 | 8052.2 | 8052.2 | 8052.0 | 7728.8 | True | 8052.0 | 402600 | 402600 | 0.0 | 0.0 | 0.99975 | 2 | 1 | 0 | 1 | 1 | 0 |
| oo09_240a | 4 | 96000 | 17073.7 | 17073.7 | 17073.6 | 13096.2 | True | 17073.6 | 853680 | 853680 | 0.0 | 0.0 | 1.0 | 3 | 2 | 0 | 3 | 3 | 0 |
| oo09_244a | 4 | 96000 | 15853.6 | 15853.6 | 15853.4 | 15093.8 | True | 15853.4 | 792670 | 792670 | 0.0 | 0.0 | 1.0 | 1 | 0 | 0 | 3 | 3 | 0 |
| oo09_245b | 2 | 96000 | 6041.1 | 6041.1 | 6041.0 | 5481.8 | True | 6041.0 | 302050 | 302050 | 0.0 | 0.0 | 1.0 | 1 | 0 | 0 | 1 | 1 | 0 |
| oo09_247a | 2 | 96000 | 4978.2 | 4978.2 | 4978.0 | 4531.0 | True | 4978.0 | 248900 | 248900 | 0.0 | 0.0 | 0.99998 | 2 | 1 | 0 | 1 | 1 | 0 |
| oo10_256a | 15 | 192000 | 27034.7 | 27629.6 | 27629.4 | 27269.2 | False | 27034.6 | 1351730 | 1381470 | 594.8 | 0.0 | 0.99998 | 9 | 8 | 0 | 14 | 14 | 0 |
| oo10_261a | 6 | 192000 | 11953.2 | 11953.2 | 11953.0 | 11586.6 | True | 11953.0 | 597650 | 597650 | 0.0 | 0.0 | 0.99999 | 3 | 2 | 0 | 5 | 5 | 0 |
| oo10_261m | 6 | 192000 | 12405.2 | 12405.2 | 12405.0 | 2558.8 | True | 12405.0 | 620250 | 620250 | 0.0 | 0.0 | 0.9997 | 2 | 1 | 0 | 5 | 5 | 0 |
| oo10_264m | 12 | 192000 | 22728.1 | 22728.1 | 22728.0 | 9739.2 | True | 22728.0 | 1136400 | 1136400 | 0.0 | 0.0 | 0.99979 | 5 | 4 | 0 | 11 | 11 | 0 |
| oo10_265a | 6 | 192000 | 11024.2 | 11024.2 | 11024.0 | 10525.0 | True | 11024.0 | 551200 | 551200 | 0.0 | 0.0 | 1.0 | 2 | 1 | 0 | 5 | 5 | 0 |
| oo10_265m | 14 | 192000 | 26102.6 | 26102.6 | 26102.4 | 22537.6 | True | 26102.4 | 1305120 | 1305120 | 0.0 | 0.0 | 1.0 | 2 | 1 | 0 | 13 | 13 | 0 |
| oo11_224a | 9 | 192000 | 17889.2 | 17889.2 | 17889.0 | 7637.4 | True | 17889.0 | 894450 | 894450 | 0.0 | 0.0 | 0.99727 | 2 | 1 | 0 | 8 | 8 | 0 |
| oo11_224b | 3 | 192000 | 3202.0 | 3202.0 | 1165.8 | 1120.4 | True | 3201.8 | 160090 | 58291 | 0.0 | 1028.58 | 0.99719 | 2 | 1 | 0 | 2 | 2 | 0 |
| oo11_244a | 6 | 192000 | 10522.2 | 10522.2 | 10522.0 | 10273.0 | True | 10522.0 | 526100 | 526100 | 0.0 | 0.0 | 0.99991 | 1 | 0 | 0 | 5 | 5 | 0 |
| oo11_244b | 3 | 192000 | 4704.1 | 4704.1 | 4703.8 | 3414.0 | True | 4703.8 | 235190 | 235190 | 0.0 | 0.0 | 0.99994 | 1 | 0 | 0 | 2 | 2 | 0 |
| oo11_245a | 21 | 192000 | 42734.6 | 42734.7 | 42734.4 | 42281.6 | True | 42734.4 | 2136720 | 2136720 | 0.0 | 0.0 | 0.99991 | 23 | 22 | 0 | 20 | 20 | 0 |
| oo11_246a | 9 | 192000 | 14175.2 | 14175.2 | 14175.0 | 13719.0 | True | 14175.0 | 708750 | 708750 | 0.0 | 0.0 | 0.99986 | 7 | 6 | 0 | 8 | 8 | 0 |
| oo11_248a | 1 | 192000 | 1984.0 | 1984.0 | 1983.8 | 1614.0 | True | 1983.8 | 99190 | 99190 | 0.0 | 0.0 | 0.99945 | 1 | 0 | 0 | 0 | 0 | 0 |
| oo11_248b | 7 | 192000 | 11112.2 | 11112.2 | 10667.8 | 10615.8 | True | 11112.0 | 555600 | 533391 | 0.0 | 261.18 | 0.9924 | 1 | 0 | 0 | 6 | 6 | 0 |
| oo14_263m | 15 | 192000 | 27714.4 | 27714.4 | 27714.2 | 23640.8 | True | 27714.2 | 1385710 | 1385710 | 0.0 | 0.0 | 1.0 | 3 | 2 | 0 | 14 | 14 | 0 |
| oo14_264m | 4 | 192000 | 8187.7 | 8187.7 | 8187.4 | 2946.6 | True | 8187.4 | 409370 | 409370 | 0.0 | 0.0 | 0.99898 | 0 | 0 | 0 | 3 | 3 | 0 |

Notes from the original README:

* `oo10_256a`: two stretches are blank in the source files (all-zero flash blocks, not a
  decoding problem): 205 blocks in chip 014 (190.4 s) and 433 blocks in chip 033 (404.4 s).
  The decoded audio is therefore 594.8 s shorter than the time-stamp span, which is the one
  place the "duration >= max dive end cue" test is not met.
* `oo11_224b`, `oo11_248b`: the prh file covers only part of the tag record. The correlation
  is at the best-fitting offset (1028.58 s and 261.18 s into the record).
