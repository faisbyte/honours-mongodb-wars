"""The predictor: simulate the commit chain write by write.

For each simulated write (t = 0 when its request leaves the client):

    1. draw one measured write, whole, so its secondaries stay together
    2. every voter becomes ready at its own time
           secondary i   Rd_i (journal on) or Rw_i (journal off), as measured
           primary       see Config.primary
    3. the commit point moves when a majority of the N voters is ready
           C = (majority)-th smallest ready time + turnaround
    4. it reaches each secondary at B = C + broadcast
    5. a majority read on that secondary is fresh from B onwards

A simulated reader then polls on the harness's grid and its log is analysed by
the same code as a real run (wars.visibility).

What goes in: the report times (Rw, Rd), the client's ack times and read round
trips, and three small constants (turnaround, broadcast, client offset, all
under 0.3 ms). What never goes in: measured commit times per write, measured
visibility times, and any stale rate.

Known limits. The report times were measured with one write every 100 ms on
four nodes. Changing Config.write_interval_ms or n_nodes assumes a secondary's
flush timing does not itself change, which has not been tested.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pandas as pd

MS = 1e6


@dataclass(frozen=True)
class Config:
    n_nodes: int = 4                   # voters, primary included
    w: str = "1"                       # "1" or "majority"
    journal: bool = True               # writeConcernMajorityJournalDefault
    # When does the primary's own copy count towards the majority?
    #   "absent"     never in time (what the w:1 captures show)
    #   "secondary"  as if it flushed like one more secondary
    #   "instant"    at once
    #   "measured"   Inputs.P, from the same write as the secondaries
    primary: str = "absent"
    write_interval_ms: float = 100.0
    read_interval_ms: float = 0.5
    independent: bool = False          # draw each secondary on its own (PBS)

    @property
    def majority(self) -> int:
        return self.n_nodes // 2 + 1


@dataclass
class Inputs:
    """Measured quantities the simulation draws from. All in ms."""
    Rd: np.ndarray                     # writes x secondaries
    Rw: np.ndarray                     # writes x secondaries
    ack: np.ndarray                    # client-side w:1 ack, same writes
    read_ms: np.ndarray                # client-side read round trips
    turnaround: float                  # deciding report in -> commit point out
    broadcast: float                   # commit point out -> reaches secondary
    # (write start -> on the wire) minus (read start -> on the wire). Puts the
    # wire times above on the client's clock, from which reads are judged.
    client_offset: float
    # Commit point out -> client sees a w:"majority" ack.
    majority_ack_overhead: float = 0.0
    # Primary's own ready time per write, for Config(primary="measured").
    P: np.ndarray | None = None


def ready_times(inp: Inputs, cfg: Config, n: int,
                rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """(row drawn for each write, ready time per voter: secondaries first,
    then the primary)."""
    src = inp.Rd if cfg.journal else inp.Rw
    n_sec, have = cfg.n_nodes - 1, src.shape[1]
    row = rng.integers(0, len(src), n)
    if cfg.independent:
        sec = np.column_stack([src[rng.integers(0, len(src), n), j % have]
                               for j in range(n_sec)])
    else:
        if n_sec > have and not cfg.journal:
            raise ValueError("more secondaries than were measured: extra ones "
                             "would be drawn independently, but 'written' "
                             "reports are correlated across secondaries")
        # Any subset of the measured secondaries, kept within one write.
        order = np.argsort(rng.random((n, have)), axis=1)[:, :min(n_sec, have)]
        sec = src[row[:, None], order]
        if n_sec > have:               # durable reports: uncorrelated
            extra = src[rng.integers(0, len(src), (n, n_sec - have)),
                        rng.integers(0, have, (n, n_sec - have))]
            sec = np.hstack([sec, extra])
    if cfg.primary == "absent":
        p = np.full(n, np.inf)
    elif cfg.primary == "secondary":
        p = src[rng.integers(0, len(src), n), rng.integers(0, have, n)]
    elif cfg.primary == "instant":
        p = np.zeros(n)
    elif cfg.primary == "measured":
        if inp.P is None:
            raise ValueError("primary='measured' needs Inputs.P")
        p = inp.P[row]
    else:
        raise ValueError(f"unknown primary behaviour {cfg.primary!r}")
    return row, np.column_stack([sec, p])


def commit_times(inp: Inputs, cfg: Config, n: int, rng: np.random.Generator
                 ) -> tuple[np.ndarray, np.ndarray]:
    """(row drawn, C) for n writes."""
    row, ready = ready_times(inp, cfg, n, rng)
    kth = np.sort(ready, axis=1)[:, cfg.majority - 1]
    if not np.isfinite(kth).all():
        raise ValueError("no majority without the primary for this node count")
    # A later write's commit point covers every earlier write.
    sent = np.arange(n) * cfg.write_interval_ms
    absolute = np.minimum.accumulate((sent + kth)[::-1])[::-1]
    return row, absolute - sent + inp.turnaround


def simulate_run(inp: Inputs, cfg: Config, n_writes: int,
                 rng: np.random.Generator, phase_ms: float | None = None
                 ) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray]:
    """One simulated harness run: (writes, reads, C). The two tables have the
    columns wars.visibility needs from writes.jsonl and reads.jsonl.

    phase_ms is where the read grid sits relative to the write grid. In the
    harness both are fixed grids and 100 ms is a whole number of 0.5 ms slots,
    so one run keeps one phase throughout; by default it is drawn at random.
    """
    row, C = commit_times(inp, cfg, n_writes, rng)
    sent = np.arange(n_writes) * cfg.write_interval_ms
    if cfg.w == "1":
        ack = inp.ack[row]
    elif cfg.w == "majority":
        ack = C + inp.majority_ack_overhead
    else:
        raise ValueError(f"unsupported write concern {cfg.w!r}")
    visible = sent + C + inp.broadcast + inp.client_offset

    if phase_ms is None:
        phase_ms = rng.uniform(0, cfg.read_interval_ms)
    t = np.arange(phase_ms, n_writes * cfg.write_interval_ms,
                  cfg.read_interval_ms)
    lat = inp.read_ms[rng.integers(0, len(inp.read_ms), len(t))]
    # A read slower than the grid makes the harness skip the slots it covers.
    free = np.concatenate([[-np.inf], np.maximum.accumulate(t + lat)[:-1]])
    keep = t >= free
    t, lat = t[keep], lat[keep]
    seen = np.searchsorted(visible, t, side="right") - 1

    # Times are offset by one interval to keep every value positive.
    ns = lambda x: np.rint((x + cfg.write_interval_ms) * MS).astype("int64")  # noqa: E731
    writes = pd.DataFrame({
        "seq": np.arange(n_writes), "t_start_ns": ns(sent),
        "t_ack_ns": ns(sent + ack), "ack_ms": ack, "op_ts": 0,
        "t_in_run_s": sent / 1e3, "warmup": np.arange(n_writes) == 0})
    reads = pd.DataFrame({
        "t_start_ns": ns(t), "t_end_ns": ns(t + lat), "observed_seq": seen,
        "warmup": t < cfg.write_interval_ms})
    return writes, reads, C


def as_run(cfg: Config) -> SimpleNamespace:
    """The labels wars.visibility copies into its output."""
    return SimpleNamespace(version="simulated", run_id="simulated",
                           config="simulated", w=cfg.w,
                           target="rs-secondary-majority")
