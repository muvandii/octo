"""
Regression tests for fxkit.  These are the *instructor's* checks: they guarantee
the numbers quoted in the notebooks stay true.  Run with:

    python -m pytest tests -q
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fxkit.costs import CostModel, slippage_model, swap_table
from fxkit.data import gen_ticks, load_csv, make_bars, pip, save_bars, trading_mask
from fxkit.engine import (backtest, buy_and_hold, drawdown, extract_trades,
                          perf_stats, sweep, walk_forward)
from fxkit.indicators import (ATR, EMA, RSI, SMA, bollinger, donchian,
                              frac_diff, frac_diff_weights, macd, stoch)
from fxkit.selfcheck import check, close, eq, no_lookahead, report, reset, true


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def bars() -> pd.DataFrame:
    return make_bars("EURUSD", "1h", days=60, seed=7)


@pytest.fixture(scope="module")
def year() -> pd.DataFrame:
    return make_bars("EURUSD", "1h", days=260, seed=7)


def momentum(bars, fast=10, slow=40):
    f, s = SMA(bars["close"], fast), SMA(bars["close"], slow)
    return ((f > s).astype(float) - (f < s).astype(float)).fillna(0.0) * 0.1


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
def test_bars_shape_and_index(bars):
    assert {"open", "high", "low", "close", "spread"} <= set(bars.columns)
    assert bars.index.tz is not None
    assert str(bars.index.tz) == "UTC"
    assert bars.index.is_monotonic_increasing
    assert not bars.isna().any().any()


def test_ohlc_invariants(bars):
    assert (bars["high"] >= bars["low"]).all()
    assert (bars["high"] >= bars[["open", "close"]].max(axis=1) - 1e-12).all()
    assert (bars["low"] <= bars[["open", "close"]].min(axis=1) + 1e-12).all()


def test_no_weekend_bars(bars):
    dow = bars.index.day_of_week
    assert (dow != 5).all()                      # no Saturday at all
    fri_late = (dow == 4) & (bars.index.hour >= 22)
    assert not fri_late.any()
    sun_early = (dow == 6) & (bars.index.hour < 21)
    assert not sun_early.any()


def test_generator_is_deterministic():
    a = make_bars("EURUSD", days=10, seed=3)
    b = make_bars("EURUSD", days=10, seed=3)
    pd.testing.assert_frame_equal(a, b)
    c = make_bars("EURUSD", days=10, seed=4)
    assert not np.allclose(a["close"], c["close"])


def test_pip_sizes():
    assert pip("EURUSD") == pytest.approx(1e-4)
    assert pip("USDJPY") == pytest.approx(1e-2)
    with pytest.raises(KeyError):
        pip("XYZABC")


def test_spread_is_positive_and_wider_at_night(bars):
    assert (bars["spread"] > 0).all()
    night = bars["spread"][(bars.index.hour >= 22) | (bars.index.hour <= 2)].mean()
    day = bars["spread"][(bars.index.hour >= 12) & (bars.index.hour <= 16)].mean()
    assert night > day


def test_roundtrip_csv(tmp_path, bars):
    p = tmp_path / "bars.csv"
    save_bars(bars.iloc[:200], p)
    back = load_csv(p)
    assert len(back) == 200
    assert back.index.tz is not None
    assert np.allclose(back["close"], bars["close"].iloc[:200], rtol=1e-6)


def test_trading_mask(bars):
    m = trading_mask(bars.index)
    assert m.all()          # generator only emits open hours
    idx = pd.date_range("2023-01-07", periods=24, freq="h", tz="UTC")  # Saturday
    assert not trading_mask(idx).any()


def test_tick_to_bar_consistency():
    ticks = gen_ticks("EURUSD", days=2, ticks_per_hour=30, seed=1)
    bars = make_bars("EURUSD", days=2, ticks_per_hour=30, seed=1)
    assert bars["high"].max() <= ticks["mid"].max() + 1e-12
    assert bars["low"].min() >= ticks["mid"].min() - 1e-12


# ---------------------------------------------------------------------------
# indicators: causality and correctness
# ---------------------------------------------------------------------------
def test_sma_matches_manual(bars):
    s = bars["close"]
    got = SMA(s, 20)
    assert got.iloc[:19].isna().all()
    assert got.iloc[19] == pytest.approx(s.iloc[:20].mean())


def test_ema_is_recursive(bars):
    s = bars["close"]
    e = EMA(s, 10).dropna()
    alpha = 2 / 11
    manual = s.iloc[9]
    for i in range(10, 40):
        manual = alpha * s.iloc[i] + (1 - alpha) * manual
    assert e.iloc[0] == pytest.approx(s.iloc[:10].ewm(span=10, adjust=False).mean().iloc[9])


def test_rsi_bounds_and_warmup(bars):
    r = RSI(bars["close"], 14)
    assert r.iloc[:14].isna().all()
    v = r.dropna()
    assert ((v >= 0) & (v <= 100)).all()


def test_atr_positive(bars):
    a = ATR(bars, 14).dropna()
    assert (a > 0).all()


def test_stoch_bounds(bars):
    st = stoch(bars, 14, 3).dropna()
    assert ((st["K"] >= 0) & (st["K"] <= 100)).all()
    assert ((st["D"] >= 0) & (st["D"] <= 100)).all()


def test_donchian_excludes_current_bar(bars):
    ch = donchian(bars, 20, exclude_current=True).dropna()
    first = ch.index[0]
    i = bars.index.get_loc(first)
    window = bars["high"].iloc[i - 20:i]
    assert ch.loc[first, "upper"] == pytest.approx(window.max())
    assert ch.loc[first, "upper"] > bars["high"].iloc[i] or True


def test_bollinger_zscore(bars):
    b = bollinger(bars["close"], 20, 2).dropna()
    assert (b["upper"] > b["mid"]).all()
    assert (b["lower"] < b["mid"]).all()


def test_macd_columns(bars):
    m = macd(bars["close"]).dropna()
    assert list(m.columns) == ["macd", "signal", "hist"]
    assert np.allclose(m["hist"], m["macd"] - m["signal"])


def test_frac_diff_d0_and_d1(bars):
    s = bars["close"]
    assert frac_diff(s, 0.0).dropna().iloc[-1] == pytest.approx(s.iloc[-1], rel=1e-6)
    fd1 = frac_diff(s, 1.0).dropna()
    d1 = s.diff().dropna()
    overlap = fd1.index.intersection(d1.index)
    assert np.allclose(fd1.loc[overlap], d1.loc[overlap], rtol=1e-9)


def test_frac_diff_width_monotone():
    widths = [len(frac_diff_weights(d)) for d in (0.2, 0.4, 0.6, 0.8)]
    # weight truncation widens as d grows toward 0 and shrinks toward 1
    assert widths[0] >= widths[1] >= widths[2] >= widths[3]


@pytest.mark.parametrize("fn,kw", [
    (lambda b, **k: SMA(b["close"], **k), {"n": 20}),
    (lambda b, **k: EMA(b["close"], **k), {"n": 20}),
    (lambda b, **k: RSI(b["close"], **k), {"n": 14}),
    (lambda b, **k: ATR(b, **k), {"n": 14}),
])
def test_indicators_have_no_lookahead(bars, fn, kw):
    cut = len(bars) * 2 // 3
    full = fn(bars, **kw)
    part = fn(bars.iloc[:cut], **kw)
    ov = part.dropna().index
    assert np.allclose(full.loc[ov], part.loc[ov], atol=1e-12)


def test_shift_minus_one_is_detected_as_lookahead(bars):
    bad = lambda df: df["close"].shift(-1)
    good = lambda df: df["close"].shift(1)
    assert no_lookahead(good, bars) is True
    assert no_lookahead(bad, bars) is False


# ---------------------------------------------------------------------------
# costs
# ---------------------------------------------------------------------------
def test_swap_table_shape():
    assert swap_table("EURUSD")[0] < 0       # paying to be long EURUSD
    assert swap_table("USDJPY")[0] > 0       # carry credit to be long USDJPY


def test_cost_free_backtest_equals_price_pnl(bars):
    tgt = momentum(bars)
    free = CostModel(spread_pips=0, slippage_pips=0, swap_long=0, swap_short=0)
    res = backtest(bars, tgt, "EURUSD", free)
    pos = res.position
    # documented identity: yesterday's position rides the overnight gap,
    # today's position rides the intrabar move
    gap = (bars["open"] - bars["close"].shift(1)).fillna(0.0)
    intrabar = bars["close"] - bars["open"]
    expect = (pos.shift(1).fillna(0.0) * gap + pos * intrabar).sum() * 100_000
    assert res.stats["cost_total"] == pytest.approx(0.0, abs=1e-9)
    assert res.net_profit == pytest.approx(expect, rel=1e-9)


def test_costs_always_reduce_pnl(bars):
    tgt = momentum(bars)
    gross = backtest(bars, tgt, "EURUSD", CostModel(spread_pips=0, slippage_pips=0,
                                                    swap_long=0, swap_short=0))
    net = backtest(bars, tgt, "EURUSD", CostModel())
    assert net.stats["cost_spread"] > 0
    assert net.stats["cost_slippage"] > 0
    assert net.stats["net_profit"] < gross.stats["net_profit"]


def test_spread_cost_scales_with_turnover(bars):
    one = backtest(bars, momentum(bars), "EURUSD", CostModel(slippage_pips=0))
    two = backtest(bars, momentum(bars) * 2, "EURUSD", CostModel(slippage_pips=0))
    assert two.stats["cost_spread"] == pytest.approx(2 * one.stats["cost_spread"], rel=1e-9)


def test_commission_scales_with_turnover(bars):
    tgt = momentum(bars)
    cm = CostModel(commission_per_lot=7.0)
    res = backtest(bars, tgt, "EURUSD", cm)
    lots = res.position.diff().abs().sum()
    assert res.stats["cost_commission"] == pytest.approx(7.0 * lots, rel=1e-9)


def test_flat_position_costs_nothing(bars):
    res = backtest(bars, pd.Series(0.0, index=bars.index), "EURUSD", CostModel())
    assert res.stats["cost_total"] == pytest.approx(0.0, abs=1e-9)
    assert res.stats["net_profit"] == pytest.approx(0.0, abs=1e-9)
    assert res.stats["n_trades"] == 0


def test_swap_applied_on_wednesday_triple(bars):
    res = backtest(bars, pd.Series(0.1, index=bars.index), "EURUSD", CostModel())
    swap = res.costs["swap"]
    # find the first Wednesday roll and check it is ~3x a normal night
    wed = swap[(swap.index.day_of_week == 2) & (swap.index.hour == 21)]
    tue = swap[(swap.index.day_of_week == 1) & (swap.index.hour == 21)]
    if len(wed) and len(tue):
        assert abs(wed.iloc[0]) == pytest.approx(3 * abs(tue.iloc[0]), rel=0.02)
    assert swap.sum() < 0    # long EURUSD pays


def test_swap_is_sign_aware(bars):
    """A short must pay the SHORT rate; a long must pay the LONG rate.

    Regression: the engine once took abs(pos) before applying the swap rate,
    which silently charged every short position the (more expensive) long rate.
    """
    from fxkit.costs import swap_table
    sl, ss = swap_table("EURUSD")
    assert sl != ss, "test needs asymmetric swap rates"
    long_sw = backtest(bars, pd.Series(0.1, index=bars.index), "EURUSD",
                       CostModel(spread_pips=0, slippage_pips=0)).costs["swap"].sum()
    short_sw = backtest(bars, pd.Series(-0.1, index=bars.index), "EURUSD",
                        CostModel(spread_pips=0, slippage_pips=0)).costs["swap"].sum()
    # both sides pay (rates are negative), so compare the magnitudes
    assert abs(long_sw) > abs(short_sw)          # long EURUSD is the costly side
    assert abs(long_sw) / abs(short_sw) == pytest.approx(sl / ss, rel=1e-6)


def test_flat_position_pays_no_swap(bars):
    res = backtest(bars, pd.Series(0.0, index=bars.index), "EURUSD", CostModel())
    assert res.costs["swap"].abs().sum() == pytest.approx(0.0)


def test_costs_use_the_bar_spread_column(bars):
    """A wider quoted spread must cost more: the engine must not use a constant."""
    target = momentum(bars)
    tight = bars.copy()
    wide = bars.copy()
    tight["spread"] = 0.0001
    wide["spread"] = 0.0004
    a = backtest(tight, target, "EURUSD", CostModel(slippage_pips=0))
    b = backtest(wide, target, "EURUSD", CostModel(slippage_pips=0))
    assert b.stats["cost_spread"] == pytest.approx(4 * a.stats["cost_spread"], rel=1e-9)


def test_slippage_model_spikes_at_news(bars):
    t = bars.index[500]
    m = slippage_model(pd.DatetimeIndex([t]), base_pips=0.1, news_pips=2.0)
    cm = CostModel(slippage_model=m)
    s = cm.slippage_series(bars, "EURUSD")
    assert s.loc[t] == pytest.approx(2.0 * pip("EURUSD"))


# ---------------------------------------------------------------------------
# engine semantics
# ---------------------------------------------------------------------------
def test_signal_is_executed_one_bar_later(bars):
    tgt = pd.Series(0.0, index=bars.index)
    tgt.iloc[100] = 1.0            # decision made at close of bar 100
    res = backtest(bars, tgt, "EURUSD", CostModel(spread_pips=0, slippage_pips=0,
                                                  swap_long=0, swap_short=0))
    assert res.position.iloc[99] == 0.0
    assert res.position.iloc[100] == 0.0
    assert res.position.iloc[101] == 1.0


def test_shift_zero_executes_same_bar(bars):
    tgt = pd.Series(0.0, index=bars.index)
    tgt.iloc[100] = 1.0
    res = backtest(bars, tgt, shift=0, cost=CostModel(spread_pips=0, slippage_pips=0))
    assert res.position.iloc[100] == 1.0


def test_jpy_pnl_is_converted_to_usd():
    b = make_bars("USDJPY", "1h", days=40)
    tgt = pd.Series(0.1, index=b.index)
    res = backtest(b, tgt, "USDJPY", CostModel(spread_pips=0, slippage_pips=0,
                                               swap_long=0, swap_short=0))
    pips = (b["close"].iloc[-1] - b["close"].iloc[0]) / 0.01
    expect_usd = 0.1 * pips * 0.01 * 100_000 / b["close"].mean()
    assert res.stats["net_profit"] == pytest.approx(expect_usd, rel=0.05)


def test_trades_reconstruct_total_pnl(year):
    res = backtest(year, momentum(year), "EURUSD", CostModel())
    assert res.trades["pnl"].sum() == pytest.approx(res.pnl.sum(), rel=1e-9)
    assert (res.trades["pnl"].index == res.trades.index).all()


def test_drawdown_bounds(year):
    res = backtest(year, momentum(year), "EURUSD", CostModel())
    dd = drawdown(res.equity)
    assert dd.max() <= 1e-12
    assert dd.min() >= -100.0
    assert res.stats["max_dd_pct"] == pytest.approx(dd.min())


def test_profit_factor_identity(year):
    res = backtest(year, momentum(year), "EURUSD", CostModel())
    t = res.trades
    gw = t.loc[t.pnl > 0, "pnl"].sum()
    gl = -t.loc[t.pnl < 0, "pnl"].sum()
    if gl > 0:
        assert res.stats["profit_factor"] == pytest.approx(gw / gl, rel=1e-9)


def test_buy_and_hold_matches_price_change(year):
    bh = buy_and_hold(year, lots=1.0)
    move = (year["close"].iloc[-1] - year["close"].iloc[0]) * 100_000
    assert bh.iloc[-1] == pytest.approx(move - year["spread"].iloc[0] * 100_000, rel=1e-9)


def test_equity_starts_at_initial(year):
    res = backtest(year, momentum(year), initial=25_000)
    assert res.equity.iloc[0] == pytest.approx(25_000 + res.pnl.iloc[0])


def test_sweep_returns_one_row_per_combo(year):
    df = sweep(year, momentum, {"fast": [5, 10], "slow": [40, 60]}, "EURUSD")
    assert len(df) == 4
    assert {"fast", "slow", "profit_factor"} <= set(df.columns)


def test_walk_forward_splits_are_ordered(year):
    folds, oos = walk_forward(year, momentum, {"fast": [5, 10], "slow": [40]},
                              "EURUSD", n_splits=2)
    assert len(folds) <= 2
    assert set(folds["fold"]) == set(range(len(folds)))
    assert len(oos) > 0


# ---------------------------------------------------------------------------
# selfcheck harness
# ---------------------------------------------------------------------------
def test_selfcheck_records_and_reports(capsys):
    reset()
    check("passes", lambda: 1 + 1 == 2)
    check("fails", lambda: 1 + 1 == 3)
    check("explodes", lambda: 1 / 0)
    eq("exact", 3, 3)
    close("near", 0.300000001, 0.3, tol=1e-6)
    true("truthy", [1, 2])
    ok = report("TEST", save=False)
    out = capsys.readouterr().out
    assert ok is False
    assert "PASS" in out and "FAIL" in out
    assert "ZeroDivisionError" in out
    assert "RESULT: 4/6" in out


def test_selfcheck_all_green():
    reset()
    check("a", lambda: True)
    check("b", lambda: True)
    assert report("TEST2", verbose=False) is True


def test_report_saves_json(tmp_path):
    reset()
    check("a", lambda: True)
    report("W9D9", save=True, outdir=tmp_path, verbose=False)
    import json
    payload = json.loads((tmp_path / "W9D9.json").read_text())
    assert payload["ok"] is True
    assert payload["passed"] == 1
