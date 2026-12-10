"""
fxkit.plot -- charting helpers shared by the notebooks.

Two rules:
  1. every chart function returns the Figure (so a notebook cell shows it and
     the self-check can assert on it);
  2. nothing calls plt.show() -- the notebook backend handles display, which
     keeps `jupyter nbconvert --execute` from hanging.
"""
from __future__ import annotations

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

__all__ = ["candles", "equity_curve", "drawdown_plot", "cost_waterfall",
           "heatmap", "monthly_returns", "savefig"]

INK = "#1f2933"
UP = "#0f766e"
DOWN = "#b91c1c"


def _fig(ax=None, **kw):
    if ax is not None:
        return ax.figure, ax
    fig, ax = plt.subplots(figsize=kw.pop("figsize", (11, 4.2)), **kw)
    return fig, ax


def candles(bars: pd.DataFrame, n: int = 150, ax=None, title: str = "",
            overlays: dict | None = None):
    """
    Candlestick chart of the last ``n`` bars, with optional line overlays.

    Falls back to a simple close-line if mplfinance is not installed.
    ``overlays`` maps label -> Series (e.g. SMA20, donchian upper).
    """
    view = bars.iloc[-n:]
    overlays = overlays or {}
    try:
        import mplfinance as mpf

        fig, axes = mpf.plot(
            view[["open", "high", "low", "close"]],
            type="candle", style="yahoo", volume=False,
            returnfig=True, figsize=(11, 4.6),
            addplot=[mpf.make_addplot(s.reindex(view.index), ax=0, width=1.1,
                                      color=c, label=k)
                     for (k, s), c in zip(overlays.items(),
                                          ["#2563eb", "#f59e0b", "#7c3aed",
                                           "#059669", "#dc2626"])],
            warn_too_much_data=10_000,
        )
        if overlays:
            axes[0].legend(loc="upper left", fontsize=8, frameon=False)
        axes[0].set_title(title or "price", fontsize=11)
        return fig
    except Exception:
        fig, ax2 = _fig(ax)
        up = view["close"] >= view["open"]
        ax2.vlines(view.index, view["low"], view["high"], color=INK, lw=0.7)
        ax2.scatter(view.index[up], view["close"][up], s=8, color=UP)
        ax2.scatter(view.index[~up], view["close"][~up], s=8, color=DOWN)
        for k, s in overlays.items():
            ax2.plot(view.index, s.reindex(view.index), lw=1.1, label=k)
        if overlays:
            ax2.legend(fontsize=8, frameon=False)
        ax2.set_title(title or "price", fontsize=11)
        return fig


def equity_curve(equity, benchmark=None, ax=None, title="Equity"):
    """Equity line with an optional benchmark; returns the Figure."""
    fig, ax = _fig(ax)
    ax.plot(equity.index, equity.to_numpy(), color=INK, lw=1.4, label="strategy")
    if benchmark is not None:
        base = equity.iloc[0]
        b = benchmark - benchmark.iloc[0] + base
        ax.plot(b.index, b.to_numpy(), color="#94a3b8", lw=1.1,
                ls="--", label="buy & hold")
        ax.legend(fontsize=9, frameon=False)
    ax.set_title(title, fontsize=11)
    ax.set_ylabel("USD")
    ax.grid(alpha=0.25)
    return fig


def drawdown_plot(equity, ax=None, title="Drawdown"):
    """Filled drawdown chart in percent."""
    from .engine import drawdown

    fig, ax = _fig(ax, figsize=(11, 2.6))
    dd = drawdown(equity)
    ax.fill_between(dd.index, dd.to_numpy(), 0, color=DOWN, alpha=0.35)
    ax.plot(dd.index, dd.to_numpy(), color=DOWN, lw=1.0)
    ax.set_title(f"{title}  (max {dd.min():.1f}%)", fontsize=11)
    ax.set_ylabel("%")
    ax.grid(alpha=0.25)
    return fig


def cost_waterfall(costs: pd.DataFrame, ax=None, title="Cost attribution"):
    """Horizontal bars of total spread/slippage/commission/swap cost."""
    fig, ax = _fig(ax, figsize=(7, 3.0))
    tot = costs.sum().sort_values()
    ax.barh(tot.index, tot.to_numpy(), color="#475569")
    for i, v in enumerate(tot.to_numpy()):
        ax.text(v, i, f" {v:,.0f}", va="center", fontsize=9)
    ax.set_title(title, fontsize=11)
    ax.set_xlabel("USD over the test")
    ax.grid(alpha=0.25, axis="x")
    return fig


def heatmap(frame: pd.DataFrame, row: str, col: str, value: str, ax=None,
            title: str = "", cmap: str = "RdYlGn", center: float | None = None):
    """Pivot a sweep table into a heatmap (Week 4 parameter surface)."""
    fig, ax = _fig(ax, figsize=(7, 4.4))
    piv = frame.pivot_table(index=row, columns=col, values=value)
    v = piv.to_numpy(dtype=float)
    kw = {}
    if center is not None:
        lim = np.nanmax(np.abs(v - center))
        kw = dict(vmin=center - lim, vmax=center + lim)
    im = ax.imshow(v, cmap=cmap, aspect="auto", **kw)
    ax.set_xticks(range(piv.shape[1]), [str(c) for c in piv.columns])
    ax.set_yticks(range(piv.shape[0]), [str(i) for i in piv.index])
    ax.set_xlabel(col)
    ax.set_ylabel(row)
    ax.set_title(title or f"{value} by {row} x {col}", fontsize=11)
    fig.colorbar(im, ax=ax, shrink=0.85)
    return fig


def monthly_returns(equity: pd.Series, ax=None):
    """Month x year heatmap of returns in percent."""
    r = equity.resample("ME").last().pct_change().dropna() * 100
    tab = pd.DataFrame({"y": r.index.year, "m": r.index.month, "r": r.to_numpy()})
    piv = tab.pivot_table(index="y", columns="m", values="r")
    fig, ax = _fig(ax, figsize=(9, max(2.2, 0.55 * len(piv) + 1)))
    v = piv.to_numpy(dtype=float)
    lim = np.nanmax(np.abs(v)) if np.isfinite(v).any() else 1.0
    im = ax.imshow(v, cmap="RdYlGn", vmin=-lim, vmax=lim, aspect="auto")
    ax.set_xticks(range(piv.shape[1]),
                  ["JFMAMJJASOND"[c - 1] for c in piv.columns])
    ax.set_yticks(range(piv.shape[0]), [str(i) for i in piv.index])
    ax.set_title("monthly returns (%)", fontsize=11)
    fig.colorbar(im, ax=ax, shrink=0.85)
    return fig


def savefig(fig, path: str, dpi: int = 140) -> str:
    """Save and return the path (report notebooks embed these)."""
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    return path
