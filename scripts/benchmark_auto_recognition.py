"""只读客户视频，独立临时库：核对首次结果、缓存重跑和自动采纳。"""
from pathlib import Path
import os,sys,tempfile,json,time,hashlib,gzip,copy
root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root))
(root/'tmp').mkdir(exist_ok=True)
os.environ['BALANCE_DATA']=tempfile.mkdtemp(prefix='auto-benchmark-',dir=root/'tmp')
os.environ['BALANCE_INITIAL_PASSWORD']='BenchmarkPassword123!'
import cv2
from backend import vision
from backend.store import init,connect,save,get_record
from backend.recognition_cache import RecognitionCache

def main():
    path=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'295ed49aaa4dc37eadf402db4d0b7434.mp4'
    if len(sys.argv)==1 and not path.is_file():path=root/'video'/path.name
    reference=root/'tmp/recognition-serial.json.gz'
    if not path.exists():raise SystemExit('请提供示例MP4')
    init()
    with connect() as con:
        balance=json.loads(con.execute('SELECT body FROM balances WHERE code="F001"').fetchone()['body'])
        balance.update(unique='DZTP170911C')
        con.execute('UPDATE balances SET body=? WHERE code=?',(json.dumps(balance,ensure_ascii=False),'F001'))
    cap=cv2.VideoCapture(str(path));duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/cap.get(cv2.CAP_PROP_FPS);cap.release()
    digest=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
    record=dict(id='cold',video=str(path),filename=path.name,sha256=digest,duration=duration,operator='JY001',operator_name='测试检验人员',balance=balance,roi=[.1,.65,.9,.8],status='analyzing',readings=[],candidates=[],cards=[],identity_status='unknown',balance_verified=False,checks={'clean':True,'level':True,'internal':'是'},captured_at='2026-09-10T15:45',date_confirmed=True,notes='测试',review=None)
    record.update(size=path.stat().st_size,imported_at='2026-11-04T12:00:00+08:00')
    with connect() as con:save(con,record)
    seen={};inspect=vision.inspect_sample
    def traced(item,*args,**kwargs):
        result=inspect(item,*args,**kwargs)
        seen[item[0]]={'display':result.get('display'),'pixels':hashlib.sha256(memoryview(item[2])).hexdigest() if item[2] is not None else None}
        return result
    vision.inspect_sample=traced
    start=time.perf_counter();vision.analyze('cold');cold_seconds=time.perf_counter()-start
    with connect() as con:cold=get_record(con,'cold')
    assert cold['status']=='confirming',cold.get('stage')
    assert cold['automatic_verification']['accepted']==9,cold['automatic_verification']
    assert cold['conclusion']=='校验有效',cold['conclusion']
    print('Cold complete',round(cold_seconds,3),'seconds',flush=True)
    differences=None
    if reference.exists() and path.name=='295ed49aaa4dc37eadf402db4d0b7434.mp4':
        with gzip.open(reference,'rt',encoding='utf-8') as f:baseline=json.load(f)
        differences=[]
        for row in baseline:
            current=seen[row['n']]
            # JSON归一化仅处理tuple/list差异；文字、框、置信度、小数位、单位和圆圈均逐项比较。
            if row.get('pixels')!=current['pixels'] or json.dumps(row.get('display'),sort_keys=True)!=json.dumps(current['display'],sort_keys=True):differences.append(row['t'])
        assert len(baseline)==len(seen) and not differences,differences
    repeat=copy.deepcopy(record);repeat['id']='repeat'
    with connect() as con:save(con,repeat)
    vision._ocr_cache.clear();vision._display_cache.clear()
    # 新建缓存对象模拟服务重启后再次读取磁盘；禁止解码和推理以确认没有暗中重跑。
    vision.disk_cache=RecognitionCache(vision.disk_cache.path)
    vision.cv2.VideoCapture=lambda *a:(_ for _ in ()).throw(AssertionError('cached video must not decode'))
    start=time.perf_counter();vision.analyze('repeat');repeat_seconds=time.perf_counter()-start
    with connect() as con:cached=get_record(con,'repeat')
    assert cached['readings']==cold['readings'] and cached['identity_status']==cold['identity_status']
    assert cached['conclusion']==cold['conclusion']
    report={'video':path.name,'duration':duration,'frames_compared':len(seen),'different_frames':differences,'cold_seconds':cold_seconds,'persistent_repeat_seconds':repeat_seconds,'auto_accepted':cached['automatic_verification']['accepted'],'conclusion':cached['conclusion'],'first_pass_stage_seconds':cold['ocr_diagnostics'].get('stage_seconds'),'readings':[{'value':x['value'],'unit':x['unit'],'timestamp':x['timestamp']} for x in cached['readings']]}
    performance = cold['ocr_diagnostics']['performance']
    report['cpu_configuration'] = {key: performance[key] for key in ('workers','intra_threads','fixed_camera')}
    (root/'tmp/auto-recognition-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__':main()
