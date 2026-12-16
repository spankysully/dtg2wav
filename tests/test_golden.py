"""Golden tests for dtg2wav.

Each fixture is the first 8 flash blocks (file header + 8 x 270,336 bytes =
2,162,714 bytes) of a chip from the Tennessen et al. 2024 northern resident
killer whale DTAG-2 dataset (CC-BY-4.0):

* oo09_247a012: 2009, 96 kHz, tag 243 (Zenodo 10.5281/zenodo.13333019)
* oo11_248b011: 2011, 192 kHz, tag 245 (Zenodo 10.5281/zenodo.13328931)

The expected .wav / .swv hashes are those of the original dtg2wav 0.1.0 run.
Their audio and sensor payloads were checked to be byte-identical to the start
of the full-chip outputs written on 2026-11-27. The .txt chunk logs and the
deployment logs are compared with the stored originals in tests/golden
(the "generated" timestamp line of the deployment log is ignored).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures")
with open(os.path.join(HERE, "golden", "expected.json")) as f:
    EXPECTED = json.load(f)
CHIPS = ["oo09_247a012", "oo11_248b011"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run_cli(args):
    env = dict(os.environ)
    src = os.path.join(os.path.dirname(HERE), "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run([sys.executable, "-m", "dtg2wav"] + args, env=env,
                          capture_output=True, text=True)


def strip_generated(text):
    return "\n".join(l for l in text.splitlines() if not l.startswith("generated "))


@pytest.mark.parametrize("chip", CHIPS)
def test_fixture_is_unmodified(chip):
    assert sha256(os.path.join(FIX, chip, chip + ".dtg")) == EXPECTED[chip]["fixture_sha256"]


@pytest.mark.parametrize("chip", CHIPS)
def test_golden_positional_cli(chip, tmp_path):
    exp = EXPECTED[chip]
    dep = exp["deployment"]
    out = tmp_path / "out"
    p = run_cli([os.path.join(FIX, chip, chip + ".dtg"), "-o", str(out)])
    assert p.returncode == 0, p.stdout + p.stderr

    assert sha256(out / (chip + ".wav")) == exp["wav_sha256"]
    assert sha256(out / (chip + ".swv")) == exp["swv_sha256"]
    with open(out / (chip + ".txt"), newline="") as f:
        got_txt = f.read()
    with open(os.path.join(HERE, exp["txt_golden"]), newline="") as f:
        assert got_txt == f.read()
    with open(out / (dep + "log.txt")) as f:
        got_log = f.read()
    with open(os.path.join(HERE, exp["log_golden"])) as f:
        assert strip_generated(got_log) == strip_generated(f.read())

    with open(out / "_dtg2wav" / (chip + ".json")) as f:
        j = json.load(f)
    assert j["audio"]["fs"] == exp["audio_fs"]
    assert j["audio"]["samples"] == exp["audio_samples"]
    assert j["sensor"]["samples"] == exp["sensor_samples"]
    assert j["tag_id"] == exp["tag_id"]
    assert j["audio"]["bad_matches"] == 0


def test_legacy_input_option_same_output(tmp_path):
    """--input/-i from 0.1.0 still works and gives the same files."""
    chip = CHIPS[0]
    a, b = tmp_path / "pos", tmp_path / "opt"
    assert run_cli([os.path.join(FIX, chip, chip + ".dtg"), "-o", str(a)]).returncode == 0
    assert run_cli(["--input", os.path.join(FIX, chip, chip + ".dtg"), "--output", str(b)]).returncode == 0
    for ext in ("wav", "swv", "txt"):
        assert sha256(a / f"{chip}.{ext}") == sha256(b / f"{chip}.{ext}")


def test_no_input_is_an_error(tmp_path):
    p = run_cli(["-o", str(tmp_path)])
    assert p.returncode != 0


def test_deployment_folder_multi(tmp_path):
    """Two chips from different deployments given as folders: one sub-folder each."""
    p = run_cli([os.path.join(FIX, c) for c in CHIPS] + ["-o", str(tmp_path)])
    assert p.returncode == 0, p.stdout + p.stderr
    for c in CHIPS:
        assert sha256(tmp_path / EXPECTED[c]["deployment"] / (c + ".wav")) == EXPECTED[c]["wav_sha256"]


@pytest.mark.skipif(not os.environ.get("DTG2WAV_FULL_CHIP"),
                    reason="set DTG2WAV_FULL_CHIP=/path/to/oo09_247a012.dtg to run")
def test_full_chip_golden(tmp_path):
    exp = EXPECTED["full_chip_oo09_247a012"]
    src = os.environ["DTG2WAV_FULL_CHIP"]
    assert sha256(src) == exp["dtg_sha256"], "not the expected oo09_247a012.dtg"
    d = tmp_path / "in"
    d.mkdir()
    dst = d / "oo09_247a012.dtg"
    try:
        os.symlink(os.path.abspath(src), dst)
    except (OSError, NotImplementedError):
        shutil.copyfile(src, dst)
    out = tmp_path / "out"
    p = run_cli([str(dst), "-o", str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    for ext in ("wav", "swv", "txt"):
        assert sha256(out / f"oo09_247a012.{ext}") == exp[f"{ext}_sha256"]
