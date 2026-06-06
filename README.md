# OptionEdge_AI v11.28 — Trade Decision Intelligence

This package includes the v11.28 hard MTF Trade Decision Intelligence patch. See `RELEASE_NOTES_v11_28.md` for implementation details.

# OptionEdge_AI v11.25 Dashboard Fix Pack

# OptionEdge_AI v4 — Real-Live-Data-Only Build

OptionEdge_AI is a standalone NIFTY/BANKNIFTY options intelligence and execution-preparation tool. It is designed with VELTRIX-style engineering discipline, but it is **not merged into VELTRIX**.

## v4 focus

This version upgrades the tool from foundation/live-hooks to a production-safety architecture:

- fail-fast config validator
- Kite-only live snapshot provider for PAPER, SHADOW, RESTRICTED and LIVE
- demo/sample fallback removed from the decision path
- full option-chain quality scoring
- OI walls, PCR, max-pain, liquidity, spread, stale-row detection
- bid/ask-mid based price references
- IV/Greeks calibration hooks with expiry time handling
- time-of-day regime intelligence
- event-risk-aware strategy scoring
- strategy score breakdown logging
- net-of-cost risk-reward with brokerage/STT/GST/slippage buffer
- strategy-specific entry and exit plans
- continuous portfolio Greeks/margin risk snapshot
- hard pre-trade risk gate
- multi-leg hedge-first live execution sequencing
- partial-fill recovery cancel hook
- circuit breaker
- advanced CSV logs for decisions, risk, RR, strike selection, executions, learning

## Install

```bash
cd OptionEdge_AI
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Run one cycle in PAPER mode

```bash
python -m optionedge_ai.main --config config/app_config.yaml --once
```

PAPER mode also requires real Kite market data. PAPER means virtual execution only; it does not mean fake/sample data. If Kite credentials or instrument master are missing, the tool fails validation or returns NO_TRADE instead of using synthetic prices.


## Real live-data rule

OptionEdge_AI never uses sample/demo data for PAPER, SHADOW, RESTRICTED, or LIVE decisions. The execution mode and the market-data source are separate concepts:

```text
PAPER      = real Kite market data + virtual fills
SHADOW     = real Kite market data + no orders
RESTRICTED = real Kite market data + safety-gated broker execution
LIVE       = real Kite market data + full safety-gated broker execution
```

If Kite credentials, instrument master, quotes, option chain rows, or data quality checks fail, the system must produce `NO_TRADE` or fail validation. It must not synthesize prices.

## Refresh Zerodha instruments

```bash
set KITE_API_KEY=your_api_key
set KITE_ACCESS_TOKEN=your_access_token
python -m optionedge_ai.main --config config/app_config.yaml --refresh-instruments
```

This creates/updates:

```text
data/instruments/kite_instruments.csv
```

## Live order gates

Real orders require all gates:

```yaml
app:
  mode: RESTRICTED   # or LIVE

data:
  source: KITE
  allow_demo_fallback: false

execution:
  allow_real_orders: true
  dry_run_live_orders: false
```

And terminal confirmation:

```bash
set OPTIONEDGE_ALLOW_LIVE_ORDERS=YES_I_UNDERSTAND_THE_RISK
```

If any gate is missing, the live executor refuses to place orders.

## Recommended live progression

1. PAPER mode with Kite live market data and virtual execution
2. SHADOW mode with Kite live market data and real broker positions, but no orders
3. RESTRICTED mode with dry-run live orders
4. RESTRICTED mode with one-lot real order after manual verification
5. LIVE mode only after replay, paper, shadow and restricted logs are reviewed

## Logs

CSV logs are written under:

```text
data/logs/
├── config_validation/
├── decisions/
├── risk/
├── risk_reward/
├── strike_selection/
├── executions/
├── trades/
├── learning/
└── alerts/
```

These logs include decision IDs and schema versioning for future self-learning.

## Important risk note

This project is code infrastructure, not financial advice. Real trading can lose capital. Before live deployment, calibrate charges, slippage, margin, order behavior, symbol resolution and broker reconciliation with small-size controlled tests.

## Phase 5: Emergency Control & Disaster Recovery Layer

This version adds production-safety controls required before live options execution:

- Full persistent kill switch (`emergency/kill_switch_engine.py`)
- Manual override controller (`manual_control/manual_override_controller.py`)
- Runtime state store with atomic JSON checkpoints (`state_store/state_store.py`)
- Disaster recovery manager (`recovery/disaster_recovery_manager.py`)
- Restart state reconciler (`recovery/restart_state_reconciler.py`)
- Emergency square-off engine (`emergency/emergency_squareoff_engine.py`)
- Continuous position limit enforcement (`position_supervisor/position_limit_enforcer.py`)
- Order supervisor for stale/rejected/open orders (`order_supervisor/order_supervisor.py`)
- Broker-confirmed hedge-first execution in live executor
- Strict log identifiers: `schema_version`, `decision_id`, `trade_id`, `snapshot_id`

### Manual override commands

Create a manual command and exit:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --manual-command PAUSE_TRADING --reason "operator pause"
python -m optionedge_ai.main --config config/app_config.yaml --manual-command RESUME_TRADING --reason "operator resume"
python -m optionedge_ai.main --config config/app_config.yaml --manual-command KILL_SWITCH --reason "risk incident"
python -m optionedge_ai.main --config config/app_config.yaml --manual-command CLEAR_KILL_SWITCH --reason "post review cleared"
python -m optionedge_ai.main --config config/app_config.yaml --manual-command FORCE_SQUARE_OFF --reason "emergency flatten"
python -m optionedge_ai.main --config config/app_config.yaml --manual-command CANCEL_ALL_ORDERS --reason "cancel stale orders"
```

The next normal run consumes the command, writes it to `data/control/manual_command_history.jsonl`, and logs the action.

### Hedge-first execution policy

In `RESTRICTED` or `LIVE` mode, multi-leg live execution now follows this rule:

1. Resolve all symbolic option legs to exact Zerodha `NFO:tradingsymbol` values.
2. Submit BUY hedge legs first.
3. Poll broker order status until each hedge is `COMPLETE`.
4. If any hedge fails, times out, or partially fills, cancel open orders and block risky legs.
5. Submit SELL/risky legs only after all hedges are confirmed filled.
6. If a risky leg fails/partially fills, cancel open orders and return recovery metadata for emergency handling.

### Restart recovery behavior

On startup, the system checks:

- persisted kill-switch state
- broker open positions
- broker pending orders
- stale/rejected order state
- margin/position limit state

If active positions or pending orders are detected at boot, trading is paused and recovery/audit logs are written.

### Important

This version is still default-safe: `PAPER` mode uses real Kite data and virtual execution, while live orders require all explicit gates:

```yaml
app:
  mode: RESTRICTED  # or LIVE
execution:
  allow_real_orders: true
  dry_run_live_orders: false
```

```bash
set OPTIONEDGE_ALLOW_LIVE_ORDERS=YES_I_UNDERSTAND_THE_RISK
```

## v6 — Institutional Option Chain & Greeks Intelligence Upgrade

This version upgrades the derivatives intelligence layer beyond basic option-chain and Black-Scholes calculations.

### Option-chain intelligence added

- Real-time full-chain refresh ready by expiry snapshot input
- OI change velocity
- Volume/OI anomaly detection
- Bid/ask depth imbalance
- Strike-wise liquidity ranking
- Expiry-wise chain comparison
- Call/put skew by strike
- ATM/ITM/OTM zone strength
- Support/resistance confidence from OI shift
- Fresh writing vs unwinding classification
- Dealer gamma approximation/proxy
- Expected move boundaries
- Chain compression/expansion detection

### Greeks intelligence added

- Bid/ask-mid IV calculation
- IV surface construction
- Volatility smile extraction
- Skew curve analysis
- Term structure analysis
- Expiry-aware time decay
- Market-hours adjusted expiry time
- Spot/futures reference model
- Forward price calculation
- IV smoothing
- Bad IV rejection
- Far OTM stabilization via quality filtering/smoothing
- Single-option Greeks
- Full-chain Greeks
- Proposed-position Greeks
- Portfolio/proposed-trade Greeks aggregation
- Regime-adjusted Greeks multiplier
- Scenario Greeks
- Vol-shock simulation
- Gamma exposure map
- Vanna/charm decay map

### Important production note

Dealer gamma exposure is a proxy, not a true dealer-position feed. It is used as a risk modifier, not as a standalone trading signal.


## v7 — MTF Chart Pattern Intelligence

This version adds a confirming chart-intelligence layer. The system uses real Kite market data in PAPER/SHADOW/LIVE modes, builds MTF candles from historical intraday data where available, detects candlestick/classical/market-structure/option-context patterns, scores MTF alignment, VWAP, volume, support/resistance and invalidation levels, then feeds the chart score into final strategy scoring.

Decision flow:

```text
OI + Greeks + IV + Regime + Risk + News/Event
        +
MTF Chart Pattern Confirmation
        ↓
Final Trade Decision
```

Chart patterns are treated as confirmation, not standalone trade signals.

## v8 — SQLite Trade Audit Logging

OptionEdge_AI now maintains a dedicated SQLite trade audit database for every trade-like execution in PAPER, SHADOW, RESTRICTED, or LIVE modes. CSV logging can still be used, but trade audit storage is enabled independently through:

```yaml
storage:
  db:
    url: sqlite:///data/optionedge_ai.db
    trade_audit_enabled: true
    init_schema_on_start: true
```

Initialize or upgrade the DB schema:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --init-trade-db
```

Check trade DB summary:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --trade-db-summary
```

Trade audit tables:

- `trade_audit` — one master row per paper/live trade with strategy, RR, risk, chart, regime, PnL fields, and raw JSON context.
- `trade_legs` — one row per option leg, including strike, expiry, CE/PE, BUY/SELL, qty, price, Greeks, and broker symbol.
- `trade_events` — lifecycle events for trade creation, recovery, future exits, square-off, and audit notes.
- `trade_decision_context` — full decision context for replay and explainability.
- `trade_learning_features` — future self-learning dataset with pending outcome fields, MAE/MFE, net PnL, and labels.

Every DB row enforces:

- `schema_version`
- `decision_id`
- `trade_id`
- `snapshot_id`

This is designed so paper trades and live trades can later be analyzed uniformly for strategy edge validation, self-learning, replay, risk review, and model training.

## Phase 9: Telegram + Console + CSV/SQLite Alert Notifications

OptionEdge_AI now supports this alert flow:

```text
AlertManager
    ↓
NotificationRouter
    ↓
TelegramNotifier
ConsoleNotifier
Csv/Db Alert Logger
```

WhatsApp is intentionally not included in this phase.

### Configure in `config/app_config.yaml`

All notification settings are inside the config file as requested:

```yaml
notifications:
  enabled: true
  global_min_severity: WARNING

  console:
    enabled: true
    min_severity: WARNING

  telegram:
    enabled: false
    bot_token: "PUT_YOUR_TELEGRAM_BOT_TOKEN_HERE"
    chat_id: "PUT_YOUR_TELEGRAM_CHAT_ID_HERE"
    min_severity: ERROR

  alert_logger:
    enabled: true
    channels: [CSV, DB]
    csv_path: data/logs/alert_audit
    db_url: sqlite:///data/optionedge_ai.db
```

### Telegram setup

1. In Telegram, open `@BotFather`.
2. Create a bot and copy the bot token.
3. Send a message to your bot once.
4. Get your `chat_id` using Telegram Bot API tools or any chat-id helper bot.
5. Put `bot_token` and `chat_id` in `config/app_config.yaml`.
6. Set `telegram.enabled: true`.

### Security warning

Because credentials are stored in the YAML config file, keep `config/app_config.yaml` private. Do not upload it to public GitHub or share it with anyone.

### Alert audit output

CSV alert audit files are saved here:

```text
data/logs/alert_audit/alert_audit_YYYY-MM-DD.csv
```

SQLite alert audit rows are saved in table:

```text
alert_audit
```

## v10 — Professional Market Context & Institutional Activity Upgrade

This cumulative version adds the previously partial/missing professional workflow areas:

- Institutional activity context: FII/DII cash flow, participant derivatives, index futures/options pressure, long-short proxy.
- Global context: GIFT Nifty, US market, crude oil, dollar index, bond yield, India VIX file-backed context.
- Order-flow proxy: market-depth imbalance, aggressive flow proxy, delta-volume proxy, absorption, liquidity sweep detection.
- Market profile: intraday volume-profile proxy, POC, value-area high/low, inside/above/below value state.
- Buyer/Seller intelligence: buyer favorability, seller favorability, theta/gamma edge, IV expansion/crush probability.
- Professional pre-market workflow: market bias builder, daily trade plan builder, pre-market report generator.
- Strategy score integration: professional context now affects strategy scoring and penalties.
- Logging: professional context and pre-market report are logged through the existing LogRouter.

### Optional input files

The following files are included as neutral templates. Fill them with real values if you want the context engines to influence decisions more strongly:

- `config/global_context.csv`
- `config/fii_dii_cash.csv`
- `config/participant_derivatives.csv`

If these files are not updated, the system safely returns neutral context rather than inventing data.


## Paper/Shadow Validation Dashboard

Generate a self-contained HTML + JSON report from SQLite trade audit logs and CSV fallback logs:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --validation-dashboard
```

Optional filters:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --validation-dashboard --dashboard-mode PAPER --dashboard-instrument BANKNIFTY --dashboard-from 2026-05-01 --dashboard-to 2026-05-31
```

Output files are saved by default under:

```text
data/reports/validation_dashboard/
```

The dashboard includes total trades, closed trades, win rate, profit factor, net P&L, expectancy, max drawdown, streaks, strategy-wise performance, regime-wise performance, time-segment performance, chart-direction performance, final-score buckets, RR buckets, alert summary and validation recommendations.

## v11.2 Strategy Eligibility + Rejection Summary Patch

This release hardens the decision process after live-paper log analysis.

### What changed

- Strategy eligibility is now checked before scoring.
- Short-gamma volatility-selling strategies such as `delta_neutral_short_straddle`, `delta_neutral_short_strangle`, and `iron_fly` are rejected before scoring in trend, breakout, or range-expansion regimes.
- Bullish strategies are blocked against strong bearish chart confirmation, and bearish strategies are blocked against strong bullish chart confirmation.
- Candidate scores now include `raw_score`, `adjusted_score`, `normalized_score`, `final_trade_score`, `rank`, and `eligibility_status` so every candidate no longer saturates at `100.0`.
- Rejection reasons are classified into stable categories such as `LOW_RR`, `LOW_POP`, `NEGATIVE_EV`, `REGIME_STRATEGY_MISMATCH`, `CHART_STRATEGY_CONFLICT`, `SYMBOL_RESOLUTION_FAILED`, and `INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN`.
- Strike legs must resolve to Zerodha `tradingsymbol`, `instrument_token`, and `lot_size` before execution when `execution.require_symbol_resolution_before_execution: true`.
- Negative or unknown broker margin now fails the pre-trade risk gate when `risk.require_positive_margin: true`.
- Missing professional context inputs are explicit and no longer silently treated as neutral unless `professional_context.treat_missing_external_data_as_neutral: true`.
- Pre-market report logging is de-duplicated with `pre_market.once_per_session: true`.

### New logs

- `data/logs/decision_summary/decision_summary_YYYY-MM-DD.csv` — readable decision summary.
- `data/logs/trade_candidates/trade_candidates_YYYY-MM-DD.csv` — every candidate, rank, score, eligibility status and rejection reason.
- `data/logs/daily_activity_summary/daily_activity_summary_YYYY-MM-DD.csv` — running scan/trade/rejection counters.
- `data/logs/decision_raw/decision_raw_YYYY-MM-DD.jsonl` — full raw nested decision audit.
- `data/logs/professional_context_raw/professional_context_raw_YYYY-MM-DD.jsonl` — full nested professional context audit.

### Important settings

```yaml
execution:
  require_symbol_resolution_before_execution: true

risk:
  require_positive_margin: true

professional_context:
  treat_missing_external_data_as_neutral: false

pre_market:
  once_per_session: true
```

Use `decision_summary` and `trade_candidates` for day-to-day review. Use `decision_raw` only for deep debugging or replay/audit.

## v11.3 Browser Daily Dashboard

This build includes a modern browser dashboard that can run in parallel with the PAPER/SHADOW trading loop.

### VS Code Run and Debug options

Use either:

- `OptionEdge_AI - Continuous Paper + Browser Dashboard` — starts the trading loop and dashboard together.
- `OptionEdge_AI - Browser Dashboard Server` — starts only the dashboard server. Use this if the trading loop is already running in another VS Code session.

Default dashboard URL:

```text
http://127.0.0.1:8055
```

### Dashboard features

- Date range selection for backdated history.
- Mode filter: PAPER / SHADOW / RESTRICTED / LIVE.
- Instrument filter: NIFTY / BANKNIFTY.
- Auto-refresh while the system is running.
- Average daily net P&L vs ₹1000 target.
- Win rate, profit factor, drawdown, max daily loss, loss streak.
- Live-readiness checklist.
- Decision status and rejection reason charts.
- Recent decisions, trade candidates, executions, alerts and trades.
- SQLite table browser for `trade_audit`, `trade_legs`, `trade_events`, `trade_decision_context`, `trade_learning_features`, `alert_audit`, and `log_records` when present.
- CSV log browser for decision summary, trade candidates, daily activity, risk/reward, executions, alerts and related logs.

### CLI usage

Start dashboard only:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --dashboard-server
```

Start trading loop and dashboard together:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --with-dashboard
```

Disable auto-open browser:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --dashboard-server --dashboard-no-browser
```

### Config

```yaml
dashboard_server:
  enabled: true
  host: 127.0.0.1
  port: 8055
  auto_open_browser: true
  refresh_seconds: 30
  default_date_range: TODAY
  show_db_tables: true
  show_csv_logs: true
```

Keep LIVE mode disabled until dashboard evidence shows stable PAPER/SHADOW performance.


## v11.5 Chart Intelligence Upgrade

This version upgrades chart intelligence without changing the shared decision flow between PAPER and LIVE mode.

- PAPER = live market data + same decision logic + virtual execution.
- LIVE = live market data + same decision logic + Zerodha execution adapter.

Added Level-1 enhancements: RSI, MACD, ADX and moving-average alignment context.
Added Level-2 enhancements: gap behavior, trend exhaustion, weak breakout classification and impulse/pullback/compression phase classification.
Added Level-3 Smart Money Chart Intelligence in balanced mode: order blocks, breaker-style zones, fair value gaps, liquidity pools, buy-side/sell-side liquidity, CHoCH/MSS, displacement candles, inducement, stop hunt, premium/discount zones and accumulation/distribution context.
Added Level-4 extension: 1h and 1d timeframes are supported through `chart_intelligence.timeframes`.

Smart Money Chart Intelligence is not a standalone trade trigger. It is a confidence adjuster, invalidation helper, trap detector and risk modifier. Hard rejection is reserved only for major high-confidence conflicts.


## v11.6 Chart Intelligence Alerting & Dashboard Events

Chart intelligence now produces compact operator-facing events in addition to the full raw chart audit.

Logs:

```text
data/logs/chart_intelligence/      # full chart snapshot CSV
data/logs/chart_events/            # compact chart update/event CSV
data/logs/alert_audit/             # notification delivery audit
```

SQLite:

```text
data/optionedge_ai.db → chart_events table
```

Dashboard:

```text
http://127.0.0.1:8055 -> Chart Alerts section + pop-up toasts
```

Telegram:

Enable Telegram in `config/app_config.yaml`; category `CHART_INTELLIGENCE` is already included. The system alerts only significant chart updates by default, such as direction changes, high-confidence patterns, SMC major conflicts, and chart-approval changes. All chart updates are still logged.


## v11.7 Live Readiness + Partial Exit Intelligence

This version adds shared PAPER/LIVE decision policy, restricted-live controls,
advanced partial-exit/scale-out logic, breakeven and trailing-stop management,
position lifecycle persistence, exit order routing, live dry-run checks, broker
reconciliation alerts, and a live-readiness checklist.

Important: PAPER and LIVE use the same decision pipeline. PAPER uses virtual
execution; LIVE uses Zerodha execution after live-readiness gates pass.


## v11.9 Professional Intelligence Expansion

This release adds a modular scanner layer, indicator plugin system, decision fusion engine, advanced risk helpers, backtesting/replay foundation, observability/audit utilities and professional Telegram trade setup cards. These modules are designed as shared intelligence components: PAPER, SHADOW, RESTRICTED_LIVE and LIVE must use the same decision inputs; only the execution adapter changes.

New packages:
- `scanner/` — MTF scanner, breakout/retest, ORB/gap, volume spike and trend strength intelligence.
- `indicators/` — registry-driven indicator plugins with RSI, MACD, EMA, VWAP, Bollinger Bands, Supertrend proxy and alpha-pro fusion scaffolding.
- `decision/` — decision fusion, confidence scoring, conflict resolution, trade grading and final action logic.
- `backtesting/` — historical loader, candle replay, trade simulator, slippage/brokerage models and performance analyzer.
- `observability/` — decision trace, signal audit, latency, data quality and system health monitors.
- `risk/` additions — position sizing, drawdown guard, cooldown, consecutive loss guard, capital allocation and expiry-day risk controller.

Configuration is appended to `config/app_config.yaml` under `market_scanner`, `indicator_plugins`, `decision_fusion`, `advanced_risk`, `backtesting`, `observability` and `telegram_cards`.


## v11.10 Professional Intelligence Hardening

This build upgrades v11.9 expansion modules from lightweight placeholders to production-style components: institutional scanner models, indicator plugin contract, weighted decision fusion, risk sizing/guards, backtesting analytics, observability stores, and dashboard intelligence panels.

## v11.11 Dashboard Integration Fix

This patch makes the dashboard navigation and newly added intelligence analytics fully visible:

- Fixed dead sidebar anchors for Timeline, DB/CSV, Trades, Intelligence and Observability sections.
- Added professional dashboard panels for Scanner, Indicator Plugin Signals, Decision Fusion, Signal Audit, Backtesting, Advanced Risk Controls and Observability.
- Added KPI cards for scanner signals, indicator signals, fusion records, risk-control events, observability events and backtest reports.
- Added charts for scanner direction mix, indicator score mix, trade-grade distribution, risk-control events and observability health.
- Added table views for `scanner_events`, `indicator_signals`, `decision_fusion`, `signal_audit`, `risk_controls`, `backtest_reports`, `observability_events` and `chart_events`.
- Dashboard log reader now supports CSV, JSONL and JSON files. This is important because decision fusion and explainability logs often use JSONL.



## v11.12 — Live Chart Cockpit Dashboard

This build adds the Trading Command Center dashboard upgrade on top of v11.11:

- Professional light-theme command-center layout with OptionEdge_AI logo and one-line product description.
- Fixed top status bar for mode, market session, Kite, Telegram, kill switch, open positions, candle freshness and risk health.
- Live Chart Cockpit with symbol tabs, timeframe selector and lightweight Canvas rendering for performance.
- Candlestick chart payload API: `/api/live-chart`.
- Entry, exit, partial exit, SL, target, trailing SL, breakeven and invalidation overlays.
- Chart pattern / SMC event annotations.
- Trade lifecycle timeline linked with chart context.
- Decision explanation panel: regime, chart direction, pattern, RR, POP, net EV and rejection reason.
- Linked option-chain panel for ATM/selected/hedge strike, PCR, max pain, IV skew, expected move and liquidity.
- Live position monitor and partial-exit visibility.
- Advanced analytics: equity curve, rejection funnel, scanner, indicators, decision fusion, risk, alerts, chart intelligence and backtest sections.
- Performance controls: capped candle count, selected-symbol loading, configurable refresh interval and Canvas renderer.

Recommended Telegram bot description:

`AI-powered NIFTY/BANKNIFTY options command center for live market intelligence, risk-controlled decisions, and execution-ready trading operations.`


## v11.13 Simplified Professional Dashboard UX

This patch reorganizes the browser dashboard into workflow-based pages so analysis is easier and the interface is no longer cluttered.

Pages:
- Command Center: operator-safe default overview.
- Live Chart Cockpit: candles, overlays, position context, decision explanation.
- Open Positions: active trade and partial-exit tracking.
- Daily Review: P&L, equity, drawdown, rejection funnel.
- Intelligence Lab: scanner, indicators, chart events, decision fusion.
- Risk & Safety: readiness, risk health, broker/safety status.
- Logs / DB: advanced debug-only area.

Performance rules:
- Heavy analytics are rendered only when the page is opened.
- Live chart loads only selected instrument/timeframe.
- Raw DB/CSV browser is hidden from the default operator view.
- Tables are capped and searchable.

## Console Output Capture Logger

This build captures VS Code/terminal console output to a daily log file while still printing normally to the console.

Default path:

```text
data/logs/console/console_YYYY-MM-DD.log
```

Config:

```yaml
logging:
  console_capture:
    enabled: true
    include_stdout: true
    include_stderr: true
    log_dir: data/logs/console
    use_combined_file: true
    combined_prefix: console
```


## v11.18 Trade Lifecycle Safety & Duplicate Position Guard

Adds deterministic trade signatures, duplicate open-trade blocking, same-direction/opposite-direction exposure gates, conservative pyramiding defaults, paper/live shared pre-execution guard, parent-trade/open-position consolidation, and duplicate-block audit logs.


## v11.20 Market Prediction Intelligence

OptionEdge_AI now includes a dedicated advisory Market Prediction Intelligence layer. It produces probabilistic next-candle and market-move forecasts, fakeout/trap risk, breakout/reversal/continuation context, option premium decay risk, entry quality grading, exit warnings, stop-loss survival checks, trade-failure risk and no-trade-zone guidance.

A separate browser dashboard page named **Market Prediction** explains these features in simple language for non-traders. The prediction layer is advisory only; final trades still pass through the strategy, risk, execution and position-protection layers.


## v11.21 Unified Capital Safety Layer

This build includes a mandatory unified capital gate before paper/live order placement.

- PAPER mode checks `PaperWalletProvider` and the persistent paper wallet state.
- LIVE mode checks `BrokerWalletProvider` and uses `min(configured_capital, broker_available_cash)`.
- Capital-rejected trades are logged everywhere: capital events, executions, trade candidates, alerts, and dashboard.
- Dashboard has a dedicated **Capital Safety** page showing configured capital, available capital, allowed capital per trade, and capital rejected trades.

Core rule: **NO CAPITAL APPROVAL = NO TRADE**.

## v11.22 — Professional English Dashboard Copy Fix

This patch replaces user-facing Hindi/Hinglish dashboard and capital-rejection messages with simple professional English copy. The capital safety architecture remains unchanged.

Updated areas:
- Market Prediction Intelligence cards
- Dashboard operator guidance text
- MTF alignment plain-English summaries
- Capital rejection user-facing messages
- Simple action guidance for prediction intelligence


## v11.23 Capital Dashboard Visibility Fix

Capital-related rejection details are now visible in two places:

1. Main sidebar → **Capital & Rejection Safety**
2. Command Center → **Capital Gate Rejections** table

The direct browser route is also supported with `#capital` at the end of the dashboard URL.

This page shows configured capital, available/effective wallet capital, allowed capital per trade, capital rejection count, rejected trades, and all capital gate events for both PAPER and LIVE modes.


## v11.27 Professional Command Dashboard

- Rebuilt realtime dashboard into an OptionEdge-branded professional command-center layout.
- Added light/dark theme toggle with local browser persistence.
- Added professional sidebar, top filter bar, KPI cards, command grids, capital safety view, prediction view, broker-style cockpit canvas, risk/rejection audit, and Excel export entry point.
- The design is inspired by professional trading analytics workflows while keeping OptionEdge_AI's own UI identity.
- Defensive table/card rendering prevents payload-shape errors such as `cards.map is not a function`.
"# OptionEdge_AI" 
"# OptionEdge_AI" 
