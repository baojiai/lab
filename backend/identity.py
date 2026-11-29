"""从前半段视频识别编号卡片。保留未登记编号；识别和资料匹配分别记录。"""
from collections import defaultdict
from datetime import datetime
import re
import unicodedata
import logging
import cv2
from backend.store import connect,get_record,save,audit,now,DATA,canonical_code

REJECTED_UPLOAD='拒绝身份不一致视频'
REJECTION_MESSAGE='视频中的操作人员与当前登录人员不一致。请由实际操作人员登录后重新上传。'


def identity_conflict(r, con):
    expected=canonical_code(r['operator'],con)
    observed=r.get('detected_operator')
    return r.get('identity_status')=='mismatch' or bool(observed and canonical_code(observed,con)!=expected)


def identity_eligible(r, con):
    return r.get('identity_status')=='verified' and bool(r.get('balance_verified')) and not identity_conflict(r,con)


def settle_identity(con,r,reviewed_by=None):
    if not r.get('identity_pending'):
        return False
    if identity_conflict(r,con):
        con.execute('DELETE FROM range_frames WHERE record_id=?',(r['id'],))
        con.execute('DELETE FROM records WHERE id=?',(r['id'],))
        con.execute('DELETE FROM audit WHERE target=?',(r['id'],))
        evidence={'detected_operator':r.get('detected_operator')}
        if reviewed_by:evidence['reviewed_by']=reviewed_by
        audit(con,{'code':r['operator']},REJECTED_UPLOAD,r['id'],evidence)
        return True
    if identity_eligible(r,con):
        r.pop('identity_pending')
        if r['status']=='identity_pending':r['status']='confirming'
        audit(con,{'code':r['operator']},'上传校验视频',r['id'],{'identity_verified':True})
    elif r['status']=='confirming':
        r['status']='identity_pending'
    return False


def cleanup_rejected_upload(ident):
    if not re.fullmatch(r'[0-9a-f]{16}',ident):return
    try:
        (DATA/'videos'/(ident+'.mp4')).unlink(missing_ok=True)
        for image in (DATA/'evidence').glob(ident+'-*.jpg'):
            image.unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).exception('拒绝上传后暂未清理原视频 %s',ident)

def card_candidates(lines,timestamp,width,people,devices):
    found=[]
    for line in lines:
        if line['confidence']<.85:continue
        text=unicodedata.normalize('NFKC',line['text']).upper().strip()
        # 保留字符原样，不用O/0、J/G替换猜测编号。
        explicit=None
        m=re.fullmatch(r'(PERSON|STAFF|人员编号|人员|检验员|检验人员)\s*[:：]?\s*([A-Z][A-Z0-9_-]{1,29})',text)
        if m:explicit='person';text=m[2]
        m=re.fullmatch(r'(BALANCE|天平编号|天平|设备编号)\s*[:：]?\s*([A-Z][A-Z0-9_-]{1,29})',text)
        if m:explicit='balance';text=m[2]
        registered=text in people or text in devices
        if registered:
            if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{1,29}',text):continue
        elif not re.fullmatch(r'[A-Z][A-Z0-9_-]{1,29}',text) or not re.search(r'\d{2}',text):continue
        box=line['box'];height=max(p[1] for p in box)-min(p[1] for p in box)
        # 卡片为大字；排除常驻屏幕的ID、型号、日期和细小机身序列号。
        if not explicit and height<width*.06:continue
        if text in people:kind='person'
        elif text in devices:kind='balance'
        elif explicit:kind=explicit
        elif re.match(r'^(JY|GY|LY|LE|OP|EMP|STAFF|PERSON)\d',text):kind='person'
        elif re.match(r'^(F|TP|DZTP|BAL|BALANCE|EQ|SB)\d',text):kind='balance'
        else:kind='unclassified'
        found.append({'code':text,'kind':kind,'timestamp':timestamp,'confidence':float(line['confidence']),'box':box,'text':line['text']})
    return found

def summarize(candidates):
    groups=defaultdict(list)
    for c in candidates:groups[(c['kind'],c['code'])].append(c)
    result=[]
    for (kind,code),rows in groups.items():
        times=sorted(set(x['timestamp'] for x in rows))
        result.append({'kind':kind,'code':code,'frames':len(times),'confirmed_by_frames':len(times)>=2,'timestamp':times[0],'last_timestamp':times[-1],'confidence':sum(x['confidence'] for x in rows)/len(rows),'evidence':max(rows,key=lambda x:x['confidence'])})
    return sorted(result,key=lambda x:(x['kind'],-x['frames'],x['timestamp']))

def apply_identity_result(r,result,people,devices):
    r['identity_ocr']=result
    options=result['candidates']
    expected=canonical_code(r['operator'])
    stable=lambda kind:[c for c in options if c['kind']==kind and (c['confirmed_by_frames'] or c.get('single_frame_verified'))]
    persons,balances=stable('person'),stable('balance')
    person=persons[0]['code'] if len(persons)==1 else None
    balance=balances[0]['code'] if len(balances)==1 else None
    r['detected_operator']=person;r['detected_balance']=balance
    warnings=[]
    authorized=(r.get('identity_confirmation') or {}).get('source')=='reviewer'
    if person:
        # 高置信度多帧结果可直接判断与登录编号一致与否；未登记编号仍保留。
        observed=canonical_code(person)
        r['identity_status']='verified' if observed==expected and observed in people else ('mismatch' if observed!=expected else 'unknown')
        if person not in people:warnings.append(f'识别到人员编号{person}，尚未在启用的检验人员资料中登记')
        if observed!=expected:warnings.append(f'视频人员编号{person}与当前登录人员编号{expected}不一致')
    else:
        if not authorized and r.get('identity_status')!='mismatch':r['identity_status']='unknown'
        warnings.append('未取得唯一的多帧人员卡片结果，请查看候选与证据')
    if balance:
        mapped=devices.get(balance)
        r['balance_verified']=mapped==r['balance']['code']
        if mapped is None:warnings.append(f'识别到天平编号{balance}，尚未在天平资料中登记')
        if not r['balance_verified']:warnings.append(f'视频天平编号{balance}与所选天平{r["balance"]["code"]}未匹配')
    else:
        if not authorized:r['balance_verified']=False
        warnings.append('未取得唯一的多帧天平卡片结果，请查看候选与证据')
    manual=r.get('identity_confirmation')
    if manual and ((person and person!=manual['person']) or (balance and balance!=manual['balance'])):
        warnings.append('本次卡片OCR与之前人工填写的编号不同，人工核对历史已保留，请依据原画面重新核实')
    r['identity_warnings']=warnings

def scan_record_cards(ident, *, early=False):
    from backend.vision import ocr, frame_reference
    from backend import fixed_camera
    from backend.inference_runtime import ordered_map
    try:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            r=get_record(con,ident)
            if r is None:return
            if r.get('identity_ocr',{}).get('status')!='running':
                r['identity_ocr']={'status':'running','progress':0,'message':'正在核验视频编号'}
                save(con,r)
            people={x['code'] for x in con.execute('SELECT code FROM users WHERE role="operator" AND active=1')}
            expected=canonical_code(r['operator'],con)
            import json
            devices={}
            for row in con.execute('SELECT body FROM balances'):
                b=json.loads(row['body'])
                if b['active']:
                    devices[b['code']]=b['code'];devices[b['unique']]=b['code']
        until=r['duration']/2
        cap=cv2.VideoCapture(str(DATA/'videos'/r['video']))
        candidates=[];samples=0;scan_end=until;single_frame_codes=set()
        try:
            def frames():
                for n in range(max(1,int(until*2))):
                    t=n*.5;cap.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,frame=cap.read()
                    yield n,t,frame if ok else None
            def inspect(item):
                n,t,frame=item[:3]
                if frame is None:return n,t,None,0
                lines=fixed_camera.card_lines(frame,item[3],ocr) if len(item)>3 else ocr(frame)
                return n,t,lines,frame.shape[1]
            if fixed_camera.enabled():
                def locate(frame,timestamp):
                    return frame_reference(frame, locate_display=False, scan_cards=True)
                observations=fixed_camera.inspect_pairs(frames(),locate,inspect)
            else:
                observations=ordered_map(inspect,frames())
            for n,t,lines,width in observations:
                if lines is None:continue
                samples+=1
                candidates.extend(card_candidates(lines,t,width,people,devices))
                if early:
                    persons={c['code'] for c in candidates if c['kind']=='person'}
                    balances={c['code'] for c in candidates if c['kind']=='balance'}
                    if (persons=={expected} and len(balances)==1
                            and devices.get(next(iter(balances)))==r['balance']['code']):
                        hits={(c['kind'],c['code']) for c in candidates if c['confidence']>=.9}
                        verified={('person',expected),('balance',next(iter(balances)))}
                        if verified<=hits:
                            single_frame_codes=verified
                            scan_end=t
                            break
                if n%10==0:
                    with connect() as con:
                        con.execute('BEGIN IMMEDIATE');current=get_record(con,ident)
                        current['identity_ocr'].update(progress=min(99,round(t/max(until,.1)*100)),message='正在扫描视频前半段编号卡片')
                        save(con,current)
        finally:cap.release()
        options=summarize(candidates)
        for candidate in options:
            if (candidate['kind'],candidate['code']) in single_frame_codes:
                candidate['single_frame_verified']=True
        result={'status':'completed','progress':100,'message':'编号卡片识别完成','scan_start':0,'scan_end':scan_end,'sampled_frames':samples,'candidates':options,'completed_at':now()}
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            if r is None:return
            apply_identity_result(r,result,people,devices)
            rejected=settle_identity(con,r)
            if not rejected:
                save(con,r)
                audit(con,None,'OCR识别编号卡片完成',ident,{'operator':r.get('detected_operator'),'balance':r.get('detected_balance'),'warnings':r['identity_warnings']})
        if rejected:cleanup_rejected_upload(ident)
    except Exception as e:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            if r is None:return
            r.setdefault('identity_ocr',{}).update(status='failed',message='编号识别失败：'+str(e));save(con,r)
