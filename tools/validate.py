"""Check dtg2wav output against the calibrated prh files.

usage: python tools/validate.py DECODED_ROOT MOVEMENT_DIR [PLOT_DIR]

For every deployment under DECODED_ROOT: audio duration vs the dive table (max TT end
cue) and the prh record length, and the correlation of the decoded pressure channel with
prh depth.  Writes validation.csv / validation.md into DECODED_ROOT.
"""
import glob
import json
import os
import struct
import sys

import numpy as np
import scipy.io


def read_swv(fn):
    with open(fn, "rb") as f:
        h = f.read(44)
        nch = struct.unpack("<H", h[22:24])[0]
        return np.frombuffer(f.read(), dtype="<i2").reshape(-1, nch)


def loadmat(fn):
    try:
        return scipy.io.loadmat(fn, variable_names=["p", "fs", "TT"])
    except NotImplementedError:
        import h5py
        with h5py.File(fn, "r") as f:
            return {k: np.array(f[k]).T for k in ("p", "fs", "TT")}


def main(root, movement, plotdir=None):
    rows = []
    for sj in sorted(glob.glob(os.path.join(root, "*", "_dtg2wav", "summary.json"))):
        dep = os.path.basename(os.path.dirname(os.path.dirname(sj)))
        with open(sj) as f:
            S = json.load(f)
        r = dict(deployment=dep, chips=len(S["chips"]), fs=S.get("audio_fs"),
                 audio_s=round(S.get("audio_seconds", 0), 1),
                 span_s=round(S.get("audio_span_s", 0), 1),
                 sensor_s=round(S.get("sensor_seconds", 0), 1),
                 errors=sum(S["error_counts"].values()),
                 mid_chip_errors=sum(1 for c in S["chips"] for e in c["errors"] if not e["last"]),
                 bad_matches=sum(c["audio"]["bad_matches"] for c in S["chips"]),
                 boundaries_ok=sum(b["verdict"] == "MATCH" for b in S["boundary"]),
                 boundaries=len(S["boundary"]), failures=len(S["failures"]))
        mf = os.path.join(movement, dep + "prh50.mat")
        if os.path.exists(mf):
            m = loadmat(mf)
            p = np.asarray(m["p"], dtype=float).ravel()
            fs = float(np.asarray(m["fs"]).ravel()[0])
            TT = np.asarray(m["TT"], dtype=float)
            r["prh_s"] = round(len(p) / fs, 1)
            r["tt_max_end_s"] = round(float(np.nanmax(TT[:, 1])), 1) if TT.size else float("nan")
            r["dur_ge_tt"] = bool(r["audio_s"] >= r["tt_max_end_s"])
            # put the sensor samples on the tag's time grid using the chunk time
            # stamps in the .txt logs, so missing stretches stay missing (NaN)
            parts, times = [], []
            for c in S["chips"]:
                if not c["sensor"]["samples"]:
                    continue
                parts.append(read_swv(os.path.join(root, dep, c["chip"] + ".swv"))[:, 6])
                L = np.loadtxt(os.path.join(root, dep, c["chip"] + ".txt"), comments="%", dtype=np.int64)
                k = (L[:, 0] == 32) & (L[:, 1] == 0) & (L[:, 5] == 0)
                per = int(round(1000.0 / c["sensor"]["fs"]))
                times.append((L[k, 4][:, None] + per * np.arange(L[k, 3][0])[None, :]).ravel())
            raw = np.concatenate(parts).astype(float)
            tms = np.concatenate(times)
            gi = np.round((tms - tms[0]) / (1000.0 / fs)).astype(np.int64)
            pr = np.full(gi[-1] + 1, np.nan)
            pr[gi] = raw
            r["swv_n"], r["prh_n"] = len(raw), len(p)
            r["missing_sensor_s"] = round((len(pr) - len(raw)) / fs, 1)
            # the prh file may be a cropped part of the record: find its offset
            off = 0
            if abs(len(pr) - len(p)) > fs:
                best = -2.0
                okp = np.isfinite(p)
                for step, rng in ((25, None), (1, 30)):
                    cand = range(0, max(1, len(pr) - len(p) + 1), step) if rng is None else                         range(max(0, off - rng), min(len(pr) - len(p), off + rng) + 1)
                    for o in cand:
                        seg = pr[o:o + len(p)]
                        ok = okp & np.isfinite(seg)
                        c_ = np.corrcoef(seg[ok], p[ok])[0, 1]
                        if c_ > best:
                            best, off = c_, o
            r["prh_offset_s"] = round(off / fs, 2)
            n = min(len(pr) - off, len(p))
            pr = pr[off:off + n]
            ok = np.isfinite(p[:n]) & np.isfinite(pr)
            r["depth_corr"] = round(float(np.corrcoef(pr[ok], p[:n][ok])[0, 1]), 5)
            if plotdir:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                k = np.polyfit(pr[ok], p[:n][ok], 1)
                fig, ax = plt.subplots(figsize=(11, 4))
                t = np.arange(n) / fs
                ax.plot(t, p[:n], lw=.8, label="prh50 p (m)")
                ax.plot(t, np.polyval(k, pr), lw=.6, ls="--", label=".swv ch7, linear fit")
                ax.invert_yaxis()
                ax.set_title(f"{dep}: decoded pressure vs prh depth, r = {r['depth_corr']}")
                ax.set_xlabel("s since tag-on")
                ax.legend()
                fig.tight_layout()
                fig.savefig(os.path.join(plotdir, dep + "_depth.png"), dpi=90)
                plt.close(fig)
        rows.append(r)
        print(r, flush=True)
    cols = ["deployment", "chips", "fs", "audio_s", "span_s", "prh_s", "tt_max_end_s", "dur_ge_tt",
            "sensor_s", "swv_n", "prh_n", "missing_sensor_s", "prh_offset_s", "depth_corr", "errors", "mid_chip_errors", "bad_matches",
            "boundaries_ok", "boundaries", "failures"]
    with open(os.path.join(root, "validation.csv"), "w", newline="\n") as f:
        f.write(",".join(cols) + "\n")
        for r in rows:
            f.write(",".join(str(r.get(c, "")) for c in cols) + "\n")
    with open(os.path.join(root, "validation.md"), "w", newline="\n") as f:
        f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
        for r in rows:
            f.write("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
