# OptionEdge_AI v11.28.19 - Final Dashboard Symbol Scope + Telegram Config Visibility Fix

This patch is built on top of v11.28.18.

## Fixes

- Added Telegram SSL certificate settings to the top-level `telegram:` block as well as the existing `notifications.telegram:` block:
  - `ssl_verify: true`
  - `use_certifi: true`
  - `ca_bundle_path: ""`
- Kept SSL verification enabled. The system uses certifi by default instead of disabling verification.
- Improved dashboard empty states across all professional pages so missing data no longer appears as broken table rows.
- Strengthened selected-symbol detection in dashboard JavaScript, including metadata JSON and Telegram preview text.
- Improved selected-symbol scope banner clarity.
- Improved approval queue card/grid presentation for multiple pending Telegram approvals.
- Added responsive compact UI rules for approval cards, readiness cards and selected-symbol panels.

## Safety

This patch does not loosen risk gates, Telegram confirmation, PAPER/LIVE separation, broker safety, or execution policy.
