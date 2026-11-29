"""Use spoken weighing calls as corroboration, never as a substitute for video."""
import re
from backend.domain import grams

MASS = r'(\d+(?:\.\d+)?)\s*(毫克|克|mg|g)'

def extract_calls(segments):
    from backend.speech import normalize
    calls=[];mass=None;mass_at=-1000
    mass_used = False
    previous_number = None
    previous_end = None
    for segment in segments:
        text=normalize(segment['text']).strip()
        # ASR sometimes transcribes 克 as 课 immediately before an explicit repeat.
        text = re.sub(r'(?<=\d)\s*课(?=[，,、。\s]*第\s*\d+\s*次)', '克', text)
        repeat=re.search(r'第\s*(\d+)\s*次',text)
        found=re.search(r'(?<!\d)'+MASS,text,re.I)
        unit_without_number = re.match(r'^(?:毫克|克|mg|g)(?=\s|[,，。]|第|$)', text, re.I)
        if not found and unit_without_number and previous_number and 0 <= segment['start']-previous_end <= 2:
            found = re.match(MASS, previous_number + text, re.I)
        if found:
            mass=str(grams(found[1],'mg' if found[2].lower() in ('毫克','mg') else 'g'))
            mass_at=segment['start']
            mass_used = False
        elif unit_without_number or (repeat and repeat[1] == '1' and mass_used):
            # A new group or an incomplete explicit mass must not inherit the previous group's mass.
            mass = None
        if repeat:
            calls.append({'timestamp':segment['start'],'end':segment['end'],'repeat':int(repeat[1]),'mass_g':mass if segment['start']-mass_at<=180 else None,'text':segment['text']})
            mass_used = True
        number = re.fullmatch(r'(\d+(?:\.\d+)?)[,，。]?', text)
        previous_number = number[1] if number else None
        previous_end = segment['end']
    return calls

def associate_calls(record):
    if record.get('status')=='reviewed':return
    calls=record.get('speech',{}).get('weighing_calls',[])
    rows=record.get('readings',[])
    def distance(row,call):
        delta=row['timestamp']-call['timestamp']
        # A spoken call can finish shortly after the stable OCR frame.
        return abs(delta) if -5<=delta<=60 else float('inf')
    for row in rows:
        if row.get('speech_reviewed'):continue
        row.pop('speech_evidence',None)
        nearby=sorted(((distance(row,call),index,call) for index,call in enumerate(calls) if distance(row,call)!=float('inf')),key=lambda x:x[0])
        if not nearby:continue
        gap,index,call=nearby[0]
        if len(nearby)>1 and abs(nearby[1][0]-gap)<.25:continue
        # Missing speech for a later weighing must not reuse an earlier call.
        owners=[other for other in rows if distance(other,call)<=gap+.25]
        if len(owners)!=1 or owners[0] is not row:continue
        expected=record['balance']['rules'][row['rule_index']]['nominal']
        conflict=call['repeat']!=row['repeat'] or (call['mass_g'] is not None and grams(call['mass_g'],'g')!=grams(expected,'g'))
        row['speech_evidence']=dict(call,status='conflict' if conflict else 'matched')
        if conflict and not row.get('speech_reviewed'):row['confirmed']=False


def align_partial_repeats(record):
    """Place incomplete automatic groups only when video and spoken calls align."""
    if record.get('status')=='reviewed':
        return
    if record.get('speech',{}).get('status')!='completed':
        return
    changed=False
    for index,rule in enumerate(record['balance']['rules']):
        rows=sorted((row for row in record['readings'] if row['rule_index']==index),
                    key=lambda row:row['timestamp'])
        total=rule.get('repeats',3)
        if not 0<len(rows)<total:
            continue
        if any(row.get('confirmed') or row.get('speech_reviewed')
               or row.get('stability_evidence',{}).get('method')=='guided_frame'
               or not row.get('candidate_id','').startswith('auto-') for row in rows):
            continue
        spoken=[row.get('speech_evidence',{}) for row in rows]
        if any(call.get('mass_g') is None or grams(call['mass_g'],'g')!=grams(rule['nominal'],'g')
               or not -5<=row['timestamp']-call['timestamp']<=12 for row,call in zip(rows,spoken)):
            continue
        repeats=[call['repeat'] for call in spoken]
        if repeats!=sorted(set(repeats)) or not 1<=repeats[0]<=repeats[-1]<=total:
            continue
        for row,repeat in zip(rows,repeats):
            changed |= row['repeat']!=repeat
            row['repeat']=repeat
    if changed:
        associate_calls(record)
