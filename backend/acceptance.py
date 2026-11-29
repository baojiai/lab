"""自动采纳有完整稳定证据的示值，保留人工修正及来源，不冒充人工确认。"""
from collections import Counter
from math import isfinite
from backend.domain import grams, stability_mode, stable_indicator_status, expected_slots, range_operation_confirmed

POLICY='stable_ocr_v2'

def auto_accept_readings(record):
    from backend.speech_calls import associate_calls,align_partial_repeats
    associate_calls(record)
    align_partial_repeats(record)
    rows=record.get('readings',[])
    candidates=record.get('candidates',[])
    counts=Counter(x['rule_index'] for x in rows)
    slots=Counter((x['rule_index'],x['repeat']) for x in rows)
    ids=Counter(x.get('candidate_id') for x in rows)
    by_id={x['id']:x for x in candidates}
    mode=stability_mode(record['balance'])
    # 多余候选可能意味着误分组或重复称量，不静默丢弃后自动确认。
    expected=expected_slots(record['balance'])
    unambiguous=len(candidates)==len(expected) and len(rows)==len(expected) and all(counts[i]==rule.get('repeats',3) for i,rule in enumerate(record['balance']['rules']))
    all_candidates_assigned = len(candidates) == len(rows) and len(by_id) == len(candidates) and set(ids) == set(by_id)
    complete_groups = {
        index for index, rule in enumerate(record['balance']['rules'])
        if counts[index] == rule.get('repeats', 3)
        and all(slots[(index, repeat)] == 1 for repeat in range(1, rule.get('repeats', 3) + 1))
    }
    accepted=0
    for row in rows:
        if row.get('confirmed') and row.get('confirmation_source')!='automatic':continue
        c=by_id.get(row.get('candidate_id'))
        proof=c.get('stability_evidence',{}) if c else {}
        valid=False
        try:
            start,end=float(proof['window_start']),float(proof['window_end'])
            timestamp=float(c['timestamp']);confidence=float(c['confidence'])
            guided = proof.get('method')=='guided_frame'
            if guided:
                from backend.guided_weighing import MIN_CONFIDENCE
                valid_window = (0<=start==end==timestamp<=record['duration'] and confidence>=MIN_CONFIDENCE
                                and c.get('guided_slot')==[row['rule_index'],row['repeat']])
            else:
                valid_window = 0<=start<end<=record['duration'] and end-start>=2-1e-6
            speech = row.get('speech_evidence', {})
            partial_match = False
            if all_candidates_assigned and len(rows) < len(expected) and speech.get('status') == 'matched' and speech.get('mass_g') is not None:
                close_call = -5 <= timestamp - speech['timestamp'] <= 12
                partial_match = row['rule_index'] in complete_groups or close_call
            valid=((unambiguous or partial_match) and (speech.get('status')!='conflict' or row.get('speech_reviewed')) and slots[(row['rule_index'],row['repeat'])]==1 and ids[row['candidate_id']]==1
                   and record.get('stability_policy')==mode+'_v1'
                   and proof.get('mode')==mode and proof.get('status')=='verified'
                   and proof.get('indicator')==stable_indicator_status(mode) and valid_window
                   and all(isfinite(x) for x in (start,end,timestamp,confidence))
                   and abs(end-timestamp)<1e-6
                   and confidence>=.8 and grams(c['value'],c['unit'])!=0
                   and grams(row['value'],row['unit'])==grams(c['value'],c['unit'])
                   and row['unit']==c['unit'] and abs(row['timestamp']-timestamp)<1e-6
                   and all(other is row or abs(other['timestamp']-timestamp)>=2 for other in rows))
        except (KeyError,TypeError,ValueError):pass
        row['confirmed']=row['evidence_confirmed']=bool(valid)
        if valid:
            row['stability_evidence']=proof.copy()
            row['confirmation_source']='automatic'
            row['confirmation_policy']=POLICY
            # 数字OCR不能推断双量程切换动作。
            row['range_confirmed']=bool(row.get('range_confirmed')) if record['balance']['dual'] else True
            accepted+=1
        elif row.get('confirmation_source')=='automatic':
            row.pop('confirmation_source',None);row.pop('confirmation_policy',None)
    record['automatic_verification']={'policy':POLICY,'accepted':accepted,'total':len(rows),'ambiguous_candidates':not unambiguous,'range_review_required':not range_operation_confirmed(record)}
    return record['automatic_verification']
