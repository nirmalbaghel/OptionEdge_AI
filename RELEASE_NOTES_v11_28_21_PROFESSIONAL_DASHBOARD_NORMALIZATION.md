# OptionEdge_AI v11.28.21 - Professional Dashboard Normalization

This patch is built on top of v11.28.20 and focuses on dashboard-wide readability, symbol-scoped presentation, and removing raw internal-looking data from normal user-facing pages.

## Highlights

- Converted diagnostic/config-like tables into professional cards, checklists, and operational records.
- Added expandable **Advanced Debug View** for raw details, so technical data is still available without cluttering the primary dashboard.
- Improved empty-state presentation across symbol-scoped dashboard pages.
- Replaced raw-looking labels such as raw scanner diagnostics with professional dashboard terminology.
- Preserved selected-symbol scope banners and runtime historical data fetch behavior from previous patches.
- Preserved Telegram SSL/certifi support and confirmation gate behavior.

## User-facing rule

Normal dashboard pages should explain what the user needs to understand first. Internal fields and raw diagnostic data should stay inside expandable advanced details.

## Validation

- Python compile passed.
- Dashboard JavaScript syntax check passed.
- Targeted tests passed.
