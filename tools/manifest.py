"""Write decoded_manifest.csv (one row per chip) from dtg2wav's summary files.

usage: python tools/manifest.py DECODED_ROOT

start_cue_s is the time stamp of the chip's first good audio chunk on the tag's own
millisecond clock (0 = tag start, the same clock the sensor chunks use), so it is the
cue of the chip's first new audio sample.  Frame 0 of each WAV is the overlap sample
one sample period earlier.
missing_audio_s is the time-stamp span of the chip minus the audio actually decoded
(dropped chunks and stretches that are blank in the source file).
"""
import csv
import glob
import json
import os
import re
import sys


def main(root):
    rows = []
    for sj in sorted(glob.glob(os.path.join(root, "*", "_dtg2wav", "summary.json"))):
        depdir = os.path.dirname(os.path.dirname(sj))
        dep = os.path.basename(depdir)
        with open(sj) as f:
            S = json.load(f)
        for c in S["chips"]:
            a = c["audio"]
            m = re.search(r"(\d+)$", c["chip"][len(dep):])
            rows.append(dict(
                deployment=dep, chip=m.group(1) if m else "",
                wav_path=os.path.join(depdir, c["chip"] + ".wav"),
                sample_rate_hz=a["fs"], channels=a["channels"],
                wav_frames=a["wav_frames"], duration_s="%.6f" % (a["wav_frames"] / a["fs"]),
                start_cue_s="" if a["t_first_ms"] is None else "%.3f" % (a["t_first_ms"] / 1000.0),
                end_cue_s="" if a["t_last_ms"] is None else "%.3f" % (
                    a["t_last_ms"] / 1000.0 + a["last_chunk_samples"] / a["fs"]),
                missing_audio_s="%.3f" % max(0.0, (a["t_last_ms"] - a["t_first_ms"]) / 1000.0
                                             + a["last_chunk_samples"] / a["fs"] - a["samples"] / a["fs"]),
                skipped_source_blocks=len(c["bad_blocks"]),
                dropped_audio_chunks=sum(1 for e in c["errors"] if e["id"] in (16, 48)),
                dropped_audio_chunks_mid_chip=sum(1 for e in c["errors"] if e["id"] in (16, 48) and not e["last"]),
                dropped_sensor_chunks=sum(1 for e in c["errors"] if e["id"] == 32),
                bad_matches=a["bad_matches"]))
    out = os.path.join(root, "decoded_manifest.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "rows ->", out)


if __name__ == "__main__":
    main(sys.argv[1])
