"""F1 run wrapper (NOT part of the registered method; only I/O and instrumentation around the
registered `fase_f1.run_f1(approved=True)`, protocol + amendment F1-1).

Instrumentation (fails the run on any violation):
* network blocked (socket.create_connection, socket.socket.connect, urllib.request.urlopen);
* every archive month opened through flow_data._read_month is logged and must be in 2020-01 .. 2022-12;
* P&L / portfolio code (xs_ls.simulate_ls, carry_e.carry_e, core Engine.step) raises if called;
* evaluation statistics must not contain warm-up dates (daily_ic index, h2e_stat dates, h2r_stat masks);
* every common_shift call is logged (k, columns) to verify one k for all assets and each k once;
* h2e: every null run uses exactly the eligible event set (pseudo_events length).
Outputs: research_log/fase_f1_resultaten_dev.json, research_log/fase_f1_integrity.json,
research_log/fase_f1_dev_raw/run.log; the panel (dev window) to runs/fase_f1_panel.pkl."""

import json
import pickle
import socket
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _blocked(*a, **k):
    raise RuntimeError("network blocked during the F1 run")


socket.create_connection = _blocked
socket.socket.connect = _blocked
urllib.request.urlopen = _blocked

from crypto_ai.research import carry_e, flow_data as FD, fase_f1 as F, xs_ls  # noqa: E402
import crypto_ai.core.engine as core_engine  # noqa: E402

LOG = {"months_opened": Counter(), "shift_calls": [], "h2e_null_sizes": [], "warmup_checks": Counter(),
       "pnl_calls": 0}


def _no_pnl(*a, **k):
    LOG["pnl_calls"] += 1
    raise RuntimeError("P&L / portfolio code must not be called in F1")


xs_ls.simulate_ls = _no_pnl
carry_e.carry_e = _no_pnl
if hasattr(core_engine, "Engine"):
    core_engine.Engine.step = _no_pnl

_orig_read = FD._read_month


def _read(path, month):
    p = pd.Period(month, "M")
    if not (pd.Period("2020-01", "M") <= p <= pd.Period("2022-12", "M")):
        raise RuntimeError(f"data boundary violated: {path}")
    LOG["months_opened"][month] += 1
    return _orig_read(path, month)


FD._read_month = _read

_orig_ic, _orig_h2e, _orig_h2r, _orig_shift, _orig_pseudo = F.daily_ic, F.h2e_stat, F.h2r_stat, F.common_shift, F.pseudo_events


def _ic(*a, **k):
    out = _orig_ic(*a, **k)
    assert len(out) == 0 or (out.index.min() >= F.EVAL_START and out.index.max() < F.EVAL_END)
    LOG["warmup_checks"]["daily_ic"] += 1
    return out


def _h2e(*a, **k):
    out = _orig_h2e(*a, **k)
    assert all(F.EVAL_START <= pd.Timestamp(d) < F.EVAL_END for d in out["dates"])
    LOG["warmup_checks"]["h2e_stat"] += 1
    return out


def _h2r(*a, **k):
    out = _orig_h2r(*a, **k)
    warm = ~F.eval_mask(out["E"].index)
    assert not out["E"].to_numpy()[warm].any() and not out["N"].to_numpy()[warm].any()
    LOG["warmup_checks"]["h2r_stat"] += 1
    return out


def _shift(frame, k):
    LOG["shift_calls"].append((int(k), tuple(frame.columns), frame.shape))
    return _orig_shift(frame, k)


def _pseudo(el, groups, keys, U, rng):
    out = _orig_pseudo(el, groups, keys, U, rng)
    assert len(out) == len(el)
    LOG["h2e_null_sizes"].append(len(el))
    return out


F.daily_ic, F.h2e_stat, F.h2r_stat, F.common_shift, F.pseudo_events = _ic, _h2e, _h2r, _shift, _pseudo

_orig_build = F.build_panel
PANEL = {}


def _build(*a, **k):
    P = _orig_build(*a, **k)
    PANEL.update(P)
    (ROOT / "runs").mkdir(exist_ok=True)
    (ROOT / "runs" / "fase_f1_panel.pkl").write_bytes(pickle.dumps(P))
    print(f"[{time.strftime('%H:%M:%S')}] panel built: {P['close'].shape}", flush=True)
    return P


F.build_panel = _build

_orig_eval_cfg = F.evaluate_config


def _eval_cfg(P, c, *a, **k):
    t0 = time.time()
    r = _orig_eval_cfg(P, c, *a, **k)
    print(f"[{time.strftime('%H:%M:%S')}] {c.id}: t_obs={r['t_obs']} ({time.time() - t0:.0f}s)", flush=True)
    return r


F.evaluate_config = _eval_cfg


def main():
    t0 = time.time()
    out = F.run_f1(approved=True)
    out["run_seconds"] = time.time() - t0
    (ROOT / "research_log" / "fase_f1_resultaten_dev.json").write_text(json.dumps(out, indent=1, default=str))
    calls = LOG["shift_calls"]
    integ = {"months_opened": {"min": min(LOG["months_opened"]), "max": max(LOG["months_opened"]),
                               "n_distinct": len(LOG["months_opened"]), "n_reads": sum(LOG["months_opened"].values())},
             "pnl_calls": LOG["pnl_calls"], "warmup_checks": dict(LOG["warmup_checks"]),
             "shift": {"n_calls": len(calls), "distinct_column_sets": len({c[1] for c in calls})},
             "h2e_null_runs": len(LOG["h2e_null_sizes"]), "h2e_null_sizes": sorted(set(LOG["h2e_null_sizes"]))}
    # each exhaustive null: k sequence = shift_range(T) exactly once, one k per call covering all assets
    for tr in ("H1-TS", "H2-R"):
        pr = out["primary"][tr]
        T = int(F.eval_mask(PANEL["close"].index).sum())
        integ[f"{tr}_exhaustive"] = {"K": pr["K"], "expected_K": T - 41, "k_equals_range": pr["k"] == list(F.shift_range(T)),
                                     "k_unique": len(set(pr["k"])) == len(pr["k"])}
    (ROOT / "research_log" / "fase_f1_integrity.json").write_text(json.dumps(integ, indent=1, default=str))
    print(json.dumps({t: v["decision"] for t, v in out["primary"].items()}), flush=True)
    print(f"done in {out['run_seconds']:.0f}s", flush=True)


if __name__ == "__main__":
    main()
