# The four-week arc

A 28-day, 90% project-based path from "what is a pip" to "here is my parameter-
swept strategy, here is the permutation test that says whether it is real, and here
is what would make me switch it off." Twenty-one notebooks, each ending in an
executable gate.

The sequencing rule is simple: **you cannot skip a link, because the next day
imports it.** Day 2's resampler is fed by Day 1's bars; Day 9's cost model is
applied to Day 8's engine; Day 15's features are screened with Day 3's causality
harness; the capstone reuses every gate in the course. Reading is capped at 20–30
minutes and is chosen to unlock that day's code, not to survey a topic.

| Week | Days | The arc |
|------|------|---------|
| **1** | 1–5 | *Can I trust the data?* Bid/ask, pip value, bars, weekend gaps, resampling, causal indicators, honest charts. Ends with a pipeline you would trust with money. |
| **2** | 8–11 | *Does the backtest tell the truth?* The engine, same-bar bias, the three costs (spread, slippage, swap), exits and gap fills, then three strategies under one cost model. |
| **3** | 15–19 | *Is the edge real?* Features, labels, purged CV, a logistic model, and then the hard part: a permutation null, a second instrument, cost stress, and a pre-registered kill list. |
| **4** | 22–28 | *Would I survive it?* Sizing and ruin, execution and latency, live-vs-expected monitoring, then the capstone: parameter sweep, walk-forward, and a written report. |

Days 6–7, 12–14 and 20–21 are buffer days. They exist because the graded projects
genuinely take two days, and because a course that leaves no slack teaches you to
skip the self-check — which is the one habit this course is trying to build.

---

## Day-by-day

Pre-reads are book chapters (Krishtop, Packt 2023) with a time cap. "Guided task" is
what the TODOs make you build. "Self-check verifies" is what the gate actually tests
— not what it hopes you learned.

### Week 1 — The market and the data

| Day | Notebook | Pre-read (≤30 min) | Guided task | Self-check verifies | Time |
|----:|----------|--------------------|-------------|---------------------|-----:|
| 1 | `w1d1_bid_ask_pips_and_bars` | Ch. 3 "Trade mechanics" + "Trading the FX market – what and how" (~25 min) | `pip_value`, `bid_ask_roundtrip`, `spread_drag`, `to_ohlc`, `add_spread`, `bar_stats`, `spread_by_hour` | pip value for EURUSD and USDJPY; round-trip cost = 2× spread; annualised spread drag on a 0.1-lot book; OHLC inequalities hold (high ≥ max(open, close) ≥ min(...) ≥ low); bars carry a spread column; hourly spread seasonality is monotone in the London/NY overlap | 150 |
| 2 | `w1d2_data_hygiene_resampling_gaps` | Ch. 5 "Navigating through data" + "Data compression" (~25 min) | `to_bars_rule`, `audit_gaps`, `weekend_mask`, `to_tradable`, `resample_ohlc`, `merge_feeds`, `dst_report` | 4h bars over a weekend produce no Friday-22:00–Sunday-22:00 bars; the weekend mask flags exactly the Sunday-open bars; the largest weekday gap is under ~50 h; merging a second feed does not duplicate timestamps; `load_csv` raises on a file with no time column | 150 |
| 3 | `w1d3_indicators_causality_harness` | Ch. 7 "Implementation of TA indicators in Python" (~30 min) | `SMA`, `EMA`, `RSI`, `ATR`, `donchian`, `bollinger`, `zscore`, `no_lookahead` | **Truncation invariance**: computing an indicator on 5 length-truncated frames reproduces the full-frame values exactly; `shift(-1)`, `center=True` and full-sample z-scoring all *fail* the harness; donchian excludes the current bar; RSI matches the reference to 1e-9 | 165 |
| 4 | `w1d4_charts_and_trade_annotations` | Ch. 8 "Visualizing static market data" + "Adding objects to price charts" (~30 min) | `chart_audit`, `three_panel`, `annotate_trades`, `equity_panel` | the audit returns its six smell-test keys; the three-panel figure has 3 axes and a suptitle carrying the stats; trade markers land on the bar of entry/exit, not one off; the equity panel starts at the initial balance | 150 |
| 5 | **`w1p_milestone_data_pipeline`** | none — assessment (skim Ch. 5 §"Data compression" if stuck) | `load_broker_csv` (Date+Time server-time columns), `repair_bars` (drop impossible OHLC, never fill), `integrity_audit`, `to_tradable`, `build_pipeline` | **24 criteria.** Loads the messy export; finds the duplicate rows, the 6-hour Tuesday hole and the 5 impossible bars; cleans without filling; audits clean = True; hourly bars are causal on all three indicators; the final summary dict schema is complete; the whole pipeline is re-runnable twice with identical output | 180 |

### Week 2 — The honest backtest

| Day | Notebook | Pre-read (≤30 min) | Guided task | Self-check verifies | Time |
|----:|----------|--------------------|-------------|---------------------|-----:|
| 8 | `w2d8_backtest_engine_anatomy` | Ch. 11 "Trading app architecture" + "Backtesting – speeding up research" (~30 min) | `align_target`, `apply_shift`, `run_engine`, `mark_to_market`, `trade_log`, `engine_stats` | six engine functions match `fxkit.engine` to 1e-6; `shift=1` never uses the current bar's close; `shift=0` differs and *is* the same-bar bias; the trade log re-sums to the PnL; Sharpe on hourly data uses `sqrt(252*24)` (the day's trap) | 165 |
| 9 | `w2d9_costs_spread_slippage_swap` | Ch. 13 "Average trade and trading costs" (spread, slippage, commission, swaps; pp. 298–305, ~30 min) | `charge_spread`, `charge_slippage`, `slippage_profile`, `swap_charge`, `total_costs`, `cost_attribution` | every cost component reconciles to the engine within 1%; the four components sum to `cost_total`; swap is **sign-aware** (shorts pay the short rate, flat pays nothing); the Wednesday triple-roll is applied; spread cost scales with turnover while swap scales with holding time; the timeframe sweep shows which enemy dominates | 165 |
| 10 | `w2d10_stops_targets_and_exits` | Ch. 10 "Stop orders" + Ch. 9 "Possible execution issues" (~30 min) | `hits_in_bar`, `resolve_ambiguous`, `apply_exits`, `exit_attribution`, `breakeven_win_rate`, `stop_sweep` | stop/target hit detection inside a bar; ambiguous bars (both hit) resolve pessimistically and the impact is reported; gap-throughs fill at `min(open, stop)`; exit attribution sums to the PnL; breakeven win rate = `stop/(stop+target)` (33.3% for 20/40) | 165 |
| 11 | **`w2p_milestone_strategy_comparison`** | Ch. 9 "Alpha classics" (~20 min) | `run_strategy`, `gross_twin`, `strategy_metrics`, `compare_strategies`, `rank_strategies`, `verdict`, `robustness_check` | **22 criteria.** Trend (20/80 SMA), mean-reversion (2σ/100) and breakout (55/20) on identical data and costs; cost drag computed per strategy; PF, expectancy in pips, trades/month and biggest cost column; ranking score `PF/(1+|DD|/20)`; the verdict rule maps PF/DD to trade/paper/reject; the robustness check runs all three at 2× costs | 180 |

### Week 3 — Is the edge real?

| Day | Notebook | Pre-read (≤30 min) | Guided task | Self-check verifies | Time |
|----:|----------|--------------------|-------------|---------------------|-----:|
| 15–17 | `w3d15_features_that_survive` (3-day block, thin scaffold) | Ch. 7 "Digital filters" + "Range indicators", Ch. 13 "Performance revisited" (~30 min) | `build_features`, `make_labels`, `align_xy`, `chrono_split`, `purged_folds`, `rank_ic`, `decile_spread`, `feature_verdict` | 12 causal features with `attrs["warmup"]`; labels never bleed past the horizon; alignment drops rather than fills; purged folds leave a pad of `horizon+embargo`; rank IC is Spearman without scipy; decile spread is monotone for a real feature and flat for noise; the verdict drops |IC| < 0.01 and demands |IC| ≥ 0.02 + monotone + sign-stable | 300 |
| 18 | `w3d18_model_under_purged_cv` | Ch. 13 "Measuring performance – alpha and beta revisited" (~25 min) | `fit_logistic`, `predict_proba`, `proba_to_target`, `evaluate_fold`, `cv_summary`, `threshold_sweep` | the scaler is fitted inside each fold (not before the split); the CV AUC is a probability; predicted probabilities are in (0,1); the threshold sweep trades fewer positions as the threshold rises; the gate refuses a "suspiciously high" AUC without a leakage explanation | 180 |
| 19 | **`w3p_milestone_alpha_defence`** | Ch. 14 "Optimization – the blessing and the curse" (~25 min) | `screen_features`, `stability_report`, `purged_cv`, `holdout_eval`, `permutation_null`, `permutation_test`, `cross_pair_test`, `cost_sensitivity`, `horizon_sensitivity`, `kill_criteria`, `build_defence` | **26 criteria in four bands.** Screening happens on the training block only; the hold-out is evaluated once; the permutation null is actually run (p = (1+#null≥obs)/(1+n)); the second pair is tested; costs are stressed to 3×; horizons 1/6/24 compared; the defence dict has all 15 fields; the verdict is consistent with the criteria met; limitations are quantified, not vague | 180 |

### Week 4 — Would you survive it?

| Day | Notebook | Pre-read (≤30 min) | Guided task | Self-check verifies | Time |
|----:|----------|--------------------|-------------|---------------------|-----:|
| 22 | `w4d22_risk_sizing_drawdown_brakes` | Ch. 13 "Drawdown" + "The power of leverage", Ch. 14 "Money management" (~30 min) | `risk_to_lots`, `notional_leverage`, `drawdown_stats`, `recovery_required`, `risk_of_ruin`, `drawdown_brake` | 1% of $10k over 20 pips = 0.50 lots; stop distance halves size; USDJPY notional is exactly 10× on $10k; drawdown peak/trough/recovery dates are exact; unrecovered DD returns None; `recovery = dd/(1+dd)`; ruin risk is monotone in risk % and 0 at a 100% win rate; the brake blocks ≥ its cooldown and unblocks on recovery | 180 |
| 23 | `w4d23_execution_limits_latency` | Ch. 10 "Types of orders and their simulation" (~30 min) | `limit_fill`, `apply_limit_entries`, `latency_cost`, `size_slippage`, `capacity_curve` | limit fills at the level **or better on a gap-open**; untouched levels return None; fill rates fall as the offset widens and are reported as filled/signals; latency 0 reproduces the plain backtest and delay costs a momentum signal PnL; square-root impact doubles at 4× size; PnL per lot falls with size (capacity) | 180 |
| 24 | `w4d24_backtest_to_live` | Ch. 4 "Trading applications: what's inside" (risk & ordering) + Ch. 14 (~30 min) | `paper_trade`, `reconcile`, `drift_report`, `kill_switch` | fills land in the bar *after* the signal, inside its range; reconciliation compares **machinery** (trade ratio, cost ratio) before PnL; a faithful replay is "replicated", half the fills is "investigate"; drift alerts on a stressed sample but not a calm one; the kill switch is quiet on a rising curve and trips on a 45% crash with specific reasons | 180 |
| 25–28 | **`w4capstone_trading_system_report`** | Ch. 12 "Sample strategy – trend-following" + Ch. 13 "Performance analysis" (~30 min, then work) | `write_hypothesis`, `assert_causal`, `cost_ladder`, `oos_report`, `sweep`, `plateau_score`, `walk_forward`, `permutation_pvalue`, `stress`, `plot_report`, `write_report` | **35 criteria in five bands.** Hypothesis written before results; causality harness on your own signal; four-scenario cost ladder; IS/OOS split respected; 5×5 grid with invalid cells NaN; **plateau vs spike** with synthetic controls; walk-forward re-selects parameters per segment; permutation p-value; five stress rows (second pair, 2× costs, both halves, 4h); three-panel report figure; verdict consistent with a stated rule; ≥3 quantified limitations | 720 |

---

## Grading

| Notebook | Criteria | Pass |
|----------|---------:|-----:|
| W1P | 24 | 16 |
| W2P | 22 | 15 |
| W3P | 26 | 18 |
| Capstone | 35 | 24 (≈65/100) |

Projects gate progression; day notebooks are formative — finish them, but the gate
that counts is the Friday one. The capstone's 35 criteria are weighted by band
(design 15, integrity 25, sweep 20, robustness 25, report 15), so a strategy that
reports an honest failure with a full robustness suite scores higher than a
profitable-looking one with no permutation test.
