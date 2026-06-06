from __future__ import annotations

from .option_chain_styles import OPTIONS_INTELLIGENCE_CSS


def render_options_intelligence_assets() -> str:
    """Return fully scoped Options Intelligence CSS.

    The caller injects this inside the dashboard <style> tag. Selectors are
    scoped to Option Chain Pro pages and .oe-chain-* aliases only.
    """
    return OPTIONS_INTELLIGENCE_CSS
