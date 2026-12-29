"""Does the unchanged model reproduce 28 December when fed that day's captures?

    python results/predictor/<this folder>/check_today.py      (from the repo root)

Nothing in wars/ is changed and nothing is tuned. Written after the journal
test's outcome was known, so this is a diagnosis, not a prediction.

Two stale rates per run:
  counted    share of recorded reads that were stale (the project's definition)
  time       share of each write interval in which a read would have been stale,
             as bounds: ack -> start of the last stale read, and ack -> end of
             the first fresh read. Unaffected by reads the harness skipped.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[2]))
from wars import sources, visibility                                  # noqa: E402
from wars.journal_test import prompt_inputs                            # noqa: E402
from wars.predict import (BASE, REPO_ROOT, TARGET, build_inputs,        # noqa: E402
                          load_captures, local_run)
from wars.simulate import as_run, simulate_run                         # noqa: E402

M, SEED, REPS, N = REPO_ROOT / "measurements", 1, 40, 1150


def bounds(run, w=None, r=None):
    v = visibility.per_write(run, w, r)
    ok = v[~v["censored"]]
    return {"counted": 100 * visibility.stale_rate(run, w, r)["stale_rate"],
            "time_lo": (ok["lo_send_ms"] - ok["ack_ms"]).clip(lower=0).mean(),
            "time_hi": (ok["hi_send_ms"] - ok["ack_ms"]).clip(lower=0).mean(),
            "never_fresh": int(v["censored"].sum())}


def measured(job):
    when, run = job
    w, r = visibility.load_writes(run), visibility.load_reads(run)
    m = pd.merge_asof(r[~r["warmup"].astype(bool)][["t_start_ns"]],
                      w[["seq", "t_start_ns"]].assign(ws=w["t_start_ns"]),
                      on="t_start_ns", direction="backward").dropna()
    ph, n = (m["t_start_ns"] - m["ws"]) / 1e6, m["seq"].nunique()
    return {"when": when, "run": run.run_id, **bounds(run, w, r),
            # share of the 0.5 ms read slots that hold a read
            "slots_0_12ms": (ph < 12).sum() / n / 24,
            "slots_30_90ms": ((ph >= 30) & (ph < 90)).sum() / n / 120}


def simulated(job):
    name, inp, cfg = job
    rng, rows = np.random.default_rng(SEED), []
    for _ in range(REPS):
        w, r, _ = simulate_run(inp, cfg, N + 1, rng)
        rows.append(bounds(as_run(cfg), w, r))
    d = pd.DataFrame(rows)
    return {"inputs": name, "counted": d["counted"].mean(),
            "run_p2.5": d["counted"].quantile(.025),
            "run_p97.5": d["counted"].quantile(.975),
            "time_lo": d["time_lo"].mean(), "time_hi": d["time_hi"].mean()}


def capture(v, offset):
    cap = next((REPO_ROOT / "captures").glob(f"20261228*__jci{v}-w1__*r0"))
    run = local_run(next(M.glob(f"20261228*__jci{v}-w1__*r0")))
    w, r = visibility.load_writes(run), visibility.load_reads(run)
    d = pd.read_csv(cap / "decoded" / "components.csv").merge(
        w.loc[~w["warmup"].astype(bool), ["seq", "ack_ms"]], on="seq",
        validate="one_to_one")
    return {"run": run, "d": d, "client_offset": offset,
            "read_ms": ((r["t_end_ns"] - r["t_start_ns"]) / 1e6).to_numpy()}


def main():
    nov = build_inputs([c for c in load_captures().values() if c["run"].w == "1"])
    c100, c1 = (capture(v, nov.client_offset) for v in (100, 1))
    i100, i1 = build_inputs([c100]), build_inputs([c1])
    p1 = replace(prompt_inputs(c1, i1), ack=i1.ack)
    sims = [("November captures (as in PREDICTION.md), 100 ms", nov, BASE),
            ("28 Dec capture at 100 ms", i100, BASE),
            ("28 Dec capture at 1 ms, primary's time read off C", p1,
             replace(BASE, primary="measured"))]
    runs = [("October", r) for r in sources.plan_runs("8.3.7")
            if r.w == "1" and r.target == TARGET]
    runs += [("November", local_run(p)) for p in sorted(M.glob(f"*__wars-w1__{TARGET}__*"))]
    for p in sorted(M.glob("20261228*__jci*")):
        v = p.name.split("__")[1].split("-")[0][3:]
        runs.append((f"28 Dec {v} ms{' captured' if p.name.endswith('r0') else ''}",
                     local_run(p)))
    with ProcessPoolExecutor(6) as pool:
        s = pool.map(simulated, sims)
        m = pd.DataFrame(pool.map(measured, runs))
        s = pd.DataFrame(s)
    s.to_csv(OUT / "simulated.csv", index=False)
    m.to_csv(OUT / "measured.csv", index=False)
    print(s.round(2).to_string(), "\n\n", m.round(3).to_string(), "\n")
    print(m.groupby("when", sort=False).mean(numeric_only=True).round(3).to_string())
    a = m[m["when"] == "28 Dec 1 ms"].assign(k=lambda x: x["run"].str[-1]).set_index("k")
    b = m[m["when"] == "28 Dec 100 ms"].assign(k=lambda x: x["run"].str[-1]).set_index("k")
    for c in ("counted", "time_lo", "time_hi"):
        d = a[c] - b[c]
        h = stats.t.ppf(.975, len(d) - 1) * d.std(ddof=1) / len(d) ** .5
        print(f"1 ms minus 100 ms, {c}: {d.mean():+.2f} ({d.mean()-h:+.2f} to {d.mean()+h:+.2f})")


if __name__ == "__main__":
    main()
