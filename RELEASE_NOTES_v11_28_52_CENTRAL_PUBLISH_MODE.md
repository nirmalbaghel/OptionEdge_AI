# OptionEdge_AI v11.28.52 — Unified Truth Central Publish Mode

## Purpose
This patch implements the second step after read-only private-data audit: **central publish mode**.

Specialist modules can still calculate their own domain outputs, but any shared record written through the standard `LogRouter` is now stamped with a unified truth contract and mirrored into central publish categories before dashboard, Excel/report, alert, or audit reuse.

## Key changes
- Added `optionedge_ai/unified_truth/unified_truth_publish.py`.
- `LogRouter` now centrally stamps rows with:
  - `truth_id`
  - `truth_layer`
  - `truth_source_category`
  - `truth_publish_mode=CENTRAL_PUBLISH_MODE`
  - `truth_publish_status=CENTRAL_PUBLISHED`
  - no-private-data consumer contract
- Added central mirror categories:
  - `unified_central_publish_records`
  - `unified_central_publish_status`
  - `unified_published_*_truth` layer categories
- Dashboard Unified Truth Hub now includes Central Publish Mode tables.
- Excel export includes Central Publish and Publish Status sheets.

## Safety behavior
- Does not change broker calls.
- Does not place orders.
- Does not bypass risk, execution, data-truth, broker-truth, kill-switch, or human override gates.
- Does not create fake/dummy market data.
- Central publish mirror failures are non-blocking, but original logs still write normally.

## Architecture intent
This patch moves the system from "audit-only identification" to "centralized publish contract". The next hardening step can classify old paths and enforce central read mode, but this patch keeps current PAPER/LIVE flow intact.
