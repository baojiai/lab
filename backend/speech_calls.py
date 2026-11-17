"""Use spoken weighing calls as corroboration, never as a substitute for video."""
import re
from backend.domain import grams

def extract_calls(segments):
    from backend.speech import normalize
    calls=[];mass=None;mass_at=-1000
    for segment in segments:
        text=normalize(segment['text'])
        found=re.search(r'(?<!\d)(\d+(?:\.\d+)?)\s*(毫克|克|mg|g)',text,re.I)
        if found:
            mass=str(grams(found[1],'mg' if found[2].lower() in ('毫克','mg') else 'g'))
            mass_at=segment['start']
        repeat=re.search(r'第\s*(\d+)\s*次',text)
        if repeat:
            calls.append({'timestamp':segment['start'],'end':segment['end'],'repeat':int(repeat[1]),'mass_g':mass if segment['start']-mass_at<=180 else None,'text':segment['text']})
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
