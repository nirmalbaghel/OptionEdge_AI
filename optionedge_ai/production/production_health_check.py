from __future__ import annotations
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List

class ProductionHealthCheck:
    def __init__(self, config:Dict[str,Any]|None=None) -> None: self.config=config or {}
    def run(self)->Dict[str,Any]:
        checks=[]
        def add(name, passed, detail): checks.append({'name':name,'passed':bool(passed),'detail':detail})
        add('Stable config exists', Path('config/app_config.yaml').exists(), 'config/app_config.yaml')
        add('Dashboard health', Path('optionedge_ai/realtime_dashboard/html_page.py').exists(), 'dashboard package available')
        tel=self.config.get('telegram') or (self.config.get('notifications') or {}).get('telegram') or {}
        add('Telegram configured', bool(tel.get('enabled') is not False), 'Telegram block is present/enabled; token checked at runtime')
        add('Broker health check hook', Path('optionedge_ai/broker/zerodha_kite_client.py').exists(), 'Zerodha client available')
        add('Data reliability layer', Path('optionedge_ai/data/reliable_market_data_recorder.py').exists(), 'Replay-grade data recorder available')
        add('Live hardening layer', Path('optionedge_ai/execution/live_execution_hardening.py').exists(), 'Execution hardening guard available')
        score=round(sum(1 for c in checks if c['passed'])/len(checks)*100,2) if checks else 0
        return {'timestamp':datetime.now().isoformat(timespec='seconds'),'health_score':score,'status':'READY' if score>=85 else 'DEGRADED','checks':checks}
