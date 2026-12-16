# dtg2wav - open-source decoder for DTAG-2 ".dtg" archives
# Copyright (C) 2026  dtg2wav contributors.  License: GPL-3.0-or-later (see LICENSE)
"""Unpack one chip (.dtg) to .wav / .swv / .txt and collect statistics."""
import os
import time

import numpy as np

from . import codec, container
from .wavio import WavWriter

ERR_TEXT = {codec.ERR_HDR_CRC: "bad header CRC", codec.ERR_DATA_CRC: "bad data CRC",
            codec.ERR_DECODE: "undecodable payload", codec.ERR_TRUNC: "truncated chunk"}
BATCH = 4096


def _words(stream, off, n):
    b = stream[off:off + 2 * n].astype(np.int64)
    return ((b[0::2] << 8) | b[1::2]).tolist()


def _measured_fs(t_ms, ns):
    """Mean sampling rate from chunk time stamps (ms) and sample counts."""
    if len(t_ms) < 3:
        return float("nan")
    dt = float(t_ms[-1] - t_ms[0])
    if dt <= 0:
        return float("nan")
    return 1000.0 * float(np.sum(ns[:-1])) / dt


def unpack_chip(path, outdir, write_audio=True, write_sensors=True):
    """Decode one .dtg file.  Returns a dict of statistics (JSON-serialisable)."""
    t_start = time.time()
    base = os.path.splitext(os.path.basename(path))[0]
    chip = container.read_chip(path)
    tab, tail = container.scan(chip)
    stream = chip.stream
    typ = tab[:, 1]
    sid = typ & 0xFF
    flags = typ >> 8
    err = tab[:, 5].copy()
    is_cfg = (flags & container.FLAG_CONFIG) != 0
    is_audio = np.isin(sid, container.ID_AUDIO) & ~is_cfg
    is_sens = np.isin(sid, container.ID_SENSOR) & ~is_cfg

    res = dict(chip=base, path=str(path), size=chip.size, tag_id=chip.tag_id,
               date="%04d-%02d-%02d" % chip.date, first_block=chip.first_block,
               last_block=chip.last_block, nblocks=chip.nblocks,
               bad_blocks=[[int(k), int(chip.block_num[k]), r] for k, r in chip.bad_blocks],
               notes=list(chip.notes), nchunks=int(len(tab)),
               tail_bytes=int(chip.stream_len - tail))
    tailbuf = stream[tail:chip.stream_len]
    res["tail_non_ff"] = int(np.count_nonzero(tailbuf != 0xFF))
    ok_blocks = np.nonzero(chip.block_ok)[0]
    if len(ok_blocks):
        res["rtc_first"] = container.rtc_to_str(chip.block_time[ok_blocks[0]])
        res["rtc_last"] = container.rtc_to_str(chip.block_time[ok_blocks[-1]])
        res["rtc_first_s"] = int(chip.block_time[ok_blocks[0]])
        res["rtc_last_s"] = int(chip.block_time[ok_blocks[-1]])

    # ---- configuration chunks ------------------------------------------------
    afs, anch, ablk = 0, 0, 25
    sfs, snch = 0.0, 12
    res["config"] = {}
    for i in np.nonzero(is_cfg & (err == 0))[0]:
        w = _words(stream, tab[i, 0] + 16, tab[i, 2] // 2)
        res["config"]["0x%04x" % typ[i]] = w
        if sid[i] in container.ID_AUDIO and len(w) >= 8:
            afs, anch, ablk = w[0] * 1000, w[2], w[7]
        elif sid[i] in container.ID_SENSOR and len(w) >= 2:
            sfs, snch = (1000.0 / w[0] if w[0] else 0.0), w[1]
    if anch <= 0:
        anch, res_note = 2, "no audio config chunk: assuming 2 channels, block length 25"
        res["notes"].append(res_note)
    if ablk <= 0:
        ablk = 25

    # ---- audio -----------------------------------------------------------------
    ai = np.nonzero(is_audio & (err == 0))[0]
    a_ok = np.zeros(len(ai), dtype=bool)
    nsub_seen = {}
    first_samp = last_samp = None
    bad_match = 0
    bad_match_list = []
    samples = 0
    wav = None
    wav_path = os.path.join(outdir, base + ".wav")
    t_meas = _measured_fs(tab[ai, 4], tab[ai, 3]) if len(ai) else float("nan")
    if not afs:
        afs = int(round(t_meas / 1000.0)) * 1000 if t_meas == t_meas else 0
        res["notes"].append(f"audio fs not in config; using measured {afs}")
    if write_audio and len(ai):
        wav = WavWriter(wav_path + ".part", afs, anch)
    prev = None
    pk_min = np.full(anch, 32767, dtype=np.int64)
    pk_max = np.full(anch, -32768, dtype=np.int64)
    clipped = 0
    for b0 in range(0, len(ai), BATCH):
        idx = ai[b0:b0 + BATCH]
        n = len(idx)
        nss = tab[idx, 3].copy()
        pcm = np.zeros((int(nss.sum()), anch), dtype=np.int16)
        firsts = np.zeros((n, anch), dtype=np.int32)
        lasts = np.zeros((n, anch), dtype=np.int32)
        subs = np.zeros((n, anch), dtype=np.int64)
        st = np.zeros(n, dtype=np.int64)
        rows = codec.decode_audio_batch(stream, tab[idx, 0] + 16, tab[idx, 2].copy(), nss,
                                        ablk, anch, pcm, firsts, lasts, subs, st)
        good = st > 0
        a_ok[b0:b0 + n] = good
        err[idx[~good]] = codec.ERR_DECODE
        for v in np.unique(st[good]):
            nsub_seen[int(v)] = nsub_seen.get(int(v), 0) + int(np.sum(st == v))
        gi = np.nonzero(good)[0]
        if len(gi):
            F, L, K = firsts[gi], lasts[gi], st[gi]
            T, NS = tab[idx[gi], 4], tab[idx[gi], 3]
            if first_samp is None:
                first_samp = F[0, :K[0]].tolist()
                if wav is not None:
                    row0 = np.zeros((1, anch), dtype=np.int16)
                    row0[0, :K[0]] = F[0, :K[0]]
                    wav.write(row0)           # the overlap sample that starts the chip
                pL, pK, pT, pNS = L[:-1], K[:-1], T[:-1], NS[:-1]
                cF, cK, cT, cI = F[1:], K[1:], T[1:], idx[gi][1:]
            else:
                pL = np.concatenate([prev[0][None, :], L[:-1]])
                pK = np.concatenate([[prev[1]], K[:-1]])
                pT = np.concatenate([[prev[2]], T[:-1]])
                pNS = np.concatenate([[prev[3]], NS[:-1]])
                cF, cK, cT, cI = F, K, T, idx[gi]
            # 1-sample overlap check between consecutive chunks (only
            # meaningful when no chunk is missing in between)
            contiguous = np.abs((cT - pT) - 1000.0 * pNS / max(afs, 1)) <= 2
            col = np.arange(anch)[None, :] < np.minimum(cK, pK)[:, None]
            mism = contiguous & np.any((cF != pL) & col, axis=1)
            bad_match += int(mism.sum())
            for v in cI[mism][:max(0, 50 - len(bad_match_list))]:
                bad_match_list.append(int(v))
            prev = (L[-1].copy(), int(K[-1]), int(T[-1]), int(NS[-1]))
            last_samp = L[-1, :K[-1]].tolist()
        if rows:
            p = pcm[:rows]
            pk_min = np.minimum(pk_min, p.min(axis=0))
            pk_max = np.maximum(pk_max, p.max(axis=0))
            clipped += int(np.count_nonzero((p == 32767) | (p == -32768)))
            if wav is not None:
                wav.write(p)
        samples += int(rows)
    if wav is not None:
        wav.close()
        os.replace(wav_path + ".part", wav_path)
    ag = ai[a_ok]
    res["audio"] = dict(fs=int(afs), channels=int(anch), block_len=int(ablk),
                        chunks=int(len(ai)), good_chunks=int(len(ag)), samples=samples,
                        wav_frames=samples + (1 if first_samp is not None else 0),
                        seconds=samples / afs if afs else 0.0,
                        fs_measured=_measured_fs(tab[ag, 4], tab[ag, 3]) if len(ag) else None,
                        t_first_ms=int(tab[ag[0], 4]) if len(ag) else None,
                        t_last_ms=int(tab[ag[-1], 4]) if len(ag) else None,
                        last_chunk_samples=int(tab[ag[-1], 3]) if len(ag) else 0,
                        first_sample=first_samp, last_sample=last_samp,
                        subframes_per_chunk=nsub_seen, bad_matches=bad_match,
                        bad_match_chunks=bad_match_list,
                        peak_min=pk_min.tolist(), peak_max=pk_max.tolist(),
                        fullscale_samples=clipped,
                        compression=(2.0 * anch * samples / float(tab[ag, 2].sum())) if len(ag) else None)

    # ---- sensors -----------------------------------------------------------------
    si = np.nonzero(is_sens & (err == 0))[0]
    want = tab[si, 3] * snch * 2
    badlen = tab[si, 2] != want
    err[si[badlen]] = codec.ERR_DECODE
    si = si[~badlen]
    srows = 0
    swv_path = os.path.join(outdir, base + ".swv")
    if len(si):
        if not sfs:
            m = _measured_fs(tab[si, 4], tab[si, 3])
            sfs = float(round(m)) if m == m else 0.0
        sw = WavWriter(swv_path + ".part", int(round(sfs)), snch) if write_sensors else None
        for b0 in range(0, len(si), 8192):
            idx = si[b0:b0 + 8192]
            parts = []
            for ln in np.unique(tab[idx, 2]):
                sel = idx[tab[idx, 2] == ln]
                g = (tab[sel, 0] + 16)[:, None] + np.arange(ln)[None, :]
                d = stream[g].reshape(len(sel), ln // 2, 2).astype(np.uint16)
                parts.append((sel, ((d[..., 0] << 8) | d[..., 1]).astype(np.int16)))
            if len(parts) == 1:
                block = parts[0][1].reshape(-1, snch)
            else:   # mixed chunk sizes in one batch: restore original order
                order = np.argsort(np.concatenate([p[0] for p in parts]), kind="stable")
                rows_l = [r.reshape(-1, snch) for p in parts for r in p[1]]
                block = np.concatenate([rows_l[o] for o in order], axis=0)
            if sw is not None:
                sw.write(block)
            srows += block.shape[0]
        if sw is not None:
            sw.close()
            os.replace(swv_path + ".part", swv_path)
    res["sensor"] = dict(fs=float(sfs), channels=int(snch), chunks=int(len(si)), samples=int(srows),
                         seconds=(srows / sfs) if sfs else 0.0,
                         fs_measured=_measured_fs(tab[si, 4], tab[si, 3]) if len(si) else None,
                         t_first_ms=int(tab[si[0], 4]) if len(si) else None,
                         t_last_ms=int(tab[si[-1], 4]) if len(si) else None)

    # ---- per-chunk log -------------------------------------------------------------
    # columns as read by makecuetab.m: [id, config, bytes, samples, kpps, error]
    cfgcol = np.where(is_cfg, 1, flags)
    txt_path = os.path.join(outdir, base + ".txt")
    with open(txt_path + ".part", "w", newline="\n") as f:
        f.write(f"% {base}.dtg unpacked by dtg2wav (DTAG-2 tag {chip.tag_id})\n")
        f.write("% columns: id config bytes samples kpps error\n")
        f.write("%  id: 48/16 = audio, 32 = sensor.  config: 1 = configuration chunk.\n")
        f.write("%  kpps: chunk time stamp in ms.  error: 0 ok, 1 bad header CRC,\n")
        f.write("%  2 bad data CRC, 3 undecodable payload, 4 truncated chunk\n")
        f.write("\n")
        out = np.stack([sid, cfgcol, tab[:, 2], tab[:, 3], tab[:, 4], err], axis=1)
        np.savetxt(f, out, fmt="%d")
    os.replace(txt_path + ".part", txt_path)

    errs = []
    for i in np.nonzero(err != 0)[0]:
        errs.append(dict(chunk=int(i), block=int(_chunk_block(chip, tab[i, 0])), id=int(sid[i]),
                         time_ms=int(tab[i, 4]), error=int(err[i]),
                         text=ERR_TEXT.get(int(err[i]), "error"), skipped=int(tab[i, 6]),
                         last=bool(i == len(tab) - 1)))
    res["errors"] = errs
    res["error_counts"] = {ERR_TEXT[k]: int(np.sum(err == k)) for k in ERR_TEXT if np.any(err == k)}
    res["unknown_types"] = sorted({"0x%04x" % t for t in typ[~(is_cfg | is_audio | is_sens) & (err == 0)]})
    res["elapsed_s"] = round(time.time() - t_start, 1)
    return res


def _chunk_block(chip, offset):
    """Flash block number that holds the chunk header at stream offset."""
    good = np.nonzero(chip.block_ok)[0]
    k = min(int(offset // container.BLOCK_PAYLOAD), len(good) - 1)
    return chip.block_num[good[k]]
