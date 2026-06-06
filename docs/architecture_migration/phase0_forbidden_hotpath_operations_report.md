# Phase 0 Forbidden Hot-Path Operations Report

Generated: 2026-06-06T01:23:42

This report is static baseline evidence only. Hits are not automatically violations; Phase 1-9 must prove reachability and remove/block decision-adjacent forbidden paths.

## kite_quote

Pattern: `kite\.quote|\.quote\(`
Sample hit count: `4`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:203: quote = kite.quote([key]).get(key, {})`
- `optionedge_ai/data/live_snapshot_provider.py:349: future = executor.submit(kite.quote, symbols)`
- `optionedge_ai/data/live_snapshot_provider.py:375: result = kite.quote(symbols)`
- `optionedge_ai/data_truth/market_data_truth_engine.py:106: quotes = broker._kite.quote([s for s in symbols if s])`

## historical_data

Pattern: `historical_data|get_historical|historical\(`
Sample hit count: `21`
- `optionedge_ai/backtesting/datewise_replay_service.py:12: from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:26: source: str = "KITE_HISTORICAL_DATA"`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:45: Kite historical_data provides candle OHLC/volume and OI for derivative`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:47: by Kite historical_data; this class marks bid/ask as conservative estimates`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:134: warnings = contract_warnings + ["Historical bid/ask and Greeks are not provided by Kite historical_data; bid/ask are conservative spread estimates and Greeks are left blank."]`
- `optionedge_ai/backtesting/kite_historical_data_fetcher.py:219: candles = kite.historical_data(int(token), from_dt, to_dt, interval, continuous=False, oi=oi)`
- `optionedge_ai/backtesting/real_option_premium_replay_engine.py:10: from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher`
- `optionedge_ai/data/live_snapshot_provider.py:701: candles = kite.historical_data(int(token), from_dt, to_dt, interval, False, False)`
- `optionedge_ai/data/live_snapshot_provider.py:765: if not token or not hasattr(kite, "historical_data"):`
- `optionedge_ai/data/live_snapshot_provider.py:783: per_call_timeout = float(self.settings.get("performance.historical_data_timeout_seconds", 0.8 if market_fast else self.settings.get("broker.api_timeout_seconds", 2.0)) or 1.0)`
- `optionedge_ai/data/live_snapshot_provider.py:784: total_budget = float(self.settings.get("performance.historical_data_total_budget_seconds", 1.8 if market_fast else 5.0) or 2.0)`
- `optionedge_ai/data/live_snapshot_provider.py:785: cache_ttl = float(self.settings.get("performance.historical_data_cache_ttl_seconds", 75 if market_fast else 30) or 60)`
- `optionedge_ai/data/live_snapshot_provider.py:786: failure_cooldown = float(self.settings.get("performance.historical_data_failure_cooldown_seconds", 90 if market_fast else 20) or 60)`
- `optionedge_ai/data/live_snapshot_provider.py:871: future = executor.submit(kite.historical_data, int(token), from_dt, now, interval, False, False)`
- `optionedge_ai/intelligence/acceptance/zone_oi_flow_safety_contract_validator.py:32: "historical_fetch": ("historical_data(", "fetch_historical", "download_historical"),`
- `optionedge_ai/realtime_dashboard/data_service.py:16: from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher`
- `optionedge_ai/realtime_dashboard/data_service.py:877: historical_dir=str(self.dashboard_config.get("historical_data_dir", "data/historical")),`
- `optionedge_ai/realtime_dashboard/data_service.py:5585: expected = Path(str(self.dashboard_config.get("historical_data_dir", "data/historical"))) / f"{inst}_{d}_1m_kite.csv"`
- `optionedge_ai/realtime_dashboard/data_service.py:5586: legacy = Path(str(self.dashboard_config.get("historical_data_dir", "data/historical"))) / f"{inst}_{d}_1m.csv"`
- `optionedge_ai/realtime_dashboard/production_readiness.py:42: ("HISTORICAL_FETCH", r"KiteHistoricalDataFetcher\s*\(|fetch_historical|historical_data_fetch", "Historical data fetcher from dashboard audit scope."),`
- `optionedge_ai/unified_truth/unified_truth_audit.py:103: ("BROKER_QUOTE_FETCH", r"\.(quote|ltp|historical_data|positions|orders|trades)\s*\(", "HIGH", "Broker/Kite data fetch should publish normalized truth before being reused by multipl`

## live_snapshot_provider_get_snapshot

Pattern: `LiveSnapshotProvider|get_snapshot\(`
Sample hit count: `8`
- `optionedge_ai/data/live_snapshot_provider.py:103: class LiveSnapshotProvider:`
- `optionedge_ai/data/live_snapshot_provider.py:216: def get_snapshot(self, instrument: str, deadline_context: Any | None = None) -> LiveSnapshotBundle:`
- `optionedge_ai/orchestration/decision_pipeline.py:24: from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider`
- `optionedge_ai/orchestration/decision_pipeline.py:75: self.snapshot_provider = LiveSnapshotProvider(settings, broker)`
- `optionedge_ai/realtime_dashboard/data_service.py:152: # LiveSnapshotProvider. Source type is data provenance, not PAPER/LIVE mode.`
- `optionedge_ai/runtime/warm_state_preparation_worker.py:24: source: str = "LiveSnapshotProvider.get_snapshot"`
- `optionedge_ai/runtime/warm_state_preparation_worker.py:74: bundle = self.snapshot_provider.get_snapshot(symbol, deadline_context=deadline_context)`
- `optionedge_ai/runtime/warm_state_preparation_worker.py:88: source="LiveSnapshotProvider.get_snapshot",`

## dashboard_report_file_write

Pattern: `write_text|\.open\("[aw]|\.open\(\'|to_csv|Excel|CSV|render_svg|chart_snapshot`
Sample hit count: `80`
- `optionedge_ai/main.py:23: parser.add_argument('--refresh-instruments', action='store_true', help='Download/refresh Zerodha instrument master CSV using Kite credentials')`
- `optionedge_ai/main.py:30: parser.add_argument('--validation-dashboard', action='store_true', help='Generate Paper/Shadow validation dashboard from SQLite/CSV audit logs')`
- `optionedge_ai/main.py:45: parser.add_argument('--refresh-context', action='store_true', help='Force-refresh FII/DII, participant derivatives, global context and configured event context CSVs, then exit')`
- `optionedge_ai/main.py:56: out.write_text(report.to_markdown(), encoding='utf-8')`
- `optionedge_ai/main.py:78: "cache_path": settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),`
- `optionedge_ai/main.py:85: settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),`
- `optionedge_ai/main.py:100: "cache_path": settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),`
- `optionedge_ai/main.py:285: able to review logs, Trade Book, rejections, alerts, charts and DB/CSV data in`
- `optionedge_ai/main.py:347: chart = d.get('chart_snapshot') or {}`
- `optionedge_ai/ai_research/feature_store.py:3: import csv`
- `optionedge_ai/ai_research/feature_store.py:39: self.feature_file = self.base_path / "ai_feature_store.csv"`
- `optionedge_ai/ai_research/feature_store.py:111: with self.feature_file.open("a", newline="", encoding="utf-8") as f:`
- `optionedge_ai/ai_research/feature_store.py:112: writer = csv.DictWriter(f, fieldnames=list(row.keys()))`
- `optionedge_ai/ai_research/feature_store.py:118: with self.prediction_file.open("a", encoding="utf-8") as f:`
- `optionedge_ai/ai_research/feature_store.py:127: reader = csv.DictReader(f)`
- `optionedge_ai/alerts/alert_manager.py:36: log category, so CSV/DB audit remains available even if notification`
- `optionedge_ai/backtesting/backtest_report_generator.py:7: p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(report,indent=2,default=str),encoding='utf-8'); return str(p)`
- `optionedge_ai/backtesting/datewise_replay_service.py:3: import csv`
- `optionedge_ai/backtesting/datewise_replay_service.py:86: requires historical option candles/chain snapshots from Kite or imported CSV.`
- `optionedge_ai/backtesting/datewise_replay_service.py:104: rows, source = self._load_1m_csv(instrument, date)`
- `optionedge_ai/backtesting/datewise_replay_service.py:154: "primary_input": "selected symbol + selected date + matching 1m Kite candle CSV",`
- `optionedge_ai/backtesting/datewise_replay_service.py:155: "expected_file": f"data/historical/{instrument}_{date}_1m_kite.csv",`
- `optionedge_ai/backtesting/datewise_replay_service.py:183: def _load_1m_csv(self, instrument: str, date: str) -> Tuple[List[Dict[str, Any]], str]:`
- `optionedge_ai/backtesting/datewise_replay_service.py:184: """Load the selected-symbol/selected-date 1-minute Kite CSV input.`
- `optionedge_ai/backtesting/datewise_replay_service.py:187: Replay Pro: selected symbol + selected date + matching 1m Kite candle CSV.`
- `optionedge_ai/backtesting/datewise_replay_service.py:188: The explicit *_1m_kite.csv filename is preferred, while legacy names are`
- `optionedge_ai/backtesting/datewise_replay_service.py:193: self.historical_dir / f"{instrument}_{date}_1m_kite.csv",`
- `optionedge_ai/backtesting/datewise_replay_service.py:194: self.historical_dir / f"{instrument}_{date}_1m.csv",`
- `optionedge_ai/backtesting/datewise_replay_service.py:195: self.historical_dir / f"{instrument}_{date}.csv",`
- `optionedge_ai/backtesting/datewise_replay_service.py:196: self.historical_dir / f"{instrument}_1m_kite.csv",`

## generic_no_trade_masking

Pattern: `generic NO_TRADE|NO_TRADE|SCAN_TIMEOUT`
Sample hit count: `80`
- `optionedge_ai/alerts/alert_manager.py:23: trade_id: str = "NO_TRADE"`
- `optionedge_ai/alerts/alert_manager.py:51: trade_id: str = "NO_TRADE",`
- `optionedge_ai/alerts/alert_manager.py:63: trade_id=trade_id or "NO_TRADE",`
- `optionedge_ai/backtesting/datewise_replay_service.py:114: option_replay = self.option_replay.replay_trades(instrument=instrument, date=date, planned_trades=trades) if trades else {"status":"NO_TRADES","trades":[],"summary":{}}`
- `optionedge_ai/backtesting/datewise_replay_service.py:500: 'final_result': 'TRADE_TAKEN' if trades else decision_verdict.get('final_verdict', 'NO_TRADE'),`
- `optionedge_ai/backtesting/datewise_replay_service.py:664: rows.append({"time": first_reject.get("time", ""), "trade_id": "NO_TRADE", "stage": "NO_ENTRY", "strategy": first_reject.get("active_strategy", ""), "action": "NO_SIMULATED_TRADE",`
- `optionedge_ai/backtesting/datewise_replay_service.py:676: {"gate": "Entry/Exit lifecycle", "status": "PASS" if trades else "NO_TRADE", "meaning": "Whether replay generated an entry and exit", "detail": f"{len(trades)} simulated trade(s)"}`
- `optionedge_ai/backtesting/datewise_replay_service.py:677: {"gate": "Final verdict", "status": "TRADE" if trades else "WAIT_OR_NO_TRADE", "meaning": "Date-level outcome", "detail": "Trade simulated" if trades else "No full entry lifecycle `
- `optionedge_ai/backtesting/datewise_replay_service.py:689: verdict = "NO_TRADE"`
- `optionedge_ai/backtesting/datewise_replay_service.py:719: {"metric": "Final verdict", "value": "TRADE" if summary.get("trades_taken") else "NO_TRADE_OR_WAIT", "meaning": "Selected date replay outcome"},`
- `optionedge_ai/backtesting/loss_reason_attribution_engine.py:60: if str(context.get("late_entry_status") or trade.get("late_entry_status") or "").upper() in {"LATE_CHASE", "NO_TRADE_LATE_ENTRY"}:`
- `optionedge_ai/broker/live_reconciliation_manager.py:14: trade_id: str = "NO_TRADE"`
- `optionedge_ai/broker/zerodha_kite_client.py:76: return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", **resolution}`
- `optionedge_ai/broker/zerodha_kite_client.py:80: return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", "status": "BLOCKED", "reason": str(exc), "resolved": resol`
- `optionedge_ai/broker/zerodha_kite_client.py:82: return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", "status": "FAILED", "reason": repr(exc), "resolved": resol`
- `optionedge_ai/broker/zerodha_kite_client.py:86: return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": getattr(result, "trade_id", "NO_TRADE"), "snapshot_id": getattr(result, "snapshot_id", "NO_SNAPSHOT"`
- `optionedge_ai/chart_intelligence/chart_event_monitor.py:219: trade_id="NO_TRADE",`
- `optionedge_ai/contracts/enums.py:48: NO_TRADE = "NO_TRADE"`
- `optionedge_ai/contracts/enums.py:53: NO_TRADE = "NO_TRADE"`
- `optionedge_ai/core/decision_envelope.py:72: "SCAN_TIMEOUT",`
- `optionedge_ai/core/decision_envelope.py:268: if not (marker == "SCAN_TIMEOUT" and non_core_timeout_after_decision)`
- `optionedge_ai/core/decision_envelope.py:274: normal_no_trade = status_text == "NO_TRADE" and not (system_failure or data_failure or safety_failure or effective_watchdog_for_core)`
- `optionedge_ai/core/decision_envelope.py:293: elif approved or normal_no_trade or trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value:`
- `optionedge_ai/data/live_snapshot_provider.py:117: a rejected NO_DATA snapshot so the decision pipeline produces NO_TRADE.`
- `optionedge_ai/data/live_snapshot_provider.py:545: # DATA_UNSAFE NO_TRADE and move to the next symbol.`
- `optionedge_ai/data_truth/market_data_truth_engine.py:191: action="ALLOW" if approved else "NO_TRADE",`
- `optionedge_ai/data_truth/models.py:106: action="NO_TRADE",`
- `optionedge_ai/decisioning/decision_truth_guard.py:55: premium-decay/protection ambiguity into explicit NO_TRADE/REJECT reasons so`
- `optionedge_ai/decisioning/decision_truth_guard.py:354: enforce_budget = bool(self._get("small_capital_growth_mode.no_trade_if_one_loss_can_damage_capital", True)) or small_mode`
- `optionedge_ai/decisioning/decision_truth_guard.py:493: if playbook in {"NO_TRADE", "GAP_FADE_UNCONFIRMED", "TRAP_RISK"}:`

## deadline_downstream_risk

Pattern: `deadline|ScanDeadline|deadline_exhausted`
Sample hit count: `80`
- `optionedge_ai/data/live_snapshot_provider.py:216: def get_snapshot(self, instrument: str, deadline_context: Any | None = None) -> LiveSnapshotBundle:`
- `optionedge_ai/data/live_snapshot_provider.py:217: if deadline_context is not None:`
- `optionedge_ai/data/live_snapshot_provider.py:218: deadline_context.check("live_snapshot_provider.get_snapshot")`
- `optionedge_ai/data/live_snapshot_provider.py:239: if deadline_context is not None:`
- `optionedge_ai/data/live_snapshot_provider.py:240: deadline_context.check("live_snapshot_provider._from_kite")`
- `optionedge_ai/data/live_snapshot_provider.py:241: bundle = self._from_kite(instrument, deadline_context=deadline_context)`
- `optionedge_ai/data/live_snapshot_provider.py:438: def _from_kite(self, instrument: str, deadline_context: Any | None = None) -> LiveSnapshotBundle:`
- `optionedge_ai/data/live_snapshot_provider.py:554: mtf = self._build_mtf_from_kite(kite, q, instrument, deadline_context=deadline_context)`
- `optionedge_ai/data/live_snapshot_provider.py:755: def _build_mtf_from_kite(self, kite: Any, index_quote: Dict[str, Any], instrument: str, deadline_context: Any | None = None) -> Dict[str, List[Dict[str, Any]]]:`
- `optionedge_ai/data/live_snapshot_provider.py:848: remaining_ms = self._deadline_remaining_ms(deadline_context)`
- `optionedge_ai/data/live_snapshot_provider.py:905: def _deadline_remaining_ms(deadline_context: Any | None) -> float | None:`
- `optionedge_ai/data/live_snapshot_provider.py:906: if deadline_context is None or not hasattr(deadline_context, "remaining_ms"):`
- `optionedge_ai/data/live_snapshot_provider.py:909: return float(deadline_context.remaining_ms())`
- `optionedge_ai/decision_truth/latency_profiler.py:320: if "ScanDeadlineExceeded" in text or "SCAN_DEADLINE_EXCEEDED" in text:`
- `optionedge_ai/decision_truth/latency_profiler.py:321: exception_class = "ScanDeadlineExceeded"`
- `optionedge_ai/decision_truth/latency_profiler.py:332: if exception_class == "ScanDeadlineExceeded":`
- `optionedge_ai/decision_truth/latency_profiler.py:333: exception_code = "SCAN_DEADLINE_EXCEEDED"`
- `optionedge_ai/execution/live_executor.py:162: deadline = time.time() + self.fill_timeout`
- `optionedge_ai/execution/live_executor.py:166: while time.time() <= deadline:`
- `optionedge_ai/external_context/auto_context_updater.py:138: self._deadline: float = 0.0`
- `optionedge_ai/external_context/auto_context_updater.py:164: self._deadline = started + max(3.0, self.max_total_seconds)`
- `optionedge_ai/external_context/auto_context_updater.py:273: if self._deadline and time.time() >= self._deadline:`
- `optionedge_ai/external_context/auto_context_updater.py:384: if self._deadline and time.time() >= self._deadline:`
- `optionedge_ai/logging_store/log_router.py:331: deadline = time.time() + max(0.0, timeout)`
- `optionedge_ai/logging_store/log_router.py:333: while self._hot_path_queue.unfinished_tasks and time.time() < deadline:`
- `optionedge_ai/logging_store/log_router.py:337: while self._mirror_queue.unfinished_tasks and time.time() < deadline:`
- `optionedge_ai/notifications/telegram_trade_confirmation.py:262: deadline = time.monotonic() + max(1.0, timeout_seconds)`
- `optionedge_ai/notifications/telegram_trade_confirmation.py:267: while time.monotonic() < deadline:`
- `optionedge_ai/notifications/telegram_trade_confirmation.py:268: remaining = max(1, min(int(poll), int(deadline - time.monotonic())))`
- `optionedge_ai/orchestration/app_orchestrator.py:41: from optionedge_ai.orchestration.scan_deadline_context import ScanDeadlineContext, ScanDeadlineExceeded`
