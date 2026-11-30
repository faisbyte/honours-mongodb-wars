"""ECDF helpers shared by Step 0 and Step 1, in the style of Figure 1."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

VERSION_STYLE = {"8.3.7": "--", "7.0.45": "-"}


def _ecdf(x: pd.Series):
    x = np.sort(pd.Series(x).dropna().to_numpy(dtype=float))
    return x, np.arange(1, len(x) + 1) / max(len(x), 1)


def ecdf_line(ax, x, colour, label, ls="-", lw=1.4) -> None:
    xs, ys = _ecdf(x)
    if len(xs):
        ax.step(np.clip(xs, 1e-3, None), ys, where="post", color=colour, ls=ls,
                lw=lw, label=f"{label} (n={len(xs):,})")


def ecdf_band(ax, lo, hi, colour, label) -> None:
    """ECDF of the upper bounds (solid) and lower bounds (thin), shaded
    between: the true ECDF of an interval-censored time lies in the band."""
    xl, yl = _ecdf(lo)
    xh, yh = _ecdf(hi)
    if not len(xh):
        return
    grid = np.unique(np.clip(np.concatenate([xl, xh]), 1e-3, None))
    fl = np.searchsorted(xl, grid, side="right") / max(len(xl), 1)
    fh = np.searchsorted(xh, grid, side="right") / max(len(xh), 1)
    ax.fill_between(grid, fh, fl, step="post", color=colour, alpha=0.18, lw=0)
    ax.step(grid, fh, where="post", color=colour, lw=1.5,
            label=f"{label} (n={len(xh):,})")
    ax.step(grid, fl, where="post", color=colour, lw=0.6, alpha=0.7)


def new_axes(n: int):
    fig, axes = plt.subplots(1, n, figsize=(6.8 * n, 4.6), squeeze=False)
    return fig, list(axes[0])


def finish(ax, title, xlabel, xlim=None) -> None:
    ax.set_xscale("log")
    if xlim:
        ax.set_xlim(*xlim)
    ax.set_ylim(0, 1.01)
    ax.set_title(title, fontsize=10, loc="left")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("share of writes")
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=7, loc="lower right")


def save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
