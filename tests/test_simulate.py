#!/usr/bin/env python3
"""The simulator on inputs small enough to work out by hand.

Usage: python tests/test_simulate.py   (or pytest)
"""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wars import visibility  # noqa: E402
from wars.journal_test import early_share  # noqa: E402
from wars.simulate import (Config, Inputs, as_run, commit_times,  # noqa: E402
                           simulate_run)


def inputs(rd, **kw):
    rd = np.asarray(rd, float)
    base = dict(Rd=rd, Rw=rd / 10, ack=np.full(len(rd), 1.0),
                read_ms=np.array([0.1]), turnaround=0.0, broadcast=0.0,
                client_offset=0.0)
    return Inputs(**{**base, **kw})


def commit(inp, cfg):
    return commit_times(inp, cfg, 50, np.random.default_rng(0))[1]


def test_majority_rule():
    inp = inputs([[4, 8, 12]])
    assert np.allclose(commit(inp, Config()), 12)                    # d3
    assert np.allclose(commit(inp, Config(primary="instant")), 8)    # d2
    assert np.allclose(commit(inp, Config(journal=False)), 1.2)
    # Three nodes, primary absent: both secondaries are needed.
    assert set(commit(inp, Config(n_nodes=3))) <= {8.0, 12.0}
    # Five nodes, primary absent: third of four secondaries.
    assert commit(inputs([[5, 5, 5]]), Config(n_nodes=5)).max() == 5


def test_measured_primary_is_one_more_voter():
    cfg = Config(primary="measured")
    for p, want in [(0, 8), (10, 10), (np.inf, 12)]:
        inp = inputs([[4, 8, 12]], P=np.array([p], float))
        assert np.allclose(commit(inp, cfg), want)


def test_early_share_counts_only_split_writes():
    # Reports in one tick say nothing; of the other two, one commits early.
    d = pd.DataFrame({"Rd_a": [4, 4, 4], "Rd_b": [8, 8, 8],
                      "Rd_c": [8.1, 12, 12], "C": [8.2, 9, 12.1]})
    assert early_share(d) == (0.5, 2)


def test_constants_add_up():
    inp = inputs([[4, 8, 12]], turnaround=0.5)
    assert np.allclose(commit(inp, Config()), 12.5)


def test_later_commit_covers_earlier_write():
    # Writes 1 ms apart taking 1 or 50 ms: none may commit after a later one.
    inp = inputs([[1, 1, 1], [50, 50, 50]])
    cfg = Config(write_interval_ms=1)
    done = commit(inp, cfg) + np.arange(50)
    assert (np.diff(done) >= -1e-9).all()


def test_whole_writes_are_drawn():
    inp = inputs([[1, 1, 1], [9, 9, 9]])
    cfg = Config(primary="instant")                                  # d2
    n = 4000
    joint = commit_times(inp, cfg, n, np.random.default_rng(0))[1]
    assert abs((joint == 9).mean() - 0.5) < 0.04
    ind = commit_times(inp, replace(cfg, independent=True, primary="absent"),
                       n, np.random.default_rng(0))[1]
    assert abs((ind == 9).mean() - 7 / 8) < 0.04                     # any of 3


def test_stale_rate_by_hand():
    # Acked at 1 ms, visible at 11 ms, a write every 100 ms: 10% stale.
    inp = inputs([[10, 10, 10]], turnaround=0.4, broadcast=0.1,
                 client_offset=0.5)
    cfg = Config()
    w, r, _ = simulate_run(inp, cfg, 200, np.random.default_rng(0), 0.25)
    s = visibility.stale_rate(as_run(cfg), w, r)
    assert abs(s["stale_rate"] - 0.10) < 5e-4, s
    v = visibility.per_write(as_run(cfg), w, r)
    assert (v["lo_send_ms"] <= 11).all() and (v["hi_send_ms"] >= 11).all()


def test_stale_by_time_ignores_skipped_reads():
    # Acked at 1 ms, visible at 11 ms, a write every 100 ms: 10% stale.
    inp = inputs([[10, 10, 10]], turnaround=0.4, broadcast=0.1,
                 client_offset=0.5)
    cfg = Config()
    run = as_run(cfg)
    w, r, _ = simulate_run(inp, cfg, 200, np.random.default_rng(0), 0.25)
    full = visibility.stale_by_time(run, w, r)
    assert full["stale_time_lo"] <= 0.10 <= full["stale_time_hi"], full
    assert abs(full["stale_time"] - 0.10) < 1e-3, full
    assert full["slots_early"] == 1.0 and full["never_fresh"] == 0

    # Lose every read from 2 to 8 ms after each write, as slow reads do. The
    # counted rate falls by more than half; the rate by time does not move.
    phase = (r["t_start_ns"] / 1e6) % 100
    cut = r[~phase.between(2, 8)]
    less = visibility.stale_by_time(run, w, cut)
    assert visibility.stale_rate(run, w, cut)["stale_rate"] < 0.05
    assert abs(less["stale_time"] - full["stale_time"]) < 1e-9
    assert less["slots_early"] == 0.5


def test_majority_write_is_never_stale():
    inp = inputs([[4, 8, 12]], broadcast=0.01, majority_ack_overhead=0.4)
    cfg = Config(w="majority")
    w, r, _ = simulate_run(inp, cfg, 200, np.random.default_rng(0))
    assert visibility.stale_rate(as_run(cfg), w, r)["stale"] == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
