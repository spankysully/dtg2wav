# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""Command line interface: unpack one deployment (or a tree of deployments)."""
import argparse
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from . import __version__


def split_chip_name(base):
    """'oo09_247a011' -> ('oo09_247a', '011');  'oo10_265m05' -> ('oo10_265m', '05')."""
    m = re.match(r"^(.*?[A-Za-z])(\d{1,3})$", base)
    if not m:
        return base, ""
    return m.group(1), m.group(2)


def find_deployments(inputs):
    """Map deployment name -> sorted list of chip paths."""
    files = []
    for inp in inputs:
        if os.path.isdir(inp):
            found = sorted(glob.glob(os.path.join(inp, "*.dtg")))
            if not found:
                found = sorted(glob.glob(os.path.join(inp, "**", "*.dtg"), recursive=True))
            files += found
        else:
            hits = sorted(glob.glob(inp))
            files += hits if hits else [inp]
    deps = {}
    for f in files:
        if not os.path.isfile(f):
            raise SystemExit(f"dtg2wav: no such file: {f}")
        dep, chip = split_chip_name(os.path.splitext(os.path.basename(f))[0])
        deps.setdefault(dep, []).append((int(chip) if chip else 0, f))
    return {d: [f for _, f in sorted(v)] for d, v in sorted(deps.items())}


def _work(args):
    path, outdir, wa, ws = args
    try:
        from .unpack import unpack_chip
        return path, unpack_chip(path, outdir, wa, ws), None
    except Exception as e:      # keep going with the other chips
        import traceback
        return path, None, f"{type(e).__name__}: {e}\n{traceback.format_exc()}"


def _fmt(v):
    return "n/a" if v is None else str(v)


def write_deployment_log(dep, outdir, results, failures):
    """<tagid>log.txt: errors and first/last audio samples of every chip."""
    lines = []
    w = lines.append
    w(f"{dep}: DTAG-2 unpack log written by dtg2wav {__version__}")
    w(time.strftime("generated %Y-%m-%d %H:%M:%S"))
    w("")
    tot_s = tot_frames = 0
    tot_err = {}
    prev = None
    summary = dict(deployment=dep, chips=[], boundary=[])
    for r in results:
        a, s = r["audio"], r["sensor"]
        w(f"=== chip {r['chip']}  ({r['size']} bytes, tag {r['tag_id']}, header date {r['date']})")
        w(f"  flash blocks {r['first_block']}..{r['last_block']} ({r['nblocks']} in file), "
          f"tag clock {r.get('rtc_first', 'n/a')} .. {r.get('rtc_last', 'n/a')}")
        for k, bn, why in r["bad_blocks"]:
            w(f"  skipped file block {k}: {why}")
        for n in r["notes"]:
            w(f"  note: {n}")
        w(f"  chunks: {r['nchunks']}   unparsed tail: {r['tail_bytes']} bytes "
          f"({r['tail_non_ff']} not 0xFF)")
        w(f"  AUDIO  fs {a['fs']} Hz, {a['channels']} ch, {a['good_chunks']}/{a['chunks']} chunks, "
          f"{a['samples']} samples = {a['seconds']:.3f} s, "
          f"measured fs {a['fs_measured']:.3f} Hz, compression {a['compression']:.3f}"
          if a["good_chunks"] else "  AUDIO  no decodable audio")
        if a["good_chunks"]:
            w(f"         time stamps {a['t_first_ms']} .. {a['t_last_ms']} ms, "
              f"sub-frames per chunk {a['subframes_per_chunk']}")
            w(f"         first audio sample(s): {a['first_sample']}")
            w(f"         last audio sample(s):  {a['last_sample']}")
            w(f"         bad matches between consecutive chunks: {a['bad_matches']}"
              + (f" (chunks {a['bad_match_chunks'][:10]}...)" if a["bad_matches"] else ""))
        w(f"  SENSOR fs {s['fs']:g} Hz, {s['channels']} ch, {s['chunks']} chunks, "
          f"{s['samples']} samples = {s['seconds']:.3f} s"
          + (f", time stamps {s['t_first_ms']} .. {s['t_last_ms']} ms" if s["chunks"] else ""))
        if r["unknown_types"]:
            w(f"  unknown chunk types (ignored): {r['unknown_types']}")
        if not r["errors"]:
            w("  no chunk errors")
        for e in r["errors"]:
            extra = f", {e['skipped']} bytes skipped" if e["skipped"] else ""
            lastc = " (last chunk of chip: cut off by the chip change / end of recording)" if e["last"] else ""
            w(f"  BAD CHUNK {e['chunk']} in block {e['block']}: {e['text']} "
              f"(id {e['id']}, t={e['time_ms']} ms{extra}){lastc}")
        for k, v in r["error_counts"].items():
            tot_err[k] = tot_err.get(k, 0) + v
        if prev is not None and prev["audio"]["last_sample"] is not None and a["first_sample"] is not None:
            pl, cf = prev["audio"]["last_sample"], a["first_sample"]
            n = min(len(pl), len(cf))
            dt = a["t_first_ms"] - prev["audio"]["t_last_ms"]
            exp = 1000.0 * prev["audio"]["last_chunk_samples"] / max(prev["audio"]["fs"], 1)
            if pl[:n] == cf[:n]:
                verdict = "MATCH"
            elif abs(dt - exp) > 2:
                verdict = (f"BAD MATCH (time step {dt} ms instead of ~{exp:.1f} ms: "
                           "chunk(s) missing at the chip boundary)")
            elif len(pl) != len(cf):
                verdict = "BAD MATCH (channel count changes: mono/stereo changeover)"
            else:
                verdict = "BAD MATCH"
            w(f"  chip boundary {prev['chip']} -> {r['chip']}: last {pl} / first {cf}: {verdict}")
            summary["boundary"].append(dict(a=prev["chip"], b=r["chip"], last=pl, first=cf, verdict=verdict))
        w("")
        tot_s += a["samples"]
        tot_frames += a["wav_frames"]
        summary["chips"].append(r)
        prev = r
    for path, msg in failures:
        w(f"=== FAILED {path}")
        w("  " + msg.replace("\n", "\n  "))
        w("")
    w("=== SUMMARY")
    if results:
        fs = results[0]["audio"]["fs"] or 1
        ssum = sum(r["sensor"]["samples"] for r in results)
        sfs = results[0]["sensor"]["fs"] or 1
        w(f"  chips: {len(results)}   audio: {tot_s} samples = {tot_s / fs:.3f} s at {fs} Hz "
          f"(WAV frames incl. per-chip overlap sample: {tot_frames})")
        w(f"  sensor: {ssum} samples = {ssum / sfs:.3f} s at {sfs:g} Hz")
        a0 = next((r["audio"] for r in results if r["audio"]["good_chunks"]), None)
        a1 = next((r["audio"] for r in reversed(results) if r["audio"]["good_chunks"]), None)
        if a0 and a1:
            span = (a1["t_last_ms"] - a0["t_first_ms"]) / 1000.0 + a1["last_chunk_samples"] / fs
            w(f"  audio time stamps span {span:.3f} s")
            summary["audio_span_s"] = span
        summary.update(audio_samples=tot_s, audio_seconds=tot_s / fs, audio_fs=fs,
                       sensor_samples=ssum, sensor_seconds=ssum / sfs, sensor_fs=sfs)
    w("  chunk errors: " + (", ".join(f"{v} x {k}" for k, v in tot_err.items()) if tot_err else "none"))
    w(f"  bad matches inside chips: {sum(r['audio']['bad_matches'] for r in results)}")
    summary["error_counts"] = tot_err
    summary["failures"] = [p for p, _ in failures]
    with open(os.path.join(outdir, dep + "log.txt"), "w", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="dtg2wav",
        description="Unpack DTAG-2 (and, experimentally, DTAG-3) .dtg archives to .wav (audio), .swv (sensors) and .txt (chunk log).")
    ap.add_argument("inputs", nargs="*", metavar="INPUT",
                    help="deployment directory, a .dtg file, a glob of chips, or a directory tree "
                         "(same as --input)")
    ap.add_argument("--input", "-i", nargs="+", default=None,
                    help="deployment directory, a .dtg file, a glob of chips, or a directory tree")
    ap.add_argument("--output", "-o", required=True,
                    help="output directory (for several deployments: one sub-directory each)")
    ap.add_argument("--jobs", "-j", type=int, default=1, help="chips to decode in parallel")
    ap.add_argument("--no-audio", action="store_true", help="do not write .wav files")
    ap.add_argument("--no-sensors", action="store_true", help="do not write .swv files")
    ap.add_argument("--overwrite", action="store_true", help="redo chips that are already unpacked")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    inputs = list(args.inputs) + list(args.input or [])
    if not inputs:
        ap.error("no input given: pass INPUT arguments or --input")

    deps = find_deployments(inputs)
    if not deps:
        raise SystemExit("dtg2wav: no .dtg files found")
    # DTAG-3 ("DTAG 3.0") chips go through the experimental dtag3 path
    from . import dtag3
    d3 = {d: c for d, c in deps.items() if c and dtag3.is_dtag3(c[0])}
    for dep in d3:
        deps.pop(dep)
    multi = len(deps) + len(d3) > 1
    for dep, chips in d3.items():
        outdir = os.path.join(args.output, dep) if multi else args.output
        meta = os.path.join(outdir, "_dtg2wav")
        os.makedirs(meta, exist_ok=True)
        print(f"dtg2wav {__version__}: {dep}: {len(chips)} DTAG-3 chip(s) "
              "(d3read.exe-compatible decoder)", flush=True)
        for c in chips:
            base = os.path.splitext(os.path.basename(c))[0]
            st = dtag3.unpack_chip3(c, outdir, not args.no_audio, not args.no_sensors)
            with open(os.path.join(meta, base + ".json"), "w") as f:
                json.dump(st, f, indent=1, default=str)
            print(f"  {base}: {st['chunks']} chunks ({st['bad_hdr_chunks']} bad header, "
                  f"{st['bad_crc_chunks']} bad data CRC), {st['x3_failed']} X3 chunks zeroed, "
                  f"{len(st['gap_fills'])} gaps filled, outputs {st['outputs']}", flush=True)
    if not deps:
        return 0
    jobs = []
    state = {}
    for dep, chips in deps.items():
        outdir = os.path.join(args.output, dep) if multi else args.output
        meta = os.path.join(outdir, "_dtg2wav")
        os.makedirs(meta, exist_ok=True)
        state[dep] = dict(outdir=outdir, meta=meta, chips=chips, results={}, failures=[])
        for c in chips:
            base = os.path.splitext(os.path.basename(c))[0]
            jf = os.path.join(meta, base + ".json")
            if not args.overwrite and os.path.exists(jf):
                with open(jf) as f:
                    state[dep]["results"][c] = json.load(f)
                continue
            jobs.append((dep, (c, outdir, not args.no_audio, not args.no_sensors)))
    print(f"dtg2wav {__version__}: {len(deps)} deployment(s), "
          f"{sum(len(v) for v in deps.values())} chip(s), {len(jobs)} to decode", flush=True)

    def done(dep, path, res, errmsg):
        st = state[dep]
        if errmsg:
            st["failures"].append((path, errmsg))
            print(f"  FAILED {path}: {errmsg.splitlines()[0]}", flush=True)
            return
        st["results"][path] = res
        with open(os.path.join(st["meta"], res["chip"] + ".json"), "w") as f:
            json.dump(res, f, indent=1)
        a = res["audio"]
        print(f"  {res['chip']}: audio {a['seconds']:.1f} s @ {a['fs']} Hz x{a['channels']}, "
              f"sensor {res['sensor']['samples']} samples, errors {res['error_counts'] or 'none'}, "
              f"{res['elapsed_s']} s", flush=True)

    if args.jobs > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as ex:
            futs = {ex.submit(_work, j): dep for dep, j in jobs}
            for fut in as_completed(futs):
                done(futs[fut], *fut.result())
    else:
        for dep, j in jobs:
            done(dep, *_work(j))

    rc = 0
    for dep, st in state.items():
        results = [st["results"][c] for c in st["chips"] if c in st["results"]]
        summary = write_deployment_log(dep, st["outdir"], results, st["failures"])
        with open(os.path.join(st["meta"], "summary.json"), "w") as f:
            json.dump(summary, f, indent=1)
        if st["failures"]:
            rc = 1
        print(f"{dep}: {summary.get('audio_seconds', 0):.1f} s audio, "
              f"errors {summary['error_counts'] or 'none'}, log {os.path.join(st['outdir'], dep + 'log.txt')}",
              flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
