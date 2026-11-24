"""识别数字左上方的空心忙碌圆圈；未知画面不能作为已稳定。"""
import math
import re
import cv2
import numpy as np

def number_line(lines):
    choices=[]
    for line in lines:
        if not re.fullmatch(r'[+-]?\d+(?:\.\d+)?',line['text'].strip()):continue
        box=np.array(line['box']);w=float(np.ptp(box[:,0]));h=float(np.ptp(box[:,1]))
        if w>h*1.5 and len(line['text'].strip())>=3:choices.append((w,line))
    choices.sort(key=lambda x:x[0],reverse=True)
    if not choices or (len(choices)>1 and choices[1][0]>.5*choices[0][0]):return None
    return choices[0][1]

def circle_indicator(image,lines,*,header_bottom=0):
    line=number_line(lines)
    if line is None:return {'status':'unknown','message':'未定位到主示值，无法判断稳定圆圈'}
    box=np.array(line['box']);h=float(np.ptp(box[:,1]));left=float(box[:,0].min());top=float(box[:,1].min())
    ih,iw=image.shape[:2]
    x1=max(0,int(left-h*1.15));x2=min(iw,int(left+h*.18))
    y1=max(header_bottom,int(top-h*.12));y2=min(ih,int(top+h*.65))
    # 必须留出足够空间观察圆圈，不能将“选框没包含符号”当作符号消失。
    if h<12 or left<h*.4 or x2-x1<h*.35 or y2-y1<h*.4:
        return {'status':'unknown','message':'选框未完整包含数字左上方稳定符号区域，请向左、向上扩大选框'}
    region=image[y1:y2,x1:x2]
    gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY)
    if gray.mean()<30:return {'status':'unknown','message':'稳定符号区域过暗或无法辨认'}
    _,mask=cv2.threshold(cv2.GaussianBlur(gray,(3,3),0),0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    contours,hierarchy=cv2.findContours(mask,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
    circles=[]
    if hierarchy is not None:
        hierarchy=hierarchy[0]
        for i,c in enumerate(contours):
            x,y,w,ch=cv2.boundingRect(c);area=cv2.contourArea(c);length=cv2.arcLength(c,True)
            child=hierarchy[i][2]
            if child<0 or length<=0 or not h*.06<=w<=h*.36 or not h*.06<=ch<=h*.36:continue
            if not .65<w/max(ch,1)<1.5 or 4*math.pi*area/(length*length)<.45:continue
            inner=cv2.contourArea(contours[child])
            if not .08<inner/max(area,1)<.85:continue
            circles.append([x1+x,y1+y,w,ch])
    return {'status':'present' if circles else 'absent','message':'圆圈仍在，仪器尚未稳定' if circles else '未检测到忙碌圆圈，仍需连续稳定2秒','region':[x1,y1,x2,y2],'circles':circles}
