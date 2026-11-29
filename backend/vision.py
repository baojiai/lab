"""离线 OCR 与可替换的 YOLOv5 ONNX 检测适配器。"""
import json
import os
from pathlib import Path
import re
import threading
import cv2
import numpy as np
from backend import fixed_camera
from backend.domain import grams, unload_tolerance, StableCollector, parse_reading, stability_mode, stable_indicator_status
from backend.store import ROOT, DATA, connect, get_record, save, audit
from backend.inference_runtime import ExactCache,image_key,engine_call,ordered_map,WORKERS,CPU_THREADS
from backend.recognition_cache import cache as disk_cache,cache_key,video_key,REVISION,DISPLAY_REVISION
from backend.acceptance import auto_accept_readings
from backend.range_video import RangeObserver, recover_display_decimal, recover_decimal, recover_final_one, reread_unit, supported as supports_range_video

_lock = threading.Lock()
_detector = None
_detector_path = None
_ocr_cache=ExactCache(2048)
_display_cache=ExactCache(1024)

def is_unitless_zero(lines):
    from backend.stability import number_line
    main=number_line(lines)
    return bool(main and main['confidence']>=.9 and re.fullmatch(r'[+-]?0\.0+',main['text'].strip()))

def ocr(image, *, auto_rotate=True):
    revision=REVISION if auto_rotate else DISPLAY_REVISION
    key=image_key(image,revision)
    cached=_ocr_cache.get(key)
    if cached is not None:return cached
    disk_key='ocr:'+cache_key(image,revision)
    cached=disk_cache.get(disk_key)
    if cached is not None:
        _ocr_cache.put(key,cached)
        return cached
    scale=1
    if image.shape[0]<160:
        scale=min(3,160/image.shape[0])
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
    image=cv2.copyMakeBorder(image,12,12,12,12,cv2.BORDER_REPLICATE)
    result,_=engine_call(image,use_cls=auto_rotate)
    lines=[{'box':((np.array(x[0],dtype=float)-12)/scale).tolist(), 'text':x[1], 'confidence':float(x[2])} for x in (result or [])]
    _ocr_cache.put(key,lines)
    disk_cache.put(disk_key,lines)
    return lines

def read_display(image, mode='circle_absent', *, sartorius=False, maximum=None):
    key=image_key(image,(mode,sartorius,maximum))
    cached=_display_cache.get(key)
    if cached is not None:return cached
    from backend.stability import number_line,circle_indicator
    # 正向拍摄的天平屏幕无需纠正文字方向，七段数字容易被误旋转 180°。
    lines=ocr(image,auto_rotate=False)
    # Printed Max/Min and graduation markings can be inside the detector box.
    # Exclude their row from both the unit search and the busy-symbol search.
    header = [line for line in lines if re.match(r'^(max|min)\b', line['text'].strip(), re.I)]
    header_bottom = 0
    if len(header) >= 2:
        header_bottom = int(max(y for line in header for _, y in line['box'])) + 1
        lines = [line for line in lines if np.mean(np.array(line['box'])[:, 1]) > header_bottom]
    overlap=.45 if mode=='unit_visible' else .15
    parsed,confidence=reading_from_lines(lines,max_overlap=overlap,prefer_display=sartorius)
    unit_recovered=False
    if sartorius and (not valid_sartorius_reading(parsed) or confidence<.8):
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        contrast=cv2.cvtColor(cv2.createCLAHE(clipLimit=2).apply(gray),cv2.COLOR_GRAY2BGR)
        alternate=ocr(contrast,auto_rotate=False)
        recovered,score=reading_from_lines(alternate,max_overlap=overlap,prefer_display=True)
        if valid_sartorius_reading(recovered):
            if valid_sartorius_reading(parsed) and parsed!=recovered:
                return {'lines':lines,'parsed':None,'confidence':0,'unit_recovered':False,
                        'indicator':{'status':'unknown','message':'两次画面复读的示值不一致'}}
            if not valid_sartorius_reading(parsed) or score>confidence:
                lines,parsed,confidence=alternate,recovered,score
    if mode=='unit_visible' and (not parsed or confidence<.8):
        main=number_line(lines)
        if main:
            h,w=image.shape[:2]
            x1,x2,y2=int(w*.05),int(w*.94),int(h*.77)
            if x2>x1 and y2>0:
                tighter=ocr(image[:y2,x1:x2],auto_rotate=False)
                recovered,score=reading_from_lines(tighter,max_overlap=.45,prefer_display=sartorius)
                if (recovered and score>=.8 and recovered[0]==main['text'].strip()
                    and (not sartorius or valid_sartorius_reading(recovered))):
                    parsed,confidence=recovered,score
                    unit_recovered=True
                    lines=[{**line,'box':[[x+x1,y] for x,y in line['box']]} for line in tighter]
    if sartorius and (not parsed or confidence<.8):
        main=number_line(lines)
        if main:
            unit=reread_unit(image,main,lines,parsed[1] if parsed else None,engine_call)
            if unit:
                parsed=(main['text'].strip(),unit['text'])
                confidence=min(main['confidence'],unit['confidence'])
                lines=lines+[unit]
                unit_recovered=True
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
    if (not sartorius and parsed and parsed[1] == 'g'
            and re.fullmatch(r'[+-]?\d{1,3}\.\d{3}', parsed[0])):
        main = number_line(lines)
        if main and main['text'].strip() == parsed[0]:
            right = max(x for x, _ in main['box'])
            unit_edges = [min(x for x, _ in line['box']) for line in lines
                          if line['text'].strip().lower() == 'g' and min(x for x, _ in line['box']) > right]
            if unit_edges:
                value = recover_final_one(image[:, :int(min(unit_edges))], main)
                if value:
                    parsed = (value, 'g')
                    lines = [dict(line, text=value, source='末位数字笔画复核') if line is main else line for line in lines]
    if parsed and parsed[1] == 'g' and re.fullmatch(r'[+-]?\d{5,7}', parsed[0]):
        main = number_line(lines)
        if main and main['text'].strip() == parsed[0]:
            value = recover_display_decimal(image, main)
            if value:
                parsed = (value, 'g')
                lines = [dict(line, text=value, source='画面小数点') if line is main else line for line in lines]
    if sartorius and not valid_sartorius_reading(parsed):
        main=number_line(lines)
        value=None
        if main and parsed and parsed[1]=='g':
            value=recover_decimal(image,main) or recover_final_one(image,main)
        if value:
            parsed=(value,'g')
            lines=[dict(line,text=value,source='数字局部画面复读') if line is main else line for line in lines]
        else:
            parsed,confidence=None,0
    if parsed and maximum and abs(grams(*parsed)) > max(grams(v.strip(), 'g') for v in maximum.split('/')):
        parsed, confidence = None, 0
    if mode=='unit_visible':
        visible=parsed is not None and confidence>=.8
        indicator={'status':'present' if visible else 'unknown',
                   'message':'已读到显示单位，仍需连续稳定2秒' if visible else '未确认数字及其显示单位，暂不能判定稳定'}
    else:
        indicator=circle_indicator(image,lines,header_bottom=header_bottom)
    result={'lines':lines,'parsed':parsed,'confidence':confidence,'indicator':indicator,'unit_recovered':unit_recovered}
    if mode=='unit_visible' and not parsed:
        result['zero_without_unit']=is_unitless_zero(lines)
    _display_cache.put(key,result)
    return result

def valid_sartorius_reading(parsed):
    if not parsed:
        return False
    value,unit=parsed
    pattern=r'[+-]?\d{1,3}\.\d{4}' if unit=='g' else r'[+-]?\d{1,5}\.\d{1,2}'
    return bool(re.fullmatch(pattern,value))

def sampled_frames(cap,duration):
    # 保留原CAP_PROP_POS_MSEC选帧方式，避免视频时间戳差异改变证据帧。
    for n in range(int(duration*2)):
        t=n*.5;cap.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,frame=cap.read()
        yield n,t,frame if ok else None

def frame_reference(frame, *, locate_display, scan_cards):
    from time import perf_counter
    reference = fixed_camera.FrameReference(frame)
    if locate_display:
        started = perf_counter()
        reference.display_roi = detect(frame)
        reference.detection_seconds = perf_counter() - started
    if scan_cards:
        started = perf_counter()
        reference.lines = ocr(frame)
        height, width = frame.shape[:2]
        reference.region = fixed_camera.card_region(reference.lines, width, height)
        reference.card_seconds = perf_counter() - started
    return reference


def inspect_video(cap, duration, roi, card_duration, inspect):
    frames = sampled_frames(cap, duration)
    if not fixed_camera.enabled() or (roi and not card_duration):
        yield from ordered_map(inspect, frames)
        return
    # 独立的身份扫描和综合分析均在前半段结束时停止编号 OCR。
    def locate(frame, timestamp):
        return frame_reference(frame, locate_display=not roi, scan_cards=timestamp < card_duration/2)
    yield from fixed_camera.inspect_pairs(frames, locate, inspect)


def sample_roi(frame, manual_roi, reference):
    if manual_roi:
        return manual_roi, False
    if reference is not None:
        box = reference.display_roi
        if frame is reference.frame:
            return box, False
        if (box and fixed_camera.stable_patch(crop(reference.frame, box), crop(frame, box))
                and fixed_camera.stable_patch(reference.frame, frame)):
            return box, True
    return detect(frame), False


def inspect_sample(item,roi,duration,mode='circle_absent',unload_roi=None,*,sartorius=False,maximum=None):
    from time import perf_counter
    n,t,frame=item[:3]
    if frame is None:return {'n':n,'timestamp':t,'missing':True}
    reference=item[3] if len(item)>3 else None
    started=perf_counter()
    card_lines = []
    if t < duration/2:
        card_lines = fixed_camera.card_lines(frame, reference, ocr) if reference else ocr(frame)
    card_seconds=perf_counter()-started
    is_anchor = reference is not None and frame is reference.frame
    if is_anchor:
        card_seconds += reference.card_seconds
    started=perf_counter()
    selected, reused = sample_roi(frame, roi, reference)
    def read_selected(box):
        if not box:
            return None, False
        patch = crop(frame, box)
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        if float(gray.mean()) > 25 and float(gray.std()) > 8:
            return read_display(patch, mode, sartorius=sartorius, maximum=maximum), True
        return {'lines':[], 'parsed':None, 'confidence':0, 'indicator':{'status':'unknown'}}, False
    display,readable=read_selected(selected)
    if reused and (not display['parsed'] or display['confidence']<.8 or display['indicator']['status']=='unknown'):
        checked=detect(frame)
        if checked!=selected:
            selected=checked
            display,readable=read_selected(selected)
    unloaded_hint=False
    if unload_roi and (not selected or (same_screen(selected,unload_roi) and not display['parsed'] and not display.get('zero_without_unit'))):
        # 短零值容易漏检。参考框只确认空载，不能提供正式示值或稳定证据。
        lines=ocr(crop(frame,unload_roi),auto_rotate=False)
        value,score=reading_from_lines(lines,max_overlap=.45)
        unloaded_hint=bool(value and score>=.9 and float(value[0])==0) or (not value and is_unitless_zero(lines))
    display_seconds = perf_counter()-started + (reference.detection_seconds if is_anchor else 0)
    return {'n':n,'timestamp':t,'missing':False,'card_lines':card_lines,'width':frame.shape[1],'roi':selected,'display':display,'readable':readable,'unloaded_hint':unloaded_hint,'timing':{'cards':card_seconds,'display':display_seconds}}

def reading_from_lines(lines, *, max_overlap=.15, prefer_display=False):
    """单位可能是独立OCR框：只合并同行、右侧且相邻的数值与单位。"""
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
            gap=ub[:,0].min()-x2
            # OCR 框的边缘可能略有重叠，单位仍须位于数字右侧。
            if -max_overlap*h<=gap<=h*5 and ub[:,0].mean()>x2 and abs(ub[:,1].mean()-y)<=h:
                units.append(unit)
        if len(units)==1:
            values.append(((line['text'].strip(),units[0]['text'].strip().lower()),min(line['confidence'],units[0]['confidence'])))
    if len(values)>1 and prefer_display:
        from backend.stability import number_line
        main=number_line(lines)
        if main:
            # 末位 1 可能成为独立的小框，不能和单位组成另一条称量。
            units=[line for line in lines if line['text'].strip().lower() in ('g','mg')]
            return reading_from_lines([main,*units],max_overlap=max_overlap)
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

def detector_path():
    configured = os.getenv('YOLO_ONNX_PATH')
    path = Path(configured) if configured else ROOT/'models'/'balance_display.onnx'
    return path.resolve() if path.is_file() else None

def detector_session():
    global _detector, _detector_path
    path = detector_path()
    if path is None:
        return None
    with _lock:
        if _detector is None or _detector_path != path:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            session = ort.InferenceSession(path.read_bytes(), sess_options=options, providers=['CPUExecutionProvider'])
            inputs = session.get_inputs()
            shape = inputs[0].shape if len(inputs) == 1 else ()
            if len(shape) != 4 or any(isinstance(d, int) and d != n for d,n in zip(shape,(1,3,640,640))) or inputs[0].type != 'tensor(float)':
                raise ValueError('模型输入需为 FP32 [1,3,640,640]')
            outputs = session.get_outputs()
            if not outputs or len(outputs[0].shape) != 3:
                raise ValueError('模型输出需为未执行 NMS 的 YOLOv5 检测张量')
            _detector, _detector_path = session, path
        return _detector

def detect(frame):
    """YOLOv5 原始输出 [1,N,5+nc]，取类别 0 的最佳框。"""
    session = detector_session()
    if session is None:
        return None
    size=640
    h,w=frame.shape[:2]
    ratio=min(size/w,size/h)
    rw,rh=max(1,round(w*ratio)),max(1,round(h*ratio))
    left,top=(size-rw)//2,(size-rh)//2
    canvas=np.full((size,size,3),114,dtype=np.uint8)
    canvas[top:top+rh,left:left+rw]=cv2.resize(frame,(rw,rh))
    tensor=canvas[:,:,::-1].transpose(2,0,1)[None].astype(np.float32)/255
    out=session.run(None,{session.get_inputs()[0].name:tensor})[0]
    if out.ndim!=3 or out.shape[0]!=1 or not out.shape[1] or out.shape[2]<6:
        raise ValueError('模型输出不兼容：需要 YOLOv5 [1,N,5+类别数]')
    rows=out[0]
    scores=rows[:,4]*rows[:,5]
    idx=int(np.argmax(np.where(np.isfinite(scores),scores,-np.inf)))
    # 本地 num 权重只标注数字，验收时须同时检查 OCR 单位和圆圈。
    number_box = session.get_modelmeta().custom_metadata_map.get('roi_kind') == 'number'
    if not np.isfinite(scores[idx]) or scores[idx] < (.25 if number_box else .5):
        return None
    x,y,bw,bh=rows[idx,:4]
    if not np.isfinite([x,y,bw,bh]).all() or min(bw,bh)<=0:
        return None
    pad_left,pad_right,pad_top,pad_bottom=(1.55*bh,2.45*bh,.55*bh,.9*bh) if number_box else (0,0,0,0)
    x1,y1=max(0,(x-bw/2-pad_left-left)/ratio),max(0,(y-bh/2-pad_top-top)/ratio)
    x2,y2=min(w,(x+bw/2+pad_right-left)/ratio),min(h,(y+bh/2+pad_bottom-top)/ratio)
    if x2<=x1 or y2<=y1:
        return None
    roi = [float(x1/w), float(y1/h), float(x2/w), float(y2/h)]
    if number_box:
        # 对边界小幅吸附，避免固定机位下检测框抖动改变 OCR 裁剪。
        for i, axis_length in enumerate((w,h,w,h)):
            aligned = round(roi[i]*20)/20
            if abs(aligned-roi[i])*axis_length*ratio <= .4*bh:
                roi[i] = aligned
    return roi

def crop(frame, roi):
    h,w=frame.shape[:2]
    x1,y1,x2,y2=roi
    return frame[int(y1*h):max(int(y1*h)+1,int(y2*h)),int(x1*w):max(int(x1*w)+1,int(x2*w))]

def same_screen(first, second):
    return (max(abs(first[i]-second[i]) for i in (1,3))<=.03
            and abs((first[0]+first[2])-(second[0]+second[2]))<=.2)

def unload_reference_roi(cap,duration):
    boxes=[]
    for fraction in (.05,.25,.45,.65,.85):
        cap.set(cv2.CAP_PROP_POS_MSEC,min(duration/3,120)*fraction*1000)
        ok,frame=cap.read()
        box=detect(frame) if ok else None
        if box:boxes.append(box)
    # 至少三帧支持近似相同的屏幕位置，再在检测空缺时补查。
    groups=[[box for box in boxes if same_screen(box,reference)] for reference in boxes]
    group=max(groups,key=len,default=[])
    if len(group)<3:return None
    roi=np.median(group,axis=0).tolist()
    roi[0]=min(box[0] for box in group)
    return roi

def preview_reading(path,timestamp,roi,mode='circle_absent',*,sartorius=False,maximum=None):
    import base64
    frame=frame_at(path,timestamp)
    roi=roi if roi is not None else detect(frame)
    if roi is None:
        raise ValueError('当前画面未定位到示值区域，请切换到清晰画面或手动框选')
    patch=crop(frame,roi)
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    readable=float(gray.mean())>25 and float(gray.std())>8
    result=read_display(patch,mode,sartorius=sartorius,maximum=maximum)
    lines=result['lines'];parsed=result['parsed'];confidence=result['confidence'];indicator=result['indicator']
    warnings=[]
    if not readable:warnings.append('画面偏暗或对比度不足，请选择清晰的显示画面')
    if mode=='circle_absent' and indicator['status']=='present':warnings.append('左上方圆圈仍在：当前只能试读数字，不可采集为稳定称量；需圆圈消失后连续稳定2秒')
    elif indicator['status']=='unknown':warnings.append(indicator['message'])
    if not parsed:warnings.append('未读到完整数字与g/mg单位，请确保选框包含全部数字、小数点和右侧单位')
    elif confidence<.8:warnings.append('识别可信度偏低，请调整选框或更换画面')
    if parsed and abs(float(parsed[0]))==0:warnings.append('当前为空载零值，建议选择放入砝码后的画面检查选框')
    ok,buf=cv2.imencode('.jpg',patch)
    return {'roi':roi,'lines':lines,'reading':{'value':parsed[0],'unit':parsed[1]} if parsed else None,'confidence':confidence,'warnings':warnings,'image':'data:image/jpeg;base64,'+base64.b64encode(buf.tobytes()).decode(),'readable':readable,'indicator':indicator,'unit_recovered':result['unit_recovered'],'eligible_for_stability_window':bool(parsed and confidence>=.8 and readable and indicator['status']==stable_indicator_status(mode)),'single_frame_is_measurement':False}

def progress(ident, **fields):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        r=get_record(con,ident)
        if r is None:return
        r.update(fields)
        save(con,r)

def analyze(ident):
    try:
        with connect() as con:
            r=get_record(con,ident)
            if r is None:return
            users=con.execute('SELECT code FROM users WHERE role="operator" AND active=1').fetchall()
            device_codes={}
            for row in con.execute('SELECT body FROM balances'):
                b=json.loads(row['body'])
                if b['active']:
                    device_codes[b['code']]=b['code'];device_codes[b['unique']]=b['code']
        from time import perf_counter
        started=perf_counter()
        mode=stability_mode(r['balance'])
        sartorius=supports_range_video(r['balance'])
        range_observer=RangeObserver() if sartorius else None
        stable_status=stable_indicator_status(mode)
        known={x['code'] for x in users}
        if r.get('speech',{}).get('status')=='completed' and r.get('identity_ocr',{}).get('status')=='completed':
            from backend.guided_weighing import weighing_windows, guided_candidates
            windows=weighing_windows(r)
            if windows:
                bundle=guided_candidates(r,DATA/'videos'/r['video'],windows,inspect_sample,progress)
                if r['balance'].get('dual'):
                    bundle['range_evidence']={'status':'unsupported'}
                finish_analysis(ident,bundle,known,device_codes)
                return
        result_key=video_key(r)
        bundle=disk_cache.get(result_key) if result_key else None
        if bundle is not None:
            if not bundle['card_observations'] and r.get('identity_ocr',{}).get('status')!='completed':
                from backend.identity import scan_record_cards
                scan_record_cards(ident)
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
        from decimal import Decimal
        zero_tolerance=unload_tolerance(r['balance'])
        from backend.identity import card_candidates,summarize,apply_identity_result
        card_observations=[];candidates=[];collector=StableCollector(zero_tolerance=zero_tolerance)
        last_unitless_zero=-2
        diagnostics={'sampled':0,'readable_frames':0,'parsed_frames':0,'unparsed_frames':0,'zero_frames':0,'busy_circle_frames':0,'indicator_unknown_frames':0,'samples':[],'stage_seconds':{'cards':0,'display':0}}
        known={x['code'] for x in users}
        try:
            from time import perf_counter
            unload_roi=unload_reference_roi(cap,duration) if mode=='unit_visible' and not r.get('roi') else None
            card_duration=0 if r.get('identity_ocr',{}).get('status')=='completed' else duration
            inspect=lambda item:inspect_sample(item,r.get('roi'),card_duration,mode,unload_roi,sartorius=sartorius,maximum=r['balance'].get('maximum'))
            for observation in inspect_video(cap,duration,r.get('roi'),card_duration,inspect):
                n=observation['n'];t=observation['timestamp']
                if observation['missing']:
                    collector.feed(t,None)
                    if range_observer:
                        range_observer.observe(t,{})
                    continue
                for key,value in observation['timing'].items():diagnostics['stage_seconds'][key]+=value
                if t<card_duration/2:
                    lines=observation['card_lines']
                    card_observations.append({'timestamp':t,'width':observation['width'],'lines':lines})
                roi=observation['roi']
                display=observation['display'] or {}
                if range_observer:
                    range_observer.observe(t,display)
                unitless_zero=observation['unloaded_hint'] or display.get('zero_without_unit',False)
                unloaded=unitless_zero and t-last_unitless_zero<=.8
                if unitless_zero:last_unitless_zero=t
                if not roi:
                    collector.feed(t,None,unloaded=unloaded)
                if roi:
                    display=observation['display'];readable=observation['readable']
                    lines=display['lines'];parsed=display['parsed'];confidence=display['confidence'];indicator=display['indicator']
                    diagnostics['sampled']+=1
                    diagnostics['readable_frames']+=int(readable)
                    diagnostics['parsed_frames' if parsed else 'unparsed_frames']+=1
                    diagnostics['busy_circle_frames']+=int(mode=='circle_absent' and indicator['status']=='present')
                    diagnostics['indicator_unknown_frames']+=int(indicator['status']=='unknown')
                    if parsed and abs(Decimal(parsed[0])/(1000 if parsed[1]=='mg' else 1))<=zero_tolerance:diagnostics['zero_frames']+=1
                    if n%20==0 and len(diagnostics['samples'])<30:
                        diagnostics['samples'].append({'timestamp':t,'texts':[x['text'] for x in lines],'parsed':parsed,'confidence':confidence,'indicator':indicator['status']})
                    # 单位未亮时，连续两帧精确零值只用于确认卸载，不可作为称量示值。
                    found=collector.feed(t,parsed,confidence,readable,instrument_stable=indicator['status']==stable_status,unloaded=unloaded)
                    if found:
                        found['id']=f'auto-{len(candidates)+1}'
                        found['source']=('单位可见' if mode=='unit_visible' else '圆圈消失')+'且OCR示值连续稳定2秒'
                        found['stability_evidence']={'mode':mode,'status':'verified','window_seconds':2,'window_start':round(t-2,3),'window_end':t,'indicator':stable_status}
                        found['roi']=roi
                        candidates.append(found)
                if n%10==0:
                    progress(ident,progress=min(97,round(100*t/duration)),stage='正在识别稳定示值' if roi else '当前画面未定位到示值区域，继续分析')
            diagnostics['performance']={'workers':WORKERS,'intra_threads':CPU_THREADS,'fixed_camera':fixed_camera.enabled(),'elapsed_seconds':round(perf_counter()-started,3),'ocr_cache':_ocr_cache.info(),'display_cache':_display_cache.info()}
        finally:
            cap.release()
        bundle={'candidates':candidates,'diagnostics':diagnostics,'card_observations':card_observations}
        if r['balance'].get('dual'):
            bundle['range_evidence']=range_observer.evidence() if range_observer else {'status':'unsupported'}
        if finish_analysis(ident,bundle,known,device_codes) and result_key:
            disk_cache.put(result_key,bundle)
    except Exception as exc:
        progress(ident,status='failed',stage='分析失败：'+str(exc),progress=0)

def finish_analysis(ident,bundle,known,device_codes):
    from backend.identity import card_candidates,summarize,apply_identity_result,settle_identity,cleanup_rejected_upload
    candidates=bundle['candidates'];diagnostics=bundle['diagnostics']
    card_hits=[];cards=[]
    for item in bundle['card_observations']:
        hits=card_candidates(item['lines'],item['timestamp'],item['width'],known,device_codes)
        card_hits.extend(hits)
        if hits:cards.append({'timestamp':item['timestamp'],'lines':item['lines']})
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        r=get_record(con,ident)
        if r is None:return False
        warnings=[]
        if not diagnostics['sampled']:warnings.append('未定位到示值区域，请框选完整显示区和单位后重新分析')
        elif diagnostics['parsed_frames']==0:warnings.append('没有读到包含单位的完整示值，可能是选框裁掉数字或g/mg单位，请先单帧试读')
        elif not candidates:warnings.append('读到了部分示值，但未找到符合稳定条件的称量，请检查反光、单位和空载回零过程')
        elif len(candidates)<sum(rule.get('repeats',3) for rule in r['balance']['rules']):warnings.append(f'仅找到{len(candidates)}个稳定候选，缺少的称量需结合原视频核对')
        elif len(candidates)>sum(rule.get('repeats',3) for rule in r['balance']['rules']):warnings.append(f'找到{len(candidates)}个稳定候选，多于规则要求，需核对称量分配后处理')
        r.update(status='confirming',progress=100,stage='分析完成' if candidates else '未提取到稳定称量，请检查选框与单位',stability_policy=stability_mode(r['balance'])+'_v1',ocr_diagnostics=diagnostics,ocr_warnings=warnings,cards=cards,candidates=candidates)
        if 'range_evidence' in bundle:
            r['range_evidence']=bundle['range_evidence']
        if bundle['card_observations'] or r.get('identity_ocr',{}).get('status')!='completed':
            apply_identity_result(r,{'status':'completed','progress':100,'message':'编号卡片识别完成','scan_start':0,'scan_end':r['duration']/2,'candidates':summarize(card_hits)},known,device_codes)
        if settle_identity(con,r):
            con.commit()
            cleanup_rejected_upload(ident)
            return False
        # 仅将可匹配到标称值附近的候选排列，超限仍保留；多余值必须人工分配。
        readings=[]; counts=[0]*len(r['balance']['rules'])
        outside_plan = []
        for c in candidates:
            val=grams(c['value'],c['unit'])
            distances=[abs(val-grams(rule['nominal'],'g'))/grams(rule['nominal'],'g') for rule in r['balance']['rules']]
            i=distances.index(min(distances))
            if min(distances) > .1:
                outside_plan.append(f"{c['value']} {c['unit']}")
                continue
            if counts[i] >= r['balance']['rules'][i].get('repeats',3):
                continue
            counts[i]+=1
            repeat=c['guided_slot'][1] if 'guided_slot' in c else counts[i]
            readings.append(dict(rule_index=i,repeat=repeat,candidate_id=c['id'],original=c.copy(),value=c['value'],unit=c['unit'],timestamp=c['timestamp'],stability_evidence=c.get('stability_evidence',{}),confirmed=False,evidence_confirmed=False,range_confirmed=not r['balance']['dual']))
        r['unmatched_mass_count'] = len(outside_plan)
        if outside_plan:
            masses = '、'.join(str(rule['nominal']) for rule in r['balance']['rules'])
            warnings.insert(0, f"有{len(outside_plan)}个稳定候选未匹配到方案的 {masses} g 砝码，"
                            f"例如 {outside_plan[0]}。请核对设备唯一号和关联方案后再分析。")
        r['readings']=readings
        from backend.speech_calls import associate_calls
        associate_calls(r)
        verification=auto_accept_readings(r)
        total=sum(rule.get('repeats',3) for rule in r['balance']['rules'])
        if candidates:r['stage']=f'分析完成，识别{len(candidates)}个候选，填入{len(readings)}/{total}项，自动采纳{verification["accepted"]}/{total}项'
        save(con,r); audit(con,None,'分析完成',ident,{'candidates':len(candidates),'automatic_verification':verification,'performance':diagnostics.get('performance')})
    return True
