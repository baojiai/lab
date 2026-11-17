"""Derive video calibration time for presentation without rewriting evidence."""
import json


def calibration_time(captured, candidates=None, evidence=None):
    candidates=candidates or [];evidence=evidence or {}
    if captured and evidence.get('source') in ('manual','speech'):
        return captured[:16]
    values={str(c.get('datetime') or c.get('date') or '')[:16] for c in candidates}
    values.discard('')
    if values:
        best=max(values,key=len)
        if any(not best.startswith(value) for value in values):return None
        if len(best)==10 and captured and captured.startswith(best) and len(captured)>10:
            return captured[:16]
        return best
    return captured[:16] if captured else None


def sqlite_calibration_time(captured, candidates, evidence):
    return calibration_time(captured,json.loads(candidates or '[]'),json.loads(evidence or '{}'))


def time_fields(record):
    from backend.speech import match_spoken_date
    candidates=record.get('speech',{}).get('candidates',[])
    value=calibration_time(record.get('captured_at'),candidates,record.get('date_evidence'))
    match=match_spoken_date(value,candidates)
    if not value and candidates:
        match={'status':'ambiguous','message':'视频中存在不同的校验时间，请回听核对'}
    return {'calibration_time':value,'calibration_date_match':match}
