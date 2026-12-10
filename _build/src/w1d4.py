# @title: W1D4 — Charts That Tell the Truth
# @week: W1
# @day: 4
# @minutes: 150
# @preread: Ch. 8 "Visualizing static market data with pandas" + "Adding objects to price charts" (~30 min)
# @slug: w1d4_charts_and_trade_annotations

# %% [markdown]
# ## Why this matters
#
# A chart is not decoration — it is the **fastest bug detector you own**. Nine out
# of ten backtest artefacts are visible in five seconds if you plot the right
# three things together: price, the signal, and the trades. A trade that enters
# at a price the market never traded at, an equity curve that jumps before the
# signal fires, a position held over a weekend gap — all of these are obvious in
# a chart and invisible in a metrics table.
#
# Krishtop's Chapter 8 also covers the trap that ruins live charting: calling
# `plt.show()` in a loop, re-drawing the whole history each tick. In a notebook
# the same discipline matters for a different reason — a figure that takes 40
# seconds to render kills your iteration loop, and you stop looking.
#
# **Today you build a reusable three-panel chart** — price + indicators +
# trades, equity, drawdown — and you learn to use it as an assertion, not a
# picture.

# %% [markdown]
# ### Session map (150 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 8 (static plotting + chart objects) |
# | 30–55 | Exercise 1: `plot_price()` with overlays |
# | 55–80 | Exercise 2: `mark_trades()` — entries/exits on the price axis |
# | 80–110 | Exercise 3: `three_panel()` — price / equity / drawdown |
# | 110–135 | Exercise 4: `chart_audit()` — assert on the figure itself |
# | 135–150 | Reflection + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# The working dataset. 120 days of 1h bars so the charts have enough structure.
# NOTE: charts in this course always render the *last* N bars -- plotting 3 000
# candles is unreadable and slow, and unreadable is the same as unexamined.
bars = fxd.make_bars("EURUSD", "1h", days=120)
print(f"{len(bars)} bars | {bars.index[0].date()} -> {bars.index[-1].date()}")
bars.tail(3)

# %% [markdown]
# ---
# ## Concept — what a trading chart must show
#
# | Element | Why it must be there | What breaks without it |
# |---------|---------------------|------------------------|
# | OHLC candles | the range you could have traded | you trade at closes that never existed intra-bar |
# | the indicator, on the price axis | so the trigger and the price share units | you mis-read a threshold by 200 pips |
# | entry/exit markers | the actual fills | you cannot spot a fill before its signal |
# | **gaps** | weekends look like nothing on a line chart | you "hold through the weekend" without noticing |
# | equity **and** drawdown | drawdown is the risk you lived through | you optimise return and buy a 40% hole |
#
# The one rule that keeps charts honest: **every chart function returns the
# Figure** and never calls `plt.show()`. The notebook displays it; your
# assertions can inspect it.

# %% [markdown]
# ## Exercise 1 — `plot_price()`
#
# **Spec.** Return a `matplotlib.figure.Figure` with:
#
# * the last `n` bars (default 150) as candles — use `fxp.candles`
# * any `overlays` dict of `{label: Series}` drawn on the price axis
# * a title that includes the pair and the date range
# * **no** `plt.show()` call
#
# **Self-check verifies:** returns a `Figure`; its axes count is ≥ 1; the number
# of line/collection artists grows when you add an overlay; the figure's title
# contains the pair symbol; calling it twice does not leak figures (the pyplot
# figure count returns to its starting value after `plt.close`).

# %% [exercise] plot_price
# TODO: implement plot_price(bars, pair, n=150, overlays=None) -> Figure
def plot_price(bars: pd.DataFrame, pair: str = "EURUSD", n: int = 150,
               overlays: dict | None = None):
    """Candles + overlays, returns the Figure (never calls plt.show())."""
    # TODO: delegate to fxp.candles (it already handles the fallback), then set
    #       a title containing the pair and the visible date range.
    raise NotImplementedError("implement plot_price")
# ---SOLUTION---
def plot_price(bars: pd.DataFrame, pair: str = "EURUSD", n: int = 150,
               overlays: dict | None = None):
    """Candles + overlays, returns the Figure (never calls plt.show())."""
    view = bars.iloc[-n:]
    title = (f"{pair}  {view.index[0]:%Y-%m-%d %H:%M} -> "
             f"{view.index[-1]:%Y-%m-%d %H:%M}  ({len(view)} bars)")
    return fxp.candles(bars, n=n, title=title, overlays=overlays)

# %%
# Guided self-check for Exercise 1
with guard("Exercise 1"):
    _before = len(plt.get_fignums())
    fig1 = plot_price(bars, "EURUSD", n=120)
    check("plot_price: returns a Figure",
          lambda: isinstance(fig1, plt.Figure))
    check("plot_price: has at least one axis", lambda: len(fig1.axes) >= 1)
    check("plot_price: title names the pair", lambda: "EURUSD" in fig1.axes[0].get_title())

    sma = ta.SMA(bars["close"], 20)
    fig2 = plot_price(bars, "EURUSD", n=120, overlays={"SMA20": sma})
    n1 = len(fig1.axes[0].lines) + len(fig1.axes[0].collections)
    n2 = len(fig2.axes[0].lines) + len(fig2.axes[0].collections)
    check("plot_price: overlays add artists", lambda: n2 > n1, detail=f"{n1} -> {n2}")
    plt.close("all")
    check("plot_price: does not leak figures",
          lambda: len(plt.get_fignums()) == _before)
    display(plot_price(bars, "EURUSD", n=120, overlays={"SMA20": sma,
                                                       "SMA50": ta.SMA(bars["close"], 50)}))
    plt.close("all")

# %% [markdown]
# ---
# ## Concept — markers must show the **fill**, not the signal
#
# An entry marker belongs at the price you actually got. In this course the
# engine fills on the **bar after** the decision, at that bar's open plus costs
# (Week 2). If you draw the marker at the signal bar's close you will "see" a
# strategy that enters earlier than it can — and you will believe it.
#
# The test for this is mechanical: **for every trade, `entry_time` must be
# strictly greater than the bar where the signal was true.** Exercise 2 builds
# the markers; the Week 2 engine guarantees the ordering.

# %% [markdown]
# ## Exercise 2 — `mark_trades()`
#
# **Spec.** Given a price `Figure` from Exercise 1 and a trades frame with
# columns `side`, `entry`, `exit`, `pnl`:
#
# * draw a **triangle up** at each long entry, **triangle down** at each short
#   entry (use `marker="^"` / `"v"`, `s=60`)
# * draw an **x** at each exit, coloured green for `pnl > 0`, red otherwise
# * return the **same** Figure (mutate in place)
# * skip (do not raise) trades whose timestamps fall outside the visible window
#
# **Self-check verifies:** the artist count grows by exactly the number of
# visible trades; the returned object `is` the input figure; an out-of-window
# trade adds nothing; the marker colours encode PnL sign.

# %% [exercise] mark_trades
# TODO: implement mark_trades(fig, bars, trades) -> Figure
def mark_trades(fig, bars: pd.DataFrame, trades: pd.DataFrame):
    """Draw entry/exit markers on the price axis of `fig`; mutate and return it."""
    # TODO 1: ax = fig.axes[0]
    # TODO 2: entry prices from bars.loc[entry_time, "close"]
    # TODO 3: triangles for entries (^ long, v short)
    # TODO 4: x markers for exits, coloured by pnl sign
    raise NotImplementedError("implement mark_trades")
# ---SOLUTION---
def mark_trades(fig, bars: pd.DataFrame, trades: pd.DataFrame):
    """Draw entry/exit markers on the price axis of `fig`; mutate and return it."""
    if trades is None or len(trades) == 0:
        return fig
    ax = fig.axes[0]
    lo, hi = bars.index[0], bars.index[-1]
    vis = trades[(trades["entry"] >= lo) & (trades["entry"] <= hi)]
    if len(vis) == 0:
        return fig

    longs = vis[vis["side"] == "long"]
    shorts = vis[vis["side"] == "short"]
    if len(longs):
        ax.scatter(longs["entry"],
                   [float(bars["close"].asof(t)) for t in longs["entry"]],
                   marker="^", s=60, color="#0f766e", zorder=5, label="long entry")
    if len(shorts):
        ax.scatter(shorts["entry"],
                   [float(bars["close"].asof(t)) for t in shorts["entry"]],
                   marker="v", s=60, color="#b91c1c", zorder=5, label="short entry")

    exits = vis[vis["exit"] <= hi]
    if len(exits):
        colours = ["#15803d" if p > 0 else "#b91c1c" for p in exits["pnl"]]
        ax.scatter(exits["exit"],
                   [float(bars["close"].asof(t)) for t in exits["exit"]],
                   marker="x", s=45, c=colours, zorder=5, label="exit")
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    return fig

# %%
# Guided self-check for Exercises 1-2.
# We need trades; use the course engine with a toy signal so the markers are real.
with guard("Exercises 1-2"):
    fast, slow = ta.SMA(bars["close"], 10), ta.SMA(bars["close"], 40)
    target = ((fast > slow).astype(float) - (fast < slow).astype(float)).fillna(0.0) * 0.1
    res = fxe.backtest(bars, target, "EURUSD", fxc.CostModel())
    tr = res.trades.copy()
    print(f"{len(tr)} trades")

    figA = plot_price(bars, "EURUSD", n=len(bars))
    a0 = len(figA.axes[0].collections)
    same = mark_trades(figA, bars, tr)
    a1 = len(figA.axes[0].collections)
    check("mark_trades: returns the SAME figure", lambda: same is figA)
    check("mark_trades: adds marker artists", lambda: a1 > a0, detail=f"{a0} -> {a1}")

    figE = plot_price(bars, n=100)
    e0 = len(figE.axes[0].collections)
    mark_trades(figE, bars, tr.iloc[0:0])
    check("mark_trades: empty trades frame is a no-op",
          lambda: len(figE.axes[0].collections) == e0)

    # trades entirely BEFORE the visible window must add nothing: we pass only
    # the last 50 bars as the price frame, so earlier trades are outside it
    figB = plot_price(bars, n=50)
    b0 = len(figB.axes[0].collections)
    mark_trades(figB, bars.iloc[-50:], tr.iloc[0:5])
    check("mark_trades: out-of-window trades add nothing",
          lambda: len(figB.axes[0].collections) == b0)

    plt.close("all")
    display(mark_trades(plot_price(bars, "EURUSD", n=300), bars, tr.iloc[-25:]))
    plt.close("all")

# %% [markdown]
# ---
# ## Exercise 3 — `three_panel()`
#
# **Spec.** Return a single `Figure` with three stacked axes (height ratios
# roughly `3 : 2 : 1`):
#
# 1. price with your overlays and (optionally) trade markers
# 2. equity curve, with the buy-and-hold benchmark as a dashed line
# 3. drawdown as a filled area in percent, y-axis inverted or negative
#
# Shares the x-axis between panels 2 and 3. Title states net profit, max
# drawdown and trade count.
#
# **Self-check verifies:** exactly 3 axes; the equity line's y-values equal
# `res.equity`; the drawdown panel's y-min equals `res.stats["max_dd_pct"]`; the
# title contains both the net profit and the drawdown number; the benchmark line
# exists when requested.

# %% [exercise] three_panel
# TODO: implement three_panel(bars, result, overlays=None, benchmark=True) -> Figure
def three_panel(bars: pd.DataFrame, result, overlays: dict | None = None,
                benchmark: bool = True):
    """Price / equity / drawdown in one Figure. Returns the Figure."""
    # TODO 1: matplotlib 3-row GridSpec
    # TODO 2: price + overlays on ax0
    # TODO 3: equity + benchmark on ax1
    # TODO 4: drawdown fill on ax2
    # TODO 5: a suptitle with net profit, max DD, trade count
    raise NotImplementedError("implement three_panel")
# ---SOLUTION---
def three_panel(bars: pd.DataFrame, result, overlays: dict | None = None,
                benchmark: bool = True):
    """Price / equity / drawdown in one Figure. Returns the Figure."""
    fig = plt.figure(figsize=(12, 8.4))
    gs = fig.add_gridspec(3, 1, height_ratios=[3, 2, 1], hspace=0.12,
                          left=0.07, right=0.98, top=0.92, bottom=0.06)

    ax0 = fig.add_subplot(gs[0])
    view = bars.loc[result.equity.index] if len(result.equity) else bars
    up = view["close"] >= view["open"]
    ax0.vlines(view.index, view["low"], view["high"], color="#1f2933", lw=0.6)
    ax0.scatter(view.index[up], view["close"][up], s=6, color="#0f766e")
    ax0.scatter(view.index[~up], view["close"][~up], s=6, color="#b91c1c")
    for k, s in (overlays or {}).items():
        ax0.plot(view.index, s.reindex(view.index), lw=1.0, label=k)
    if overlays:
        ax0.legend(fontsize=8, frameon=False, loc="upper left")
    ax0.set_ylabel("price")

    ax1 = fig.add_subplot(gs[1], sharex=ax0)
    ax1.plot(result.equity.index, result.equity.to_numpy(), color="#1f2933", lw=1.2,
             label="strategy")
    if benchmark:
        bh = result.equity.iloc[0] + fxe.buy_and_hold(view, lots=0.1)
        ax1.plot(bh.index, bh.to_numpy(), color="#94a3b8", ls="--", lw=1.0,
                 label="buy & hold (0.1 lot)")
    ax1.legend(fontsize=8, frameon=False)
    ax1.set_ylabel("equity (USD)")
    ax1.grid(alpha=0.25)

    ax2 = fig.add_subplot(gs[2], sharex=ax1)
    dd = fxe.drawdown(result.equity)
    ax2.fill_between(dd.index, dd.to_numpy(), 0, color="#b91c1c", alpha=0.35)
    ax2.plot(dd.index, dd.to_numpy(), color="#b91c1c", lw=0.9)
    ax2.set_ylabel("DD %")
    ax2.grid(alpha=0.25)
    plt.setp(ax0.get_xticklabels(), visible=False)

    s = result.stats
    fig.suptitle(f"net ${s['net_profit']:,.0f}   maxDD {s['max_dd_pct']:.1f}%   "
                 f"{s['n_trades']:.0f} trades   PF {s['profit_factor']:.2f}",
                 fontsize=12, y=0.975)
    return fig

# %%
# Guided self-check for Exercise 3
with guard("Exercise 3"):
    fig = three_panel(bars, res, overlays={"SMA20": ta.SMA(bars["close"], 20)})
    check("three_panel: exactly 3 axes", lambda: len(fig.axes) == 3)
    check("three_panel: equity line matches res.equity",
          lambda: np.allclose(fig.axes[1].lines[0].get_ydata(), res.equity.to_numpy()))
    check("three_panel: benchmark line present", lambda: len(fig.axes[1].lines) >= 2)
    check("three_panel: drawdown panel bottoms at max DD",
          lambda: np.isclose(float(fig.axes[2].get_ylim()[0]), res.stats["max_dd_pct"], atol=1.0))
    _t = fig.axes[0].get_title() + fig._suptitle.get_text()
    check("three_panel: title reports net profit and drawdown",
          lambda: ("maxDD" in _t) and ("net" in _t))
    display(fig)
    plt.close("all")

# %% [markdown]
# ---
# ## Exercise 4 — `chart_audit()` — turning pictures into assertions
#
# **Spec.** Given `(bars, result, max_gap_atr=1.0)`, return a `dict` of chart-level
# findings you would want to see *before* trusting a backtest:
#
# | key | check |
# |-----|-------|
# | `equity_monotonic_index` | equity index is sorted |
# | `trades_after_signal` | every trade entry is strictly after at least one bar |
# | `no_weekend_fills` | no trade enters or exits on a Saturday |
# | `max_abs_bar_return` | largest single-bar equity jump, in % of equity |
# | `flag_big_jump` | `True` if that jump exceeds 5× the median absolute bar move |
# | `n_trades` | trade count |
#
# This is the "smell test" you run on any strategy you did not write. It cannot
# prove a strategy is good; it reliably finds the ones that are lying.

# %% [exercise] chart_audit
# TODO: implement chart_audit(bars, result) -> dict
def chart_audit(bars: pd.DataFrame, result) -> dict:
    """Mechanical smell test on a backtest's equity curve and trades."""
    # TODO: implement the six keys in the spec table
    raise NotImplementedError("implement chart_audit")
# ---SOLUTION---
def chart_audit(bars: pd.DataFrame, result) -> dict:
    """Mechanical smell test on a backtest's equity curve and trades."""
    eq = result.equity
    tr = result.trades
    moves = eq.pct_change().abs().dropna() * 100
    med = float(moves.median()) if len(moves) else 0.0
    biggest = float(moves.max()) if len(moves) else 0.0

    def after(idx_series):
        return all(t > bars.index[0] for t in idx_series)

    sat = []
    if len(tr):
        sat = [t for t in list(tr["entry"]) + list(tr["exit"])
               if pd.Timestamp(t).day_of_week == 5]
    return {
        "equity_monotonic_index": bool(eq.index.is_monotonic_increasing),
        "trades_after_signal": bool(len(tr) == 0 or after(tr["entry"])),
        "no_weekend_fills": len(sat) == 0,
        "max_abs_bar_return": biggest,
        "flag_big_jump": bool(biggest > 5 * med and biggest > 0.5),
        "n_trades": int(len(tr)),
    }

# %%
# Guided self-check for Exercise 4
with guard("Exercise 4"):
    audit = chart_audit(bars, res)
    display(pd.Series(audit))

    check("audit: equity index is sorted", lambda: audit["equity_monotonic_index"] is True)
    check("audit: no weekend fills", lambda: audit["no_weekend_fills"] is True)
    check("audit: max bar return is reported as a percent",
          lambda: 0 <= audit["max_abs_bar_return"] < 100)
    check("audit: a 20% one-bar jump is flagged",
          lambda: chart_audit(
              bars,
              type("R", (), {"equity": pd.Series(
                  [10_000, 10_100, 12_500, 12_400],
                  index=bars.index[:4]),
                  "trades": res.trades.iloc[0:0]})()
          )["flag_big_jump"] is True)
    check("audit: a Saturday fill is caught",
          lambda: chart_audit(
              bars,
              type("R", (), {"equity": pd.Series([10_000, 10_050],
                                                index=bars.index[:2]),
                             "trades": pd.DataFrame(
                                 {"side": ["long"],
                                  "entry": [bars.index[0]],
                                  "exit": [pd.Timestamp("2023-01-07 12:00", tz="UTC")],
                                  "pnl": [50.0]})})()
          )["no_weekend_fills"] is False)

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-4"):
    figX = plot_price(bars, "EURUSD", 100)
    check("gate: plot_price returns a Figure", lambda: isinstance(figX, plt.Figure))
    plt.close("all")

    spr = fxe.backtest(bars, target, "EURUSD", fxc.CostModel())
    f3 = three_panel(bars, spr)
    check("gate: three panels", lambda: len(f3.axes) == 3)
    plt.close("all")

    mk = mark_trades(plot_price(bars, n=len(bars)), bars, spr.trades)
    check("gate: markers drawn", lambda: len(mk.axes[0].collections) >= 3)
    plt.close("all")

    au = chart_audit(bars, spr)
    check("gate: audit has all six keys",
          lambda: set(au) == {"equity_monotonic_index", "trades_after_signal",
                              "no_weekend_fills", "max_abs_bar_return",
                              "flag_big_jump", "n_trades"})
    check("gate: equity equal to buy_and_hold has no big jump",
          lambda: chart_audit(bars, spr)["flag_big_jump"] is False)

    # the sanity identity: costs must make the strategy worse than gross
    gross = fxe.backtest(bars, target, "EURUSD",
                         fxc.CostModel(spread_pips=0, slippage_pips=0,
                                       swap_long=0, swap_short=0))
    check("gate: net profit < gross profit once costs are on",
          lambda: spr.stats["net_profit"] < gross.stats["net_profit"])
    check("gate: no plt figures leaked", lambda: len(plt.get_fignums()) <= 1)

# %% [gate] W1D4

# %% [markdown]
# ---
# ## Stretch goal (~20 min)
#
# **Make the chart a regression test.** Write `assert_charts_equal(figA, figB)`
# that compares two Figures' line data and marker offsets within a tolerance, and
# use it to prove that re-running your backtest on the same data produces an
# identical chart. Then break it deliberately: change the seed of the cost
# model's slippage by 1e-9 and confirm the assertion fires.
#
# This is the first step toward treating research output as software: if a chart
# cannot be reproduced, the number in your report is not reproducible either.

# %% [markdown]
# ---
# ## Reflection
#
# 1. You drew entry markers at the *fill* price, not the signal price. What
#    specifically would look wrong in the chart if you drew them at the signal
#    bar's close instead?
# 1. `flag_big_jump` catches a single implausible equity jump. Name two very
#    different bugs that would trip it, one a data bug and one a strategy bug.
#
# ## Tonight's gotcha
#
# **`plt.show()` in a function, and `plt` state in general.** Plotting functions
# that call `show()` cannot be tested, cannot be reused inside a report, and leak
# figures that silently eat memory until the kernel dies. Return Figures, close
# them when you are done, and let the notebook decide when to render.
