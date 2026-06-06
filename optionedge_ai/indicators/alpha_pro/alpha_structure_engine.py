from __future__ import annotations
class AlphaStructureEngine:
    def score(self, chart_context):
        direction=getattr(chart_context,'final_direction', None) or (chart_context or {}).get('final_direction','NEUTRAL')
        score=float(getattr(chart_context,'chart_score', 0) or (chart_context or {}).get('chart_score',0))
        return {'structure_direction':direction,'structure_score':score}
