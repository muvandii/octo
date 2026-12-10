# Forex backtesting in notebooks — the gotchas that actually cost money

Each one of these has silently destroyed someone's backtest. They are ordered by how
often they bite, not by how clever they are. Every entry names the notebook in this
course where it is demonstrated with a fixture and a gate.

---

## 1. Bid/ask: you never trade the mid

Your bars are built from the mid. You buy at the ask and sell at the bid, and the
spread is charged **on every turn** — in and out, so twice per round trip, and twice
again when you flip from long to short (a flip is two turns, not one).

The 0.8-pip spread on EURUSD looks trivial until you annualise it: 0.8 pips × 2
turns × 252 days on a 1-lot book is **~40%/year of notional**. Most intraday FX
"strategies" that look profitable are picking up 2–4 pips per trade against an
environment that charges 1.6. That is not an edge, it is a rounding error in your
favour.

**Rule:** the cost model is priced off the bar's own `spread` column, never a
constant, and it is in the very first backtest — not added in Week 3.
→ *W1D1 (`spread_drag`, `bid_ask_roundtrip`), W2D9 (`charge_spread`)*

## 2. Weekend gaps are not data

The FX market closes Friday ~22:00 UTC and reopens Sunday ~22:00 UTC. Two things go
wrong if you ignore this:

* **Resampling creates phantom bars.** A 4-hour resample across the weekend produces
  bars stamped Saturday and Sunday that contain a single tick or nothing at all.
  Then an indicator computes a "daily return" from a bar that spans 49 hours.
* **Gap risk is real but invisible.** A stop placed Friday at 1.0850 can open Sunday
  at 1.0790. The stop fills at the *open*, not the stop price — a 60-pip loss where
  your model said 20.

**Rule:** drop weekend rows, never forward-fill across them, and make gap-throughs
fill at `min(open, stop)` for longs and `max(open, stop)` for shorts.
→ *W1D2 (`weekend_mask`, `audit_gaps`), W2D10 (`apply_exits` gap handling)*

## 3. Swap is charged per night, sign-aware, and tripled on Wednesday

Overnight financing is not a rounding detail for anything held more than a day — in
this course's own reference backtest it is the **largest single cost component** and
it has the opposite sign to the others.

Three things people get wrong:

* **Sign.** A short position earns or pays the *short* rate, which is not the
  negative of the long rate. Charging `abs(position) × long_rate` makes every short
  pay the long rate — a silent, systematic bias in favour of shorts.
* **Flat pays nothing.** If you are out of the market, there is nothing to finance.
* **Wednesday triple.** Spot FX settles T+2, so the Wednesday roll carries the
  weekend: three days of swap in one hit. Miss it and your carry is off by ~40%.

**Rule:** charge swap on the position held *at the roll flag*, once per calendar day,
sign-aware, with the Wednesday triple. Reconcile it to the engine before you trust
any PnL.
→ *W2D9 (`swap_charge`, `total_costs`); the engine is pinned by
`test_swap_is_sign_aware` and `test_flat_position_pays_no_swap`*

## 4. Timestamp alignment: the off-by-one that invents alpha

The classic. Your signal is computed at the close of bar *t*. If you execute at the
close of bar *t*, you have used information you did not have until the bar finished —
and in a trending market that single bar of look-ahead generates a beautiful equity
curve that dies the moment it goes live.

Related alignment traps, all real:

* **Server time vs UTC.** Broker exports are usually GMT+2/+3 with EU DST. Load them
  as UTC and every session boundary is wrong by 2–3 hours, which quietly reshuffles
  your "London open" strategy.
* **Resampling labels.** `resample("1D")` labels the bucket by its *start*; a daily
  bar stamped 00:00 contains that day's trading, which is fine — but a 4h bar
  labelled 20:00 contains 20:00–24:00, not 16:00–20:00.
* **DST.** Twice a year the broker's server clock shifts and the local session
  boundary moves an hour. A strategy keyed to "08:00 server time" trades a different
  hour for half the year.

**Rule:** UTC everywhere, `shift=1` for execution, and a truncation harness on every
indicator you write. If recomputing on truncated data changes a past value, you have
found look-ahead.
→ *W1D3 (`no_lookahead` runs full vs 5 truncated frames), W2D8 (`apply_shift`)*

## 5. Overfitting: the parameter that only works once

The single most expensive mistake, and the only one that a backtest cannot detect
about itself.

Symptoms, in order of how easy they are to miss:

* The best parameter cell is a **spike** — surrounded by bad neighbours. A real
  effect is a plateau: it works at 18/76 as well as at 20/80, because the mechanism
  does not care about the exact crossover length.
* The in-sample curve is smooth and the out-of-sample curve is flat. You did not find
  an edge; you fitted a path.
* Your AUC of 0.58 is impressive until you build the permutation null and discover
  that shuffled labels also produce 0.53 on this sample size.
* You tried 40 variants, kept the best, and reported its statistics as if it were the
  only one you tried. That is a selection effect, not a result: the expected maximum
  of 40 random strategies is well above zero.

**Rule:** pre-register the hypothesis and the kill criteria *before* looking at the
results. Report the grid, not the winner. Run a permutation test. Run a walk-forward
that re-selects parameters in each segment. Test a second instrument. If the effect
survives all five, it might be real; if it survives none, you have learned something
worth more than a backtest.
→ *W3P (permutation null, 26 criteria), capstone (`plateau_score`, `walk_forward`,
`permutation_pvalue`)*

## 6. Same-bar fills hide inside the bar

If your bar is `high 1.0900 / low 1.0850` and both your stop (1.0855) and target
(1.0895) are inside it, you cannot know which was hit first from OHLC data. Backtests
that resolve this in your favour are not backtests, they are wishful thinking.

**Rule:** resolve ambiguity pessimistically (assume the stop), and *report the
fraction of trades affected*. If 30% of your trades are ambiguous, your PnL has a
30%-sized error bar.
→ *W2D10 (`resolve_ambiguous`, `ambiguity_impact`)*

## 7. Sharpe on the wrong series

`pnl[pnl != 0]` (only the bars where you traded) and `pnl` (every bar) give completely
different Sharpe ratios and neither is wrong — but they answer different questions,
and mixing them across timeframes produces comparisons that look like findings.

**Rule:** use the full equity series and annualise with the right factor:
`sqrt(252)` for daily, `sqrt(252*24)` for hourly, `sqrt(252*24*60)` for 1-minute.
→ *W2D8 (the hourly-vs-daily Sharpe trap is a graded criterion)*

## 8. Leverage, sizing, and the drawdown you cannot recover from

A 0.1-lot EURUSD position is ~$11,000 of notional: **1.1× a $10,000 account**. Ten of
them is 11×, and your broker will allow it. Meanwhile the arithmetic of recovery is
brutal: −50% needs +100%, −70% needs +233%.

**Rule:** size by risk per trade (a stop-distance-based lot calculation), cap total
notional, and pre-register the drawdown at which you stop trading.
→ *W4D22 (`risk_to_lots`, `notional_leverage`, `recovery_required`,
`drawdown_brake`)*

## 9. Your limit order did not fill, and that is a selection bias

A limit order guarantees price, not execution. Backtests that fill a limit whenever
the bar *touches* the level overstate fills — real orders sit in a queue, and a level
touched for one tick is often not reached by *your* order. Worse, the trades that do
fill are disproportionately the ones where the market came back to you, i.e. the ones
about to reverse.

**Rule:** report `filled / signals`, model fills probabilistically with a volume
proxy, and compare the PnL of filled versus skipped signals. If the skipped ones were
the winners, your "improvement" is a bias.
→ *W4D23 (`apply_limit_entries`, fill rate as a graded column)*

## 10. Comparing a paper run to a backtest by PnL

A paper run that loses money while replicating the backtest's trade count, costs and
frequency is **working** — the loss is variance. A paper run that makes money with 3×
the expected fills is **broken**, and the profit is a bug.

**Rule:** reconcile machinery first (trade ratio, cost per trade, slippage), PnL
second, and only if the first reconciles. Write the kill switch before you need it.
→ *W4D24 (`reconcile`, `drift_report`, `kill_switch`)*

---

## A note on this course's data

`data/*.csv` is synthetic but structurally honest: weekend gaps, session volatility,
overnight spread widening, rollover swap flags, and a deliberately broken broker
export. When you plug in a real OANDA/Dukascopy/FXCM download, expect three new
problems that synthetic data cannot teach you: **missing bars inside sessions** (feed
drops), **spread shocks around news** (a 0.8-pip pair becoming 4 pips for 90 seconds),
and **a timestamp convention you have to verify rather than assume**. Add each one to
your audit before you trust the results.
