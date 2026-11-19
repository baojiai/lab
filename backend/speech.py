"""语音转写，保留口述日期的实际精度与原文证据。"""
from datetime import datetime
import hashlib
import os
os.environ.setdefault('HF_HUB_OFFLINE','1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY','1')
from pathlib import Path
import re
import threading
import unicodedata
from backend.store import ROOT, DATA, connect, get_record, save, audit, now

_lock=threading.Lock()
_model=None
MODEL_PATH=Path(os.getenv('ASR_MODEL_PATH',str(ROOT/'models'/'faster-whisper-small')))

def available():
    import importlib.util
    return bool(importlib.util.find_spec('faster_whisper')) and all((MODEL_PATH/f).is_file() for f in ('model.bin','config.json','tokenizer.json'))

def cn_number(s):
    digits={'零':0,'〇':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    if not any(x in s for x in '十百千'):
        return ''.join(str(digits[c]) for c in s)
    total=0;n=0
    for c in s:
        if c in digits:n=digits[c]
        else:total+=(n or 1)*{'十':10,'百':100,'千':1000}[c];n=0
    return str(total+n)

def normalize(text):
    text=unicodedata.normalize('NFKC',text)
    return re.sub('[零〇一二两三四五六七八九十百千]+',lambda m:cn_number(m[0]),text)

def extract_dates(segments):
    result=[];seen=set()
    for i,seg in enumerate(segments):
        # 日期和时间可能被语音引擎切成相邻两句话。
        group=[seg]
        for next_seg in segments[i+1:i+3]:
            if next_seg['end']-seg['start']<=30:group.append(next_seg)
            else:break
        original=' '.join(x['text'] for x in group)
        text=normalize(original)
        pattern=r'(?<!\d)((?:19|20)\d{2})\s*(?:年|[-/.])\s*(\d{1,2})\s*(?:月|[-/.])\s*(\d{1,2})(?:日|号)?(?!\d)'
        for match in re.finditer(pattern,text):
            if match.start()>=len(normalize(seg['text'])):continue
            try: day=datetime(*map(int,match.group(1,2,3)))
            except ValueError: continue
            tail=text[match.end():match.end()+50]
            clock=re.match(r'[\s，,。]*(凌晨|早上|上午|中午|下午|晚上|晚间)?\s*(\d{1,2})\s*(点|时|:)\s*(?:(\d{1,2})(?!\d)\s*分?|([半整]))?',tail)
            value=None;precision='date'
            if clock:
                h=int(clock[2]);m=int(clock[4]) if clock[4] else (30 if clock[5]=='半' else 0)
                period=clock[1]
                valid_period=not period or 0<=h<=12
                if period in ('中午','下午','晚上','晚间') and h<12:h+=12
                if period in ('凌晨','早上','上午') and h==12:h=0
                if valid_period and h<24 and m<60 and (clock[3]!=':' or clock[4]):
                    precision='minute' if clock[4] or clock[5]=='半' else 'hour'
                    value=day.replace(hour=h,minute=m).isoformat(timespec='minutes' if precision=='minute' else 'hours')
            key=(day.date().isoformat(),value)
            if key in seen:continue
            seen.add(key)
            item={'id':hashlib.sha256(f'{i}:{key}'.encode()).hexdigest()[:12],'date':day.date().isoformat(),'datetime':value,'precision':precision,'timestamp':seg['start'],'end':group[-1]['end'],'text':original}
            result.append(item)
    # 同一证据已有完整时分时，去掉重复的仅日期候选。
    return [x for x in result if x['datetime'] or not any(y['datetime'] and y['date']==x['date'] and abs(y['timestamp']-x['timestamp'])<=30 for y in result)]

def stamp(t,sep=','):
    ms=max(0,round(float(t)*1000));h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02}{sep}{ms:03}'

def subtitles(segments,kind='vtt'):
    lines=['WEBVTT',''] if kind=='vtt' else []
    for i,s in enumerate(segments,1):
        if kind=='srt':lines.append(str(i))
        lines.append(f"{stamp(s['start'],'.' if kind=='vtt' else ',')} --> {stamp(s['end'],'.' if kind=='vtt' else ',')}")
        text=s['text'].replace('-->','→').replace('\n',' ')
        if kind=='vtt':text=text.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        lines.extend([text,''])
    return '\n'.join(lines)

def transcribe_file(path,callback=None,limit=None):
    global _model
    if not available():raise ValueError('语音模型尚未准备好，请先下载模型或手动确认日期')
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model=WhisperModel(str(MODEL_PATH),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
        # 直接本地解码MP4音轨；不调用外部转写服务，不触发模型下载。
        from faster_whisper.audio import decode_audio
        audio=decode_audio(str(path),sampling_rate=16000)
        if limit: audio=audio[:int(limit*16000)]
        iterator,info=_model.transcribe(audio,language='zh',beam_size=5,vad_filter=True,word_timestamps=True,condition_on_previous_text=False,initial_prompt='电子天平校验。天平编号，校验人员，标准砝码，第一次称重，第二次称重，第三次称重，克，毫克，校验日期。')
        rows=[]
        for s in iterator:
            if s.no_speech_prob>.8 or s.avg_logprob<-1.2:continue
            phrases=[];chunk=[]
            for word in (s.words or []):
                if chunk and (word.start-chunk[-1].end>1.2 or word.end-chunk[0].start>8):
                    phrases.append(chunk);chunk=[]
                chunk.append(word)
                if re.search('[。！？!?，,；;]$',word.word):phrases.append(chunk);chunk=[]
            if chunk:phrases.append(chunk)
            for phrase in phrases or [None]:
                rows.append({'start':round(phrase[0].start if phrase else s.start,3),'end':round(phrase[-1].end if phrase else s.end,3),'text':''.join(w.word for w in phrase).strip() if phrase else s.text.strip(),'avg_logprob':round(s.avg_logprob,4),'no_speech_prob':round(s.no_speech_prob,4)})
            if callback:callback(round(s.end/max(info.duration,.1)*100))
    return rows

def progress(ident,**fields):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
        if r is not None:r.setdefault('speech',{}).update(fields);save(con,r)

def match_spoken_date(entered,candidates):
    if not entered or not candidates:
        return {'status':'unavailable','message':'未取得可比对的口述日期，保留填写的时间'}
    matches=[]
    for candidate in candidates:
        spoken=candidate.get('datetime') or candidate['date']
        precision=min(len(entered),len(spoken))
        matches.append(entered[:precision]==spoken[:precision])
    if all(matches):return {'status':'matched','message':'填写时间与视频口述日期一致（按口述可识别的精度核对）'}
    if any(matches):return {'status':'ambiguous','message':'视频中存在不同的口述日期，请回听核对；填写的时间未被覆盖'}
    return {'status':'conflict','message':'填写时间与视频口述日期不一致，请回听核对；填写的时间未被覆盖'}

def transcribe_record(ident):
    try:
        with connect() as con:r=get_record(con,ident)
        if r is None:return
        rows=transcribe_file(DATA/'videos'/r['video'],lambda p:progress(ident,progress=min(p,99),message='正在识别视频语音'))
        candidates=extract_dates(rows)
        from backend.speech_calls import extract_calls, associate_calls
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            if r is None:return
            r['speech'].update(status='completed',progress=100,message='语音转写完成',segments=rows,candidates=candidates,weighing_calls=extract_calls(rows),completed_at=now())
            r['speech']['date_match']=match_spoken_date(r.get('captured_at'),candidates)
            associate_calls(r)
            from backend.acceptance import auto_accept_readings
            auto_accept_readings(r)
            adopted=None
            if not r.get('captured_at') and len(candidates)==1:
                candidate=candidates[0]
                adopted=candidate['datetime'] or candidate['date']
                r.update(captured_at=adopted,date_confirmed=True,date_reason='从视频口述自动提取，可在汇总中核对',
                         date_evidence={'source':'speech_auto','candidate':candidate,'reference':'spoken','precision':candidate['precision']})
            save(con,r);audit(con,None,'语音转写完成',ident,{'segments':len(rows),'adopted_date':adopted})
    except Exception as e:
        progress(ident,status='failed',message='语音识别失败：'+str(e),progress=0)
