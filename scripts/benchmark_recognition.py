"""只读同一视频：旧串行实现/新并行实现/精确缓存重跑，逐帧核对语义。"""
from pathlib import Path
import sys,json,time,hashlib,importlib.util,gzip
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import cv2
from backend import vision as optimized
from backend.domain import StableCollector
from backend.identity import card_candidates,summarize
from backend.inference_runtime import ordered_map,WORKERS,engine_call
from backend.store import connect

root=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('serial_vision_baseline',root/'tests/fixtures/vision_serial_reference.py')
baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)
path=Path(sys.argv[1]) if len(sys.argv)>1 else root/'295ed49aaa4dc37eadf402db4d0b7434.mp4'
roi=[.1,.65,.9,.8]
cap=cv2.VideoCapture(str(path));duration=cap.get(7)/cap.get(5);cap.release()
if len(sys.argv)>2:duration=min(duration,float(sys.argv[2]))
with connect() as c:
    people={x['code'] for x in c.execute('SELECT code FROM users WHERE role="operator" AND active=1')};devices={}
    for row in c.execute('SELECT body FROM balances'):
        b=json.loads(row['body'])
        if b['active']:devices[b['code']]=b['code'];devices[b['unique']]=b['code']

def frames():
    cap=cv2.VideoCapture(str(path))
    try:
        for n in range(int(duration*2)):
            t=n*.5;start=time.perf_counter();cap.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,frame=cap.read()
            yield n,t,frame if ok else None,time.perf_counter()-start
    finally:cap.release()

def inspect(item,module):
    n,t,frame,decode=item
    if frame is None:return {'n':n,'t':t,'missing':True,'timing':{'decode':decode}}
    start=time.perf_counter();lines=module.ocr(frame) if t<duration/2 else [];card_time=time.perf_counter()-start
    image=module.crop(frame,roi);gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);readable=bool(gray.mean()>25 and gray.std()>8)
    start=time.perf_counter();display=module.read_display(image) if readable else None;display_time=time.perf_counter()-start
    return {'n':n,'t':t,'missing':False,'pixels':hashlib.sha256(memoryview(frame)).hexdigest(),'readable':readable,'cards':card_candidates(lines,t,frame.shape[1],people,devices),'display':display,'timing':{'decode':decode,'cards':card_time,'display':display_time}}

def summary(rows):
    collector=StableCollector(zero_tolerance='.0002');points=[];hits=[]
    for row in rows:
        hits.extend(row.get('cards',[]));d=row.get('display')
        point=collector.feed(row['t'],d['parsed'] if d else None,d['confidence'] if d else 0,row.get('readable',False),instrument_stable=bool(d and d['indicator']['status']=='absent'))
        if point:points.append(point)
    return {'readings':points,'cards':summarize(hits)}

def semantic(row):
    # 精确比较像素、文字框、置信度、单位复读、圆圈、身份候选；只有计时不参与比较。
    return {k:v for k,v in row.items() if k!='timing'}

def run(label,module,parallel=False):
    start=time.perf_counter()
    rows=[]
    source=ordered_map(lambda x:inspect(x,module),frames()) if parallel else (inspect(x,module) for x in frames())
    for row in source:
        rows.append(row)
        if row['n']%80==0:print(label,round(row['t']/duration*100),'%',flush=True)
    elapsed=time.perf_counter()-start
    out={'seconds':elapsed,'frames':len(rows),'summary':summary(rows),'stage_seconds':{k:sum(r['timing'].get(k,0) for r in rows) for k in ('decode','cards','display')}}
    with gzip.open(root/f'tmp/recognition-{label}.json.gz','wt',encoding='utf-8') as f:json.dump(rows,f,ensure_ascii=False)
    print(label,'DONE',round(elapsed,3),'seconds',len(out['summary']['readings']),'readings',flush=True)
    return rows,out

print('Warmup',flush=True)
frame=optimized.frame_at(path,0)
baseline.ocr(frame);baseline.read_display(baseline.crop(frame,roi))
optimized.ocr(frame);optimized.read_display(optimized.crop(frame,roi))
list(ordered_map(lambda _:engine_call(frame),range(WORKERS)))
optimized._ocr_cache.clear();optimized._display_cache.clear()
old,old_report=run('serial',baseline)
new,new_report=run('parallel',optimized,True)
differences=[a['t'] for a,b in zip(old,new) if semantic(a)!=semantic(b)]
repeat,repeat_report=run('cached-repeat',optimized,True)
repeat_differences=[a['t'] for a,b in zip(new,repeat) if semantic(a)!=semantic(b)]
report={'video':path.name,'duration':duration,'roi':roi,'workers':WORKERS,'sample_rate':2,'serial':old_report,'parallel':new_report,'cached_repeat':repeat_report,'speedup':old_report['seconds']/new_report['seconds'],'repeat_speedup':old_report['seconds']/repeat_report['seconds'],'different_frames':differences,'repeat_different_frames':repeat_differences,'all_frames_equal':len(old)==len(new)==len(repeat) and not differences and not repeat_differences,'ocr_cache':optimized._ocr_cache.info(),'display_cache':optimized._display_cache.info()}
(root/'tmp/recognition-speed-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
assert report['all_frames_equal'],'优化前后逐帧输出不一致，需要排查后才能启用'
