"""提速前的串行CPU推理参考，仅供同帧对照，不操作业务数据库。"""
import threading
import cv2
import numpy as np
from backend.domain import parse_reading
_lock=threading.Lock()
_ocr=None

def ocr(image):
    global _ocr
    scale=1
    if image.shape[0]<160:
        scale=min(3,160/image.shape[0])
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
    image=cv2.copyMakeBorder(image,12,12,12,12,cv2.BORDER_REPLICATE)
    with _lock:
        if _ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            _ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=2)
        result, _ = _ocr(image)
    return [{'box':((np.array(x[0],dtype=float)-12)/scale).tolist(), 'text':x[1], 'confidence':float(x[2])} for x in (result or [])]

def read_display(image):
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
                    with _lock:result,_=_ocr(enlarged,use_det=False,use_cls=False,use_rec=True)
                    if result:
                        text=result[0][0].strip().lower();score=float(result[0][1])
                        if text in ('g','mg') and score>=.9:votes.append((text,score))
                if len(votes)==2 and votes[0][0]==votes[1][0]:
                    unit=votes[0][0];score=min(x[1] for x in votes)
                    lines.append({'box':[[x1,y1],[x2,y1],[x2,y2],[x1,y2]],'text':unit,'confidence':score,'source':'独立单位图像复读'})
                    parsed=(main['text'].strip(),unit);confidence=min(main['confidence'],score);unit_recovered=True
    indicator=circle_indicator(image,lines)
    return {'lines':lines,'parsed':parsed,'confidence':confidence,'indicator':indicator,'unit_recovered':unit_recovered}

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

def crop(frame, roi):
    h,w=frame.shape[:2]
    x1,y1,x2,y2=roi
    return frame[int(y1*h):max(int(y1*h)+1,int(y2*h)),int(x1*w):max(int(x1*w)+1,int(x2*w))]
