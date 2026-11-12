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
    calls=record.get('speech',{}).get('weighing_calls',[])
    for row in record.get('readings',[]):
        nearby=[(index,call) for index,call in enumerate(calls) if -1<=row['timestamp']-call['timestamp']<=60]
        if not nearby:continue
        index,call=nearby[-1]
        # Another explicit call starts a new weighing; do not reuse the older call.
        next_time=calls[index+1]['timestamp'] if index+1<len(calls) else float('inf')
        if row['timestamp']>=next_time:continue
        expected=record['balance']['rules'][row['rule_index']]['nominal']
        conflict=call['repeat']!=row['repeat'] or (call['mass_g'] is not None and grams(call['mass_g'],'g')!=grams(expected,'g'))
        row['speech_evidence']=dict(call,status='conflict' if conflict else 'matched')
        if conflict and not row.get('speech_reviewed'):row['confirmed']=False
