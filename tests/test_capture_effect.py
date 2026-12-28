#!/usr/bin/env python3
"""The block arithmetic and the verdict rule of wars.capture_effect.

    python tests/test_capture_effect.py
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wars.capture_effect import blocks_needed, by_block, power, verdict


def pair(block, n, captured, at100, at1, ok=True):
    return [dict(block=block, pair=n, captured=captured, interval_ms=v,
                 stale_time=s, counts=ok or v == 100)
            for v, s in ((100, at100), (1, at1))]


def test_difference_is_with_minus_without():
    runs = pd.DataFrame(pair(1, 1, True, 9.0, 8.5) + pair(1, 2, False, 7.0, 7.75)
                        + pair(2, 3, False, 9.0, 8.0) + pair(2, 4, True, 9.0, 8.5))
    d = by_block(runs)
    assert d["with"].tolist() == [-0.5, -0.5]
    assert d["without"].tolist() == [0.75, -1.0]
    assert d["difference"].tolist() == [-1.25, 0.5]


def test_failed_pair_is_replaced_by_its_repeat():
    runs = pd.DataFrame(pair(1, 1, True, 9.0, 1.0, ok=False)
                        + pair(1, 2, True, 9.0, 8.5) + pair(1, 3, False, 9.0, 8.0)
                        + pair(2, 4, True, 9.0, 8.0) + pair(2, 5, False, 9.0, 1.0, ok=False))
    d = by_block(runs)
    assert d.index.tolist() == [1]          # block 2 never got its second pair
    assert d.loc[1, "difference"] == 0.5


def test_verdicts():
    v = lambda lo, hi: verdict({"lo": lo, "hi": hi})  # noqa: E731
    assert v(-0.3, 0.2) == "no difference as large as 0.5"
    assert v(0.1, 0.4) == "a difference, but smaller than 0.5"
    assert v(-1.6, -0.9) == v(-0.7, -0.1) == "capture changes the effect"
    assert v(-0.6, 0.1) == "undecided"


def test_power_matches_the_textbook():
    # One-sample t, two-sided 5%, effect size 0.5: 34 for 80%, 44 for 90%.
    assert blocks_needed(1.0, .8) == 34 and blocks_needed(1.0, .9) == 44
    assert abs(power(10, 1e6) - .05) < 1e-3


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
