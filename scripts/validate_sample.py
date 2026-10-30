"""只读客户视频，离线评估指定ROI的稳定读数，结果写入tmp。"""
import json
import pathlib
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
import cv2
from backend.vision import frame_at,crop,ocr,reading_from_lines
from backend.domain import StableCollector
p=pathlib.Path(sys.argv[1]); roi=[float(x) for x in sys.argv[2].split(',')]
cap=cv2.VideoCapture(str(p)); fps=cap.get(5); duration=cap.get(7)/fps
if len(sys.argv)>3: duration=min(duration,float(sys.argv[3]))
collector=StableCollector(zero_tolerance='.0002'); found=[]; recognized=0
for n in range(int(duration*2)):
    t=n*.5
    cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
    ok,frame=cap.read()
    if not ok: collector.feed(t,None); continue
    image=crop(frame,roi)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    readable=gray.mean()>25 and gray.std()>8
    parsed,conf=reading_from_lines(ocr(image)) if readable else (None,0)
    if parsed:recognized+=1
    result=collector.feed(t,parsed,conf,readable)
    if result:found.append(result);print(json.dumps(result),flush=True)
    if n%60==0:print('progress',round(t/duration*100),flush=True)
cap.release()
out={'video':p.name,'roi':roi,'duration':duration,'sampled_frames':int(duration*2),'recognized_frames':recognized,'stable_candidates':found}
pathlib.Path('tmp').mkdir(exist_ok=True)
pathlib.Path('tmp/sample-ocr-validation.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE',len(found),flush=True)
