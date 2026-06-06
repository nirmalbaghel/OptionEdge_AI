from __future__ import annotations

import json
import math
import tempfile
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .telegram_ssl import build_telegram_ssl_context


def _v(x: Any) -> str:
    return str(getattr(x, 'value', x) or '')

class TelegramTradePreviewEngine:
    """Builds a richer manual-approval preview for Telegram.

    It sends a compact setup summary and, when matplotlib is available and the
    config enables it, a PNG preview containing entry, stop, target, VWAP/support
    notes. If image generation or sending fails, approval still receives the text
    message; the failure is returned as diagnostics instead of blocking the tool.
    """
    def __init__(self, settings: Any=None) -> None:
        self.settings=settings
    def _get(self,key:str,default:Any=None)->Any:
        getter=getattr(self.settings,'get',None); return getter(key,default) if callable(getter) else default
    def build_text(self, decision: Any, plan: Any, capital_decision: Any=None) -> str:
        di=getattr(decision,'decision_intelligence',{}) or {}
        summary=di.get('dashboard_summary',{}) if isinstance(di,dict) else {}
        why=(summary.get('why_trade_why_no_trade') or {}) if isinstance(summary,dict) else {}
        legs=self._format_legs(getattr(plan,'legs',[]) or [])
        cap_req=getattr(capital_decision,'required_capital','') if capital_decision is not None else ''
        cap_allowed=getattr(capital_decision,'allowed_capital_per_trade','') if capital_decision is not None else ''
        rr=getattr(getattr(plan,'risk_reward',None),'rr_ratio','')
        entry=getattr(plan,'entry',None); entry_price=getattr(entry,'price','') if entry is not None else ''
        sl=getattr(getattr(plan,'exit_plan',None),'stop_loss',''); tgt=getattr(getattr(plan,'exit_plan',None),'target','')
        return (
            'OptionEdge_AI Trade Preview\n'
            f"Mode: {_v(getattr(plan,'mode',''))}\nInstrument: {getattr(plan,'instrument','UNKNOWN')}\nStrategy: {getattr(plan,'strategy_name','UNKNOWN')}\n"
            f"Why system wants it: {why.get('primary_message') or getattr(decision,'human_explanation','Approved setup')}\n"
            f"Quality / Action: {di.get('trade_quality_score') if isinstance(di,dict) else ''} / {di.get('action') if isinstance(di,dict) else ''}\n"
            f"RR: {rr} | Entry ref: {entry_price} | SL: {sl} | Target: {tgt}\n"
            f"Capital required/allowed: {cap_req} / {cap_allowed}\n"
            f"Risk: defined-risk confirmation, no averaging, no revenge entry, broker status required in LIVE.\n"
            f"Legs:\n{legs}"
        )
    def maybe_send_preview_image(self, token: str, chat_id: str, decision: Any, plan: Any) -> Tuple[bool,str]:
        if not bool(self._get('trade_confirmation.send_preview_image', self._get('notifications.telegram.send_trade_preview_image', False))):
            return False, 'preview_image_disabled'
        try:
            path=self._render_preview_png(decision,plan)
            ok,body=self._send_photo(token,chat_id,path)
            try: path.unlink(missing_ok=True)
            except Exception: pass
            return ok, body[:300]
        except Exception as exc:
            return False, f'preview_image_error:{exc!r}'
    def _render_preview_png(self, decision:Any, plan:Any)->Path:
        import matplotlib.pyplot as plt  # optional dependency in dev/runtime
        title=f"{getattr(plan,'instrument','')} {getattr(plan,'strategy_name','')}"
        entry=getattr(plan,'entry',None); ep=float(getattr(entry,'price',0) or 0)
        sl=float(getattr(getattr(plan,'exit_plan',None),'stop_loss',0) or 0); tgt=float(getattr(getattr(plan,'exit_plan',None),'target',0) or 0)
        xs=list(range(20)); base=ep or 100.0
        ys=[base + math.sin(i/3)*base*0.002 + i*base*0.0007 for i in xs]
        fig,ax=plt.subplots(figsize=(7.2,4.0), dpi=120)
        ax.plot(xs,ys,label='price path preview')
        if ep: ax.axhline(ep, linestyle='--', label='entry')
        if sl: ax.axhline(sl, linestyle=':', label='SL')
        if tgt: ax.axhline(tgt, linestyle='-.', label='target')
        ax.set_title(title); ax.legend(loc='best'); ax.grid(True, alpha=.25)
        p=Path(tempfile.gettempdir())/f'optionedge_trade_preview_{uuid.uuid4().hex}.png'
        fig.tight_layout(); fig.savefig(p); plt.close(fig); return p
    def _send_photo(self,token:str,chat_id:str,path:Path)->Tuple[bool,str]:
        boundary='----OptionEdgeBoundary'+uuid.uuid4().hex
        data=[]
        def field(name,value):
            data.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        field('chat_id',chat_id); field('caption','OptionEdge_AI trade preview chart')
        data.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="{path.name}"\r\nContent-Type: image/png\r\n\r\n'.encode())
        data.append(path.read_bytes()); data.append(f'\r\n--{boundary}--\r\n'.encode())
        req=urllib.request.Request(f'https://api.telegram.org/bot{token}/sendPhoto', data=b''.join(data), method='POST', headers={'Content-Type':f'multipart/form-data; boundary={boundary}'})
        ssl_context=build_telegram_ssl_context({'ssl_verify': self._get('notifications.telegram.ssl_verify', True), 'use_certifi': self._get('notifications.telegram.use_certifi', True), 'ca_bundle_path': self._get('notifications.telegram.ca_bundle_path', '')})
        with urllib.request.urlopen(req, timeout=10, context=ssl_context) as resp:
            body=resp.read().decode('utf-8','replace')
            try: ok=bool(json.loads(body).get('ok'))
            except Exception: ok=200<=resp.status<300
            return ok, body
    def _format_legs(self,legs:Iterable[Any])->str:
        out=[]
        for l in legs:
            out.append(f"- {_v(getattr(l,'transaction',''))} {getattr(l,'qty',getattr(l,'quantity',''))} {getattr(l,'tradingsymbol',getattr(l,'symbol_hint',''))} {getattr(l,'strike','')} {getattr(l,'option_type','')}")
        return '\n'.join(out) if out else '- No leg details available'
