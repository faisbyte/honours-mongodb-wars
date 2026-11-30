"""Load runs from the frozen reference repos, read-only.

A run is selected only if (a) the plan's progress log lists it as completed
and (b) that repo's runs/VALID.csv marks it include=yes. Anything else is
refused loudly rather than skipped, so a missing run cannot silently shrink a
distribution.
"""

from __future__ import annotations

import csv
import gzip
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Run:
    version: str
    run_id: str
    path: Path
    manifest: dict

    @property
    def config(self) -> str:
        return self.manifest["config"]["experiment"]["name"]

    @property
    def target(self) -> str:
        return self.manifest["target"]

    @property
    def w(self) -> str:
        return str(self.manifest["config"]["workload"]["write_concern"]["w"])

    @property
    def write_interval_ms(self) -> float:
        return float(self.manifest["config"]["workload"]["write_interval_ms"])


def ts_int(o) -> int | None:
    """{t, i} -> one sortable integer, t in the high 32 bits. Kept as a
    Python int (never float: t<<32 is ~7.7e18, beyond float precision)."""
    if not isinstance(o, dict):
        return None
    return (int(o["t"]) << 32) | int(o["i"])


def read_jsonl(run_dir: Path, name: str) -> pd.DataFrame:
    gz, plain = run_dir / f"{name}.gz", run_dir / name
    src = gz if gz.exists() else plain
    opener = gzip.open if src.suffix == ".gz" else open
    with opener(src, "rt") as fh:
        return pd.DataFrame(json.loads(x) for x in fh)


def _resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else (REPO_ROOT / q).resolve()


def _valid_rows(repo: Path) -> dict[str, dict]:
    with (repo / "runs" / "VALID.csv").open() as fh:
        return {r["run_id"]: r for r in csv.DictReader(fh)}


def plan_runs(version: str, cfg_path: Path | None = None) -> list[Run]:
    cfg = yaml.safe_load((cfg_path or REPO_ROOT / "sources.yaml").read_text())
    src = cfg["sources"][version]
    repo = _resolve(src["repo"])
    plan = repo / src["plan"]
    progress = plan.with_name(plan.name.replace(".json", ".progress.jsonl"))
    if not progress.exists():
        raise SystemExit(f"[sources] {version}: no progress log at {progress}")
    done = [json.loads(x) for x in progress.read_text().splitlines() if x]
    ids = [e["run_id"] for e in done if e["status"] == "ok"]
    valid = _valid_rows(repo)

    out = []
    for rid in ids:
        row = valid.get(rid)
        if row is None or row["include"] != "yes":
            raise SystemExit(f"[sources] {version}: {rid} is in the plan but "
                             f"not include=yes in {repo}/runs/VALID.csv")
        path = repo / "measurements" / rid
        if not (path / "manifest.json").exists():
            raise SystemExit(f"[sources] {version}: {path} has no manifest "
                             f"(is the repo fully cloned, LFS included?)")
        out.append(Run(version, rid, path,
                       json.loads((path / "manifest.json").read_text())))
    return out


def all_versions(cfg_path: Path | None = None) -> list[str]:
    cfg = yaml.safe_load((cfg_path or REPO_ROOT / "sources.yaml").read_text())
    return list(cfg["sources"])
