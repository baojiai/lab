"""离线 OCR 与可替换的 YOLOv5 ONNX 检测适配器。"""
import json
import os
from pathlib import Path
import threading
import cv2
import numpy as np
from backend.domain import StableCollector, parse_reading
from backend.store import DATA, connect, get_record, save, audit
from backend.inference_runtime import ExactCache,image_key,engine_call,ordered_map,WORKERS
from backend.recognition_cache import cache as disk_cache,cache_key,video_key,REVISION
from backend.acceptance import auto_accept_readings

_lock = threading.Lock()
_detector = None
_ocr_cache=ExactCache(2048)
_display_cache=ExactCache(1024)

def ocr(image):
    key=image_key(image,'rapidocr-1.4.4-resize160-pad12-v1')
    cached=_ocr_cache.get(key)
    if cached is not None:return cached
    disk_key='ocr:'+cache_key(image,REVISION)
    cached=disk_cache.get(disk_key)
    if cached is not None:
        _ocr_cache.put(key,cached)
        return cached
    scale=1
    if image.shape[0]<160:
        scale=min(3,160/image.shape[0])
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
    image=cv2.copyMakeBorder(image,12,12,12,12,cv2.BORDER_REPLICATE)
    result,_=engine_call(image)
    lines=[{'box':((np.array(x[0],dtype=float)-12)/scale).tolist(), 'text':x[1], 'confidence':float(x[2])} for x in (result or [])]
    _ocr_cache.put(key,lines)
    disk_cache.put(disk_key,lines)
    return lines

def read_display(image):
    key=image_key(image,'display-circle-unit-dual-read-v1')
    cached=_display_cache.get(key)
    if cached is not None:return cached
    from backend.stability import number_line,circle_indicator
    lines=ocr(image);parsed,confidence=reading_from_lines(lines)
    unit_recovered=False
    if not parsed:
        main=number_line(lines)
        if main:
            box=np.array(main['box']);ih,iw=image.shape[:2];h=float(np.ptp(box[:,1]))
            x1=max(0,int(box[:,0].max())+1);x2=min(iw,int(x1+h*3))
            y1=max(0,int(box[:,1].min()-h*.2));y2=min(ih,int(box[:,1].max()+h*.2))
            if x2-x1>h*.2 and y2>y1:
                region=image[y1:y2,x1:x2];votes=[]
                # 对单位图像单独识别，保留图像证据，不直接将OCR字符串9替换为g。
                for factor in (2,3):
                    enlarged=cv2.resize(region,None,fx=factor,fy=factor,interpolation=cv2.INTER_CUBIC)
                    result,_=engine_call(enlarged,use_det=False,use_cls=False,use_rec=True)
                    if result:
                        text=result[0][0].strip().lower();score=float(result[0][1])
                        if text in ('g','mg') and score>=.9:votes.append((text,score))
                if len(votes)==2 and votes[0][0]==votes[1][0]:
                    unit=votes[0][0];score=min(x[1] for x in votes)
                    lines.append({'box':[[x1,y1],[x2,y1],[x2,y2],[x1,y2]],'text':unit,'confidence':score,'source':'独立单位图像复读'})
                    parsed=(main['text'].strip(),unit);confidence=min(main['confidence'],score);unit_recovered=True
    indicator=circle_indicator(image,lines)
    result={'lines':lines,'parsed':parsed,'confidence':confidence,'indicator':indicator,'unit_recovered':unit_recovered}
    _display_cache.put(key,result)
    return result

def sampled_frames(cap,duration):
    # 保留原CAP_PROP_POS_MSEC选帧方式，避免视频时间戳差异改变证据帧。
    for n in range(int(duration*2)):
        t=n*.5;cap.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,frame=cap.read()
        yield n,t,frame if ok else None

def inspect_sample(item,roi,duration):
    from time import perf_counter
    n,t,frame=item
    if frame is None:return {'n':n,'timestamp':t,'missing':True}
    started=perf_counter()
    card_lines=ocr(frame) if t<duration/2 else []
    card_seconds=perf_counter()-started
    started=perf_counter()
    selected=roi or detect(frame)
    display=None;readable=False
    if selected:
        patch=crop(frame,selected);gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
        readable=float(gray.mean())>25 and float(gray.std())>8
        display=read_display(patch) if readable else {'lines':[],'parsed':None,'confidence':0,'indicator':{'status':'unknown'}}
    return {'n':n,'timestamp':t,'missing':False,'card_lines':card_lines,'width':frame.shape[1],'roi':selected,'display':display,'readable':readable,'timing':{'cards':card_seconds,'display':perf_counter()-started}}

def reading_from_lines(lines):
    """单位可能是独立OCR框：只合并同行、右侧且相邻的数值与单位。"""
    import re
    values=[]
    for line in lines:
        parsed=parse_reading(line['text'])
        if parsed:
            values.append((parsed,line['confidence']))
            continue
        if not re.fullmatch(r'[+-]?\d+(?:\.\d+)?',line['text'].strip()): continue
        box=np.array(line['box']); x2=box[:,0].max(); y=box[:,1].mean(); h=max(1,np.ptp(box[:,1]))
        units=[]
        for unit in lines:
            if unit['text'].strip().lower() not in ('g','mg'): continue
            ub=np.array(unit['box'])
            if 0<=ub[:,0].min()-x2<=h*5 and abs(ub[:,1].mean()-y)<=h:
                units.append(unit)
        if len(units)==1:
            values.append(((line['text'].strip(),units[0]['text'].strip().lower()),min(line['confidence'],units[0]['confidence'])))
    return values[0] if len(values)==1 else (None,0)

def frame_at(path, timestamp):
    cap=cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC,timestamp*1000)
        ok, frame=cap.read()
        if not ok:
            raise ValueError('无法读取该时间的视频画面')
        return frame
    finally:
        cap.release()

def detect(frame):
    """接受官方 YOLOv5 导出的未含 NMS ONNX: [1,N,5+nc]，类别0为显示框。"""
    global _detector
    path=os.getenv('YOLO_ONNX_PATH')
    if not path:
        return None
    with _lock:
        if _detector is None:
            import onnxruntime as ort
            _detector=ort.InferenceSession(path,providers=['CPUExecutionProvider'])
        size=640
        h,w=frame.shape[:2]
        ratio=min(size/w,size/h)
        rw,rh=round(w*ratio),round(h*ratio)
        left,top=(size-rw)//2,(size-rh)//2
        canvas=np.full((size,size,3),114,dtype=np.uint8)
        canvas[top:top+rh,left:left+rw]=cv2.resize(frame,(rw,rh))
        tensor=canvas[:,:,::-1].transpose(2,0,1)[None].astype(np.float32)/255
        out=_detector.run(None,{_detector.get_inputs()[0].name:tensor})[0]
    if out.ndim!=3 or out.shape[2]<6:
        raise ValueError('模型输出不兼容：需要 YOLOv5 [1,N,5+类别数]')
    rows=out[0]
    scores=rows[:,4]*rows[:,5]
    idx=int(np.argmax(scores))
    if scores[idx]<.5:
        return None
    x,y,bw,bh=rows[idx,:4]
    x1,y1=max(0,(x-bw/2-left)/ratio),max(0,(y-bh/2-top)/ratio)
    x2,y2=min(w,(x+bw/2-left)/ratio),min(h,(y+bh/2-top)/ratio)
    return [float(x1/w),float(y1/h),float(x2/w),float(y2/h)] if x2>x1 and y2>y1 else None

def crop(frame, roi):
    h,w=frame.shape[:2]
    x1,y1,x2,y2=roi
    return frame[int(y1*h):max(int(y1*h)+1,int(y2*h)),int(x1*w):max(int(x1*w)+1,int(x2*w))]

def preview_reading(path,timestamp,roi):
    import base64
    patch=crop(frame_at(path,timestamp),roi)
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    readable=float(gray.mean())>25 and float(gray.std())>8
    result=read_display(patch)
    lines=result['lines'];parsed=result['parsed'];confidence=result['confidence'];indicator=result['indicator']
    warnings=[]
    if not readable:warnings.append('画面偏暗或对比度不足，请选择清晰的显示画面')
    if indicator['status']=='present':warnings.append('左上方圆圈仍在：当前只能试读数字，不可采集为稳定称量；需圆圈消失后连续稳定2秒')
    elif indicator['status']=='unknown':warnings.append(indicator['message'])
    if not parsed:warnings.append('未读到完整数字与g/mg单位，请确保选框包含全部数字、小数点和右侧单位')
    elif confidence<.8:warnings.append('识别可信度偏低，请调整选框或更换画面')
    if parsed and abs(float(parsed[0]))==0:warnings.append('当前为空载零值，建议选择放入砝码后的画面检查选框')
    ok,buf=cv2.imencode('.jpg',patch)
    return {'lines':lines,'reading':{'value':parsed[0],'unit':parsed[1]} if parsed else None,'confidence':confidence,'warnings':warnings,'image':'data:image/jpeg;base64,'+base64.b64encode(buf.tobytes()).decode(),'readable':readable,'indicator':indicator,'unit_recovered':result['unit_recovered'],'eligible_for_stability_window':bool(parsed and confidence>=.8 and readable and indicator['status']=='absent'),'single_frame_is_measurement':False}

def progress(ident, **fields):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        r=get_record(con,ident)
        r.update(fields)
        save(con,r)

def analyze(ident):
    try:
        with connect() as con:
            r=get_record(con,ident)
            users=con.execute('SELECT code FROM users WHERE role="operator" AND active=1').fetchall()
            device_codes={}
            for row in con.execute('SELECT body FROM balances'):
                b=json.loads(row['body'])
                if b['active']:
                    device_codes[b['code']]=b['code'];device_codes[b['unique']]=b['code']
        from time import perf_counter
        started=perf_counter()
        known={x['code'] for x in users}
        result_key=video_key(r)
        bundle=disk_cache.get(result_key) if result_key else None
        if bundle is not None:
            bundle['diagnostics']['performance']={'workers':WORKERS,'elapsed_seconds':round(perf_counter()-started,3),'cache':'video','original_elapsed_seconds':bundle['diagnostics'].get('performance',{}).get('elapsed_seconds')}
            finish_analysis(ident,bundle,known,device_codes)
            return
        path=DATA/'videos'/r['video']
        cap=cv2.VideoCapture(str(path))
        fps=cap.get(cv2.CAP_PROP_FPS)
        count=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        duration=count/fps if fps>0 else 0
        if not 0<duration<=7200:
            cap.release()
            raise ValueError('视频无法解码或超过两小时限制')
        progress(ident,duration=duration,stage='正在读取开头的人员编号与天平编号',progress=2)
        import re
        from decimal import Decimal
        divisions=[Decimal(x) for x in re.findall(r'\d+(?:\.\d+)?',r['balance']['division'])]
        smallest=min(Decimal(x['nominal']) for x in r['balance']['rules'])
        zero_tolerance=min(max(divisions)*Decimal('.002'),smallest*Decimal('.001')) if divisions else Decimal('0')
        from backend.identity import card_candidates,summarize,apply_identity_result
        card_observations=[];candidates=[];collector=StableCollector(zero_tolerance=zero_tolerance)
        diagnostics={'sampled':0,'readable_frames':0,'parsed_frames':0,'unparsed_frames':0,'zero_frames':0,'busy_circle_frames':0,'indicator_unknown_frames':0,'samples':[],'stage_seconds':{'cards':0,'display':0}}
        known={x['code'] for x in users}
        try:
            from time import perf_counter
            inspect=lambda item:inspect_sample(item,r.get('roi'),duration)
            for observation in ordered_map(inspect,sampled_frames(cap,duration)):
                n=observation['n'];t=observation['timestamp']
                if observation['missing']:
                    collector.feed(t,None)
                    continue
                for key,value in observation['timing'].items():diagnostics['stage_seconds'][key]+=value
                if t<duration/2:
                    lines=observation['card_lines']
                    card_observations.append({'timestamp':t,'width':observation['width'],'lines':lines})
                roi=observation['roi']
                if roi:
                    display=observation['display'];readable=observation['readable']
                    lines=display['lines'];parsed=display['parsed'];confidence=display['confidence'];indicator=display['indicator']
                    diagnostics['sampled']+=1
                    diagnostics['readable_frames']+=int(readable)
                    diagnostics['parsed_frames' if parsed else 'unparsed_frames']+=1
                    diagnostics['busy_circle_frames']+=int(indicator['status']=='present')
                    diagnostics['indicator_unknown_frames']+=int(indicator['status']=='unknown')
                    if parsed and abs(Decimal(parsed[0])/(1000 if parsed[1]=='mg' else 1))<=zero_tolerance:diagnostics['zero_frames']+=1
                    if n%20==0 and len(diagnostics['samples'])<30:
                        diagnostics['samples'].append({'timestamp':t,'texts':[x['text'] for x in lines],'parsed':parsed,'confidence':confidence,'indicator':indicator['status']})
                    found=collector.feed(t,parsed,confidence,readable,instrument_stable=indicator['status']=='absent')
                    if found:
                        found['id']=f'auto-{len(candidates)+1}'
                        found['source']='圆圈消失且OCR示值连续稳定2秒'
                        found['stability_evidence']={'mode':'circle_absent','status':'verified','window_seconds':2,'window_start':round(t-2,3),'window_end':t,'indicator':'absent'}
                        found['roi']=roi
                        candidates.append(found)
                if n%10==0:
                    progress(ident,progress=min(97,round(100*t/duration)),stage='正在识别稳定示值' if roi else '未配置显示区域，正在核对开头编号')
            diagnostics['performance']={'workers':WORKERS,'elapsed_seconds':round(perf_counter()-started,3),'ocr_cache':_ocr_cache.info(),'display_cache':_display_cache.info()}
        finally:
            cap.release()
        bundle={'candidates':candidates,'diagnostics':diagnostics,'card_observations':card_observations}
        if result_key:disk_cache.put(result_key,bundle)
        finish_analysis(ident,bundle,known,device_codes)
    except Exception as exc:
        progress(ident,status='failed',stage='分析失败：'+str(exc),progress=0)

def finish_analysis(ident,bundle,known,device_codes):
    from backend.identity import card_candidates,summarize,apply_identity_result
    candidates=bundle['candidates'];diagnostics=bundle['diagnostics']
    card_hits=[];cards=[]
    for item in bundle['card_observations']:
        hits=card_candidates(item['lines'],item['timestamp'],item['width'],known,device_codes)
        card_hits.extend(hits)
        if hits:cards.append({'timestamp':item['timestamp'],'lines':item['lines']})
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        r=get_record(con,ident)
        warnings=[]
        if not diagnostics['sampled']:warnings.append('未取得显示区域，请框选完整数字和单位后重新分析')
        elif diagnostics['parsed_frames']==0:warnings.append('没有读到包含单位的完整示值，可能是选框裁掉数字或g/mg单位，请先单帧试读')
        elif not candidates:warnings.append('读到了部分示值，但未找到连续稳定2秒的称量，请检查反光、单位和空载回零过程')
        elif len(candidates)<9:warnings.append(f'仅找到{len(candidates)}个稳定候选，缺少的称量需结合原视频核对')
        elif len(candidates)>9:warnings.append(f'找到{len(candidates)}个稳定候选，多于九次，需核对称量分配后处理')
        r.update(status='confirming',progress=100,stage='分析完成，稳定示值已自动核验' if candidates else '未提取到稳定称量，请检查选框与单位',stability_policy='circle_absent_v1',ocr_diagnostics=diagnostics,ocr_warnings=warnings,cards=cards,candidates=candidates)
        apply_identity_result(r,{'status':'completed','progress':100,'message':'编号卡片识别完成','scan_start':0,'scan_end':r['duration']/2,'candidates':summarize(card_hits)},known,device_codes)
        # 仅将可匹配到标称值附近的候选排列，超限仍保留；多余值必须人工分配。
        from backend.domain import grams
        readings=[]; counts=[0,0,0]
        for c in candidates:
            val=grams(c['value'],c['unit'])
            distances=[abs(val-grams(rule['nominal'],'g'))/grams(rule['nominal'],'g') for rule in r['balance']['rules']]
            i=distances.index(min(distances))
            if min(distances)>.1 or counts[i]>=3: continue
            counts[i]+=1
            readings.append(dict(rule_index=i,repeat=counts[i],candidate_id=c['id'],original=c.copy(),value=c['value'],unit=c['unit'],timestamp=c['timestamp'],stability_evidence=c.get('stability_evidence',{}),confirmed=False,evidence_confirmed=False,range_confirmed=not r['balance']['dual']))
        r['readings']=readings
        verification=auto_accept_readings(r)
        if candidates:r['stage']=f'分析完成，自动采纳{verification["accepted"]}/9项示值'
        save(con,r); audit(con,None,'分析完成',ident,{'candidates':len(candidates),'automatic_verification':verification,'performance':diagnostics.get('performance')})
