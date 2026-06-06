# OptionEdge_AI v11.28.72 - Market-Time Data Unsafe Fast-Recovery Patch

## Purpose
Fixes the issue where `CYCLE_STARTED` appears and the system spends minutes inside the symbol scan even after live data truth is already unsafe.

## Changes
- Moved MTF/historical candle loading behind the live option-chain data-quality gate.
- If Kite/option-chain data is unsafe, the system now skips heavy MTF/chart/prediction/professional layers and returns immediate NO_TRADE.
- Added compact console cycle result output so large chart/decision payloads do not block the next scan.
- Added data-unsafe fast-fail logging path in AppOrchestrator to avoid chart-event Telegram alerts from stale/unsafe data.
- Added `data.skip_mtf_when_data_unsafe: true` config.

## Safety
- Unified Truth layer remains active.
- Data unsafe still blocks trading.
- Heavy analysis is skipped only when data is already non-tradable.
- Dashboard/log files still receive decision summary and data-truth status.
