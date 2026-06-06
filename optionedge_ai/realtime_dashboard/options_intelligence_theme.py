from __future__ import annotations

# Compatibility shim: html_page.py imports this name while the real scoped CSS
# lives inside realtime_dashboard/options_intelligence/.
from optionedge_ai.realtime_dashboard.options_intelligence.option_chain_styles import OPTIONS_INTELLIGENCE_CSS

__all__ = ["OPTIONS_INTELLIGENCE_CSS"]
