import base64
import hashlib
import io
import json
import os
import re
import secrets
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal
from fastapi import FastAPI, BackgroundTasks, Depends, HTTPException, Request, Response, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
import cv2
from backend.store import ROOT, DATA, connect, init, now, save, get_record, audit, password_hash, verify, canonical_code, public_user
from backend.domain import grams, unload_tolerance, assess, assessment_issues, reading_status, range_operation_confirmed, stability_mode
from backend.vision import analyze, frame_at, ocr, crop, preview_reading,read_display,detect,detector_session
from backend.range_video import supported as supports_range_video
from backend.stability_review import review_stability
from backend.shooting_date import camera_date, shooting_evidence, shooting_date
from backend.speech import available as speech_available, transcribe_record, subtitles
from backend.identity import (scan_record_cards, identity_conflict, identity_eligible, settle_identity,
                              cleanup_rejected_upload, REJECTED_UPLOAD, REJECTION_MESSAGE)
from backend.acceptance import auto_accept_readings
from backend.calibration import Rule, CalibrationPlan, validate_rules, configured, plans, load_plan, freeze_plan, attach_plan, require_configured
from backend.catalog import ensure_summary_template, install_catalog, template_by_id, require_group, assigned_group, ensure_default_template, DEFAULT_DAILY

@asynccontextmanager
async def lifespan(app):
    runtime_temp = DATA / 'tmp'
    runtime_temp.mkdir(exist_ok=True)
    for name in ('TMPDIR', 'TEMP', 'TMP'):
        os.environ[name] = str(runtime_temp)
    # Multipart uploads can spill to disk before the endpoint is invoked.
    tempfile.tempdir = str(runtime_temp)
    init()
    with connect() as con:
        rejected=con.execute('SELECT target FROM audit WHERE action=? AND NOT EXISTS (SELECT 1 FROM records WHERE id=audit.target)',(REJECTED_UPLOAD,)).fetchall()
    for row in rejected:cleanup_rejected_upload(row['target'])
    import threading
    from backend.backup import start_scheduler
    stop=threading.Event()
    worker=start_scheduler(stop) if os.getenv('BALANCE_DISABLE_SCHEDULER')!='1' else None
    try:yield
    finally:
        stop.set()
        if worker:worker.join(timeout=2)

app=FastAPI(title='天平校验系统',version='1.0.0',lifespan=lifespan,swagger_ui_parameters={'persistAuthorization':False})

@app.exception_handler(ValueError)
async def invalid_value(request, exc):
    return JSONResponse({'detail':str(exc)},status_code=400)

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    if request.url.path!='/api/register':return await request_validation_exception_handler(request,exc)
    error=exc.errors()[0];field=error['loc'][-1] if error['loc'] else ''
    if error['type']=='extra_forbidden':message='注册只能填写人员编号、姓名和密码，账号权限由系统分配'
    elif field=='code':message='人员编号需为2～30位字母、数字、下划线或短横线，并以字母或数字开头'
    elif field=='name':message='请填写1～40字的姓名'
    elif field in ('password','confirm_password'):message='密码和确认密码均需为10～128位'
    else:message=error['msg'].removeprefix('Value error, ')
    # 注册验证错误不回显请求体，避免把密码带入错误响应。
    return JSONResponse({'detail':message},status_code=422)

@app.middleware('http')
async def security_headers(request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
            return Response('禁止跨站操作',status_code=403)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['Cache-Control']='no-store' if request.url.path.startswith('/api') else 'no-cache'
    return response

def fail(message, code=400):
    raise HTTPException(code,message)

def current(request: Request):
    token=request.cookies.get('lab_session','')
    with connect() as con:
        u=con.execute('SELECT u.* FROM users u JOIN sessions s ON s.code=u.code WHERE s.token=? AND s.expires>? AND u.active=1',(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
    if not u: fail('登录已失效，请重新登录',401)
    return dict(u)

def roles(user, *allowed):
    if user['role'] not in allowed: fail('当前账号无此操作权限',403)

def record(con, ident, user):
    r=get_record(con,ident)
    if not r:
        rejection=con.execute('SELECT actor FROM audit WHERE target=? AND action=?',(ident,REJECTED_UPLOAD)).fetchone()
        if rejection and canonical_code(rejection['actor'],con)==user['code']:
            fail(REJECTION_MESSAGE,409)
        fail('记录不存在',404)
    if user['role']=='operator' and canonical_code(r['operator'],con)!=user['code']:
        fail('仅可访问本人上传的校验记录',403)
    return r

def editable(r,u,con,*,notes_only=False):
    roles(u,'operator')
    if canonical_code(r['operator'],con)!=u['code']: fail('只能修改本人上传的记录',403)
    if r['status']=='reviewed':fail('记录已复核确认，不能修改',409)
    if identity_conflict(r,con):fail(REJECTION_MESSAGE,409)
    if r['status']=='pending' and not notes_only: fail('已提交复核，仅可修改备注',409)
    if r['status'] not in ('confirming','returned','failed','pending','identity_pending'): fail('当前记录正在处理中，暂不可修改',409)
    if r.get('stability_review',{}).get('status')=='running':fail('正在复查稳定取点，请等待完成后修改',409)


def record_review_token(record):
    content=json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    return hashlib.sha256(content.encode('utf-8')).hexdigest()

def can_retry_video_analysis(r):
    return (r['status'] in ('confirming','returned','failed')
            and bool(r.get('analyzed_at')) and supports_range_video(r['balance'])
            and not any(row.get('confirmed') for row in r['readings'])
            and all(c.get('id','').startswith('auto-') for c in r['candidates'])
            and r.get('speech',{}).get('status')!='running')

class Login(BaseModel):
    code: str
    password: str

class Registration(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str=Field(pattern=r'^[A-Z0-9][A-Z0-9_-]{1,29}$')
    name:str=Field(min_length=1,max_length=40)
    password:str=Field(min_length=10,max_length=128)
    confirm_password:str=Field(min_length=10,max_length=128)

    @field_validator('code',mode='before')
    @classmethod
    def normalized_code(cls,value):
        import unicodedata
        return unicodedata.normalize('NFKC',value).strip().upper() if isinstance(value,str) else value

    @field_validator('name')
    @classmethod
    def trimmed_name(cls,value):
        value=value.strip()
        if not value:raise ValueError('姓名不能为空')
        return value

    @model_validator(mode='after')
    def passwords_match(self):
        if self.password!=self.confirm_password:raise ValueError('两次输入的密码不一致')
        return self

_registration_attempts={}

@app.post('/api/register',status_code=201)
def register(body:Registration,request:Request):
    address=request.client.host if request.client else ''
    times=[t for t in _registration_attempts.get(address,[]) if t>time.time()-600]
    if len(times)>=10:fail('注册尝试过多，请10分钟后重试',429)
    _registration_attempts[address]=times+[time.time()]
    with connect() as con:
        if con.execute('SELECT 1 FROM user_code_aliases WHERE old_code=?',(body.code,)).fetchone():fail('该人员编号为已更正的历史编号，不能重新使用',409)
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT 1 FROM users WHERE code=? COLLATE NOCASE',(body.code,)).fetchone():
            fail('该人员编号已注册，请直接登录；忘记密码或账号停用请联系管理员',409)
        con.execute('INSERT INTO users VALUES(?,?,?,?,?,?)',(body.code,body.name,'operator',1,password_hash(body.password),None))
        # 注册只开放检验人员角色，不接受客户端指定权限、签名或账号状态。
        audit(con,{'code':body.code},'新人注册检验账号',body.code,{'name':body.name,'role':'operator'})
    return {'code':body.code,'name':body.name,'role':'operator','message':'注册成功，请使用人员编号和密码登录'}

@app.get('/api/access-info')
def access_info():
    return {
        'mobile_url': os.getenv('BALANCE_MOBILE_URL', ''),
        'local_url': os.getenv('BALANCE_ACCESS_URL', ''),
    }

_attempts={}
@app.post('/api/login')
def login(body: Login, request: Request, response: Response):
    key=(request.client.host if request.client else '',body.code.strip().upper())
    times=[t for t in _attempts.get(key,[]) if t>time.time()-300]
    if len(times)>=10: fail('登录尝试过多，请5分钟后重试',429)
    with connect() as con:
        u=con.execute('SELECT * FROM users WHERE code=? COLLATE NOCASE',(body.code.strip(),)).fetchone()
        if not u or not u['active'] or not verify(body.password,u['password']):
            _attempts[key]=times+[time.time()]
            fail('账号或密码错误，或账号已停用',401)
        _attempts.pop(key,None)
        token=secrets.token_urlsafe(32)
        con.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['code'],time.time()+28800))
        audit(con,dict(u),'登录',u['code'])
    response.set_cookie('lab_session',token,httponly=True,samesite='strict',max_age=28800,secure=os.getenv('COOKIE_SECURE')=='1')
    return public_user(u)

@app.post('/api/logout')
def logout(request:Request,response:Response,u=Depends(current)):
    with connect() as con:
        con.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(request.cookies.get('lab_session','').encode()).hexdigest(),))
    response.delete_cookie('lab_session')
    return {'ok':True}

@app.get('/api/me')
def me(u=Depends(current)):
    return public_user(u)

class Password(BaseModel):
    old: str
    new: str=Field(min_length=10,max_length=128)

@app.post('/api/password')
def change_password(body:Password,u=Depends(current)):
    if not verify(body.old,u['password']): fail('原密码不正确')
    with connect() as con:
        con.execute('UPDATE users SET password=? WHERE code=?',(password_hash(body.new),u['code']))
        con.execute('DELETE FROM sessions WHERE code=?',(u['code'],))
        audit(con,u,'修改密码',u['code'])
    return {'ok':True}

class Balance(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    code:str=Field(pattern=r'^[A-Z0-9_-]{2,30}$')
    unique:str=Field(min_length=1,max_length=80)
    department:str=Field(min_length=1,max_length=120)
    brand:str=Field(default='',max_length=80)
    model:str=Field(default='',max_length=80)
    location:str=Field(default='',max_length=200)
    notes:str=Field(default='',max_length=500)
    plan_id:str=Field(default='',max_length=40)
    plan_version:int=Field(default=0,ge=0)
    maximum:str
    division:str
    dual:bool=False
    stability_indicator:Literal['circle_absent','unit_visible']='circle_absent'
    active:bool=True
    weight_group:str=''
    weight_group_version:int|None=Field(default=None,ge=0)
    correction:str='手动触发'
    rules:list[Rule]=Field(default_factory=list,max_length=3)

    @field_validator('code',mode='before')
    @classmethod
    def normalize_code(cls,value):
        return value.strip().upper() if isinstance(value,str) else value

    @field_validator('department','maximum','division','correction')
    @classmethod
    def required_text(cls,value):
        if not value: raise ValueError('请完整填写天平基本资料')
        return value

    @model_validator(mode='after')
    def equipment_details(self):
        if len(self.rules) not in (0,3):raise ValueError('校验方案必须包含三个标准砝码，或暂不配置')
        if not self.rules and (not self.brand.strip() or not self.model.strip()):
            raise ValueError('请填写天平品牌和型号')
        for label,value in (('最大量程',self.maximum),('分度值',self.division)):
            parts=value.split('/')
            if len(parts)!=(2 if self.dual else 1) or any(grams(p.strip(),'g')<=0 for p in parts):
                raise ValueError(label+'须为正数；双量程请按“第一量程 / 第二量程”填写')
        return self

@app.get('/api/balances')
def balances(u=Depends(current)):
    with connect() as con:
        return [json.loads(x['body']) for x in con.execute('SELECT body FROM balances ORDER BY code')]

@app.post('/api/device-preview')
async def device_preview(file:UploadFile=File(...),timestamp:float=Form(0),u=Depends(current)):
    roles(u,'operator')
    import numpy as np
    from backend.identity import card_candidates
    content=await file.read(2*1024*1024+1)
    if len(content)>2*1024*1024:fail('卡片预览图片不能超过2MB')
    frame=cv2.imdecode(np.frombuffer(content,dtype=np.uint8),cv2.IMREAD_COLOR)
    if frame is None or max(frame.shape[:2])>4096:fail('无法读取卡片画面，请手动选择天平')
    with connect() as con:
        people={row['code'] for row in con.execute('SELECT code FROM users WHERE active=1')}
        devices={}
        for row in con.execute('SELECT body FROM balances'):
            b=json.loads(row['body'])
            if b['active']:devices.update({b['code']:b['code'],b['unique']:b['code']})
    candidates=card_candidates(ocr(frame),timestamp,frame.shape[1],people,devices)
    return {'codes':sorted({devices.get(c['code'],c['code']) for c in candidates if c['kind']=='balance'})}

def validate_balance_rules(body):
    if body.rules:
        validate_rules(body.rules)
        if not body.weight_group:fail('校验方案需要指定整盒砝码组')

@app.get('/api/calibration-plans')
def list_calibration_plans(u=Depends(current)):
    with connect() as con:result=plans(con)
    return [p for p in result if p['active'] or u['role']!='operator']

@app.put('/api/calibration-plans/{code}')
def save_calibration_plan(code:str,body:CalibrationPlan,u=Depends(current)):
    roles(u,'admin','reviewer')
    if not re.fullmatch(r'[A-Za-z0-9_-]{2,40}',code):fail('方案编号须为2～40位字母、数字、下划线或短横线')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        group=require_group(con,body.weight_group,[rule.model_dump() for rule in body.rules],fail)
        old=next((p for p in plans(con) if p['code']==code),{})
        out=dict(body.model_dump(),version=old.get('version',0)+1,weight_group_version=group['version'])
        con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('plan:'+code,json.dumps(out,ensure_ascii=False)))
        audit(con,u,'发布校验方案',code,{'before':old,'after':out})
    return dict(out,code=code)

class PlanAssignment(BaseModel):
    plan_id:str=Field(min_length=2,max_length=40)

@app.put('/api/balances/{code}/plan')
def assign_calibration_plan(code:str,body:PlanAssignment,u=Depends(current)):
    roles(u,'admin','reviewer')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT body FROM balances WHERE code=?',(code,)).fetchone()
        if not row:fail('天平不存在',404)
        before=json.loads(row['body']);plan=load_plan(con,body.plan_id,fail)
        group=require_group(con,plan['weight_group'],plan['rules'],fail)
        if plan.get('weight_group_version') is None:plan=dict(plan,weight_group_version=group['version'])
        out=attach_plan(before,plan,fail)
        assigned_group(con,out,fail)
        freeze_plan(con,plan)
        con.execute('UPDATE balances SET body=? WHERE code=?',(json.dumps(out,ensure_ascii=False),code))
        audit(con,u,'关联天平校验方案',code,{'before':before,'after':out})
    return out

@app.post('/api/balances',status_code=201)
def balance_create(body:Balance,u=Depends(current)):
    roles(u,'operator','admin','reviewer')
    validate_balance_rules(body)
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        if body.plan_id:
            plan=load_plan(con,body.plan_id,fail)
            group=require_group(con,plan['weight_group'],plan['rules'],fail)
            if plan.get('weight_group_version') is None:plan=dict(plan,weight_group_version=group['version'])
            body=Balance(**attach_plan(body.model_dump(),plan,fail))
            assigned_group(con,body.model_dump(),fail)
            freeze_plan(con,plan)
        elif body.rules:
            group=require_group(con,body.weight_group,[rule.model_dump() for rule in body.rules],fail)
            body=body.model_copy(update={'weight_group_version':group['version']})
        inserted=con.execute('INSERT INTO balances VALUES(?,?) ON CONFLICT(code) DO NOTHING',(body.code,body.model_dump_json()))
        if not inserted.rowcount: fail('该天平编号已录入，请使用已有天平；如需修改资料请联系管理员或复核人员',409)
        audit(con,u,'录入新天平',body.code,body.model_dump())
    return body

@app.put('/api/balances/{code}')
def balance_save(code:str,body:Balance,u=Depends(current)):
    roles(u,'admin','reviewer')
    if code!=body.code: fail('编号不一致')
    validate_balance_rules(body)
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT body FROM balances WHERE code=?',(code,)).fetchone()
        old=json.loads(row['body']) if row else None
        if not old:fail('天平不存在',404)
        if old['dual']!=body.dual:
            body=Balance(**dict(body.model_dump(),rules=[],weight_group='',weight_group_version=None,plan_id='',plan_version=0))
        elif old.get('plan_id'):
            frozen={key:old.get(key) for key in ('plan_id','plan_version','rules','weight_group','weight_group_version','stability_indicator')}
            frozen['stability_indicator']=frozen['stability_indicator'] or 'circle_absent'
            body=Balance(**(body.model_dump()|frozen))
        elif body.plan_id:
            fail('请通过关联校验方案更新天平方案',409)
        elif body.rules and body.active:
            group=require_group(con,body.weight_group,[rule.model_dump() for rule in body.rules],fail)
            body=body.model_copy(update={'weight_group_version':group['version']})
        con.execute('INSERT OR REPLACE INTO balances VALUES(?,?)',(code,body.model_dump_json()))
        audit(con,u,'维护天平基本资料',code,body.model_dump())
    return body

@app.get('/api/users')
def users(u=Depends(current)):
    roles(u,'admin','reviewer')
    with connect() as con:
        return [dict(x) for x in con.execute('SELECT code,name,role,active,signature IS NOT NULL AS has_signature FROM users')]

class UserInput(BaseModel):
    code:str=Field(pattern=r'^[A-Za-z0-9_-]{2,30}$')
    name:str=Field(min_length=1,max_length=40)
    role:Literal['operator','reviewer','admin']
    active:bool=True
    password:str|None=Field(default=None,min_length=10,max_length=128)

class NewUser(UserInput):
    password:str=Field(min_length=10,max_length=128)

@app.post('/api/users',status_code=201)
def create_user(body:NewUser,u=Depends(current)):
    roles(u,'admin')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT 1 FROM user_code_aliases WHERE old_code=?',(body.code,)).fetchone():
            fail('该人员编号为已更正的历史编号，不能重新使用',409)
        if con.execute('SELECT 1 FROM users WHERE code=? COLLATE NOCASE',(body.code,)).fetchone():
            fail('该人员编号已存在，大小写不同仍视为同一编号',409)
        con.execute('INSERT INTO users VALUES(?,?,?,?,?,?)',(
            body.code,body.name,body.role,int(body.active),password_hash(body.password),None))
        audit(con,u,'维护人员',body.code,{'role':body.role,'active':body.active})
    return {'ok':True}

@app.patch('/api/users/{code}')
def update_user(code:str,body:UserInput,u=Depends(current)):
    roles(u,'admin')
    if code!=body.code: fail('账号不一致')
    if code==u['code'] and (not body.active or body.role!='admin'): fail('不能停用或降低自身管理员权限')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        old=con.execute('SELECT password FROM users WHERE code=?',(code,)).fetchone()
        if not old: fail('人员账号不存在',404)
        password=password_hash(body.password) if body.password else old['password']
        con.execute('UPDATE users SET name=?,role=?,active=?,password=? WHERE code=?',(
            body.name,body.role,int(body.active),password,code))
        con.execute('DELETE FROM sessions WHERE code=?',(code,))
        audit(con,u,'维护人员',code,{'role':body.role,'active':body.active})
    return {'ok':True}

@app.post('/api/users/{code}/signature')
async def signature(code:str,file:UploadFile=File(...),u=Depends(current)):
    roles(u,'admin')
    content=await file.read(2*1024*1024+1)
    if len(content)>2*1024*1024: fail('签名图片不能超过2MB')
    from PIL import Image
    try:
        im=Image.open(io.BytesIO(content)); im.load()
        if im.width*im.height>4000000: fail('签名尺寸过大')
        im.thumbnail((800,300))
        name=secrets.token_hex(16)+'.png'
        im.convert('RGBA').save(DATA/'signatures'/name)
    except (OSError,ValueError): fail('请选择有效的PNG或JPEG签名图片')
    with connect() as con:
        target=con.execute('SELECT role FROM users WHERE code=?',(code,)).fetchone()
        if not target or target['role']!='reviewer': fail('只能为复核人员绑定签名')
        con.execute('UPDATE users SET signature=? WHERE code=?',(name,code))
        audit(con,u,'绑定电子签名',code)
    return {'ok':True}

@app.get('/api/signature-preview')
def signature_preview(u=Depends(current)):
    roles(u,'reviewer')
    if not u['signature']: fail('尚未绑定电子签名',404)
    return FileResponse(DATA/'signatures'/u['signature'])

RECORD_ANALYSIS_TASKS = ('speech', 'identity_ocr', 'stability_review')
RECORD_ANALYSIS_SQL = '(' + ' OR '.join([
    "json_extract(body,'$.status')='analyzing'",
    *(f"COALESCE(json_extract(body,'$.{task}.status'),'')='running'" for task in RECORD_ANALYSIS_TASKS),
]) + ')'

@app.get('/api/records')
def records(balance:str='',operator:str='',start:str='',end:str='',status:str='',conclusion:str='',paginated:bool=False,summary:bool=False,attention:bool=False,limit:int=Query(default=50,ge=1,le=200),offset:int=Query(default=0,ge=0),u=Depends(current)):
    from backend.record_time import sqlite_calibration_time
    video_time="video_time(json_extract(body,'$.captured_at'),json_extract(body,'$.speech.candidates'),json_extract(body,'$.date_evidence'))"
    clauses=[];values=[]
    for field,value in (('balance.code',balance),('status',status),('conclusion',conclusion)):
        if value:clauses.append(f"json_extract(body,'$.{field}')=?");values.append(value)
    if u['role']=='operator':
        codes=[u['code']]+public_user(u)['previous_codes']
        clauses.append("json_extract(body,'$.operator') IN ("+','.join('?' for _ in codes)+')');values.extend(codes)
    if operator:
        clauses.append("instr(lower(json_extract(body,'$.operator')||json_extract(body,'$.operator_name')||COALESCE((SELECT code FROM user_code_aliases WHERE old_code=json_extract(body,'$.operator')),'')),lower(?))>0");values.append(operator)
    if start:clauses.append(f"substr({video_time},1,10)>=?");values.append(start)
    if end:clauses.append(f"substr({video_time},1,10)<=?");values.append(end)
    if attention:clauses.append("json_extract(body,'$.conclusion')<>'校验有效'")
    if conclusion or attention:clauses.append('NOT '+RECORD_ANALYSIS_SQL)
    where=' WHERE '+' AND '.join(clauses) if clauses else ''
    expression="json_remove(body,'$.speech','$.ocr_diagnostics','$.candidates','$.cards','$.analysis_history','$.stability_history','$.identity_ocr_history')" if summary or paginated else 'body'
    with connect() as con:
        con.create_function('video_time',3,sqlite_calibration_time,deterministic=True)
        from backend.numbering import record_number
        total=con.execute('SELECT COUNT(*) FROM records'+where,values).fetchone()[0] if paginated else None
        query=(
            f'SELECT {expression} AS body,{video_time} AS calibration_time,'
            f'{RECORD_ANALYSIS_SQL} AS analysis_pending,'
            '(SELECT sequence FROM record_numbers WHERE record_id=records.id) AS number FROM records'
            + where
            + " ORDER BY julianday(json_extract(body,'$.imported_at')) DESC,"
              " replace(calibration_time,' ','T') DESC, number DESC, records.id DESC"
        )
        rows=[]
        for row in con.execute(query+(' LIMIT ? OFFSET ?' if paginated else ''),values+([limit,offset] if paginated else [])):
            item=json.loads(row['body'])
            number=None if item.get('identity_pending') else (f'JL-{row["number"]:06d}' if row['number'] is not None else record_number(con,item['id']))
            rows.append(item|{'calibration_time':row['calibration_time'],'record_no':number,
                              'analysis_pending':bool(row['analysis_pending'])})
        aliases=dict(con.execute('SELECT old_code,code FROM user_code_aliases').fetchall())
        for r in rows:r['operator_current_code']=aliases.get(r['operator'],r['operator'])
    return {'items':rows,'total':total,'limit':limit,'offset':offset} if paginated else rows

@app.get('/api/records/{ident}')
def detail(ident:str,u=Depends(current)):
    with connect() as con:
        r=record(con,ident,u)
        r['review_token']=record_review_token(r)
        from backend.numbering import record_number
        r['record_no']=None if r.get('identity_pending') else record_number(con,ident)
        conflict=identity_conflict(r,con)
        r['identity_review_required']=not conflict and not identity_eligible(r,con)
        if conflict:r['identity_status']='mismatch'
        from backend.record_time import time_fields
        r.update(time_fields(r))
        r['shooting_date_evidence'] = shooting_evidence(r)
        r['audit']=[dict(x) for x in con.execute('SELECT * FROM audit WHERE target=? ORDER BY id',(ident,))]
        r['analysis_pending'] = r['status']=='analyzing' or any(
            r.get(task,{}).get('status')=='running' for task in RECORD_ANALYSIS_TASKS)
        r['assessment_issues']=[] if r['analysis_pending'] else assessment_issues(r)
        r['reading_statuses']=[reading_status(r,i,j) for i,rule in enumerate(r['balance']['rules']) for j in range(1,rule.get('repeats',3)+1)]
        r['range_confirmed'] = range_operation_confirmed(r)
        r['can_retry_video_analysis'] = bool(can_retry_video_analysis(r))
        r['operator_current_code']=canonical_code(r['operator'],con)
    return r

def upload_configuration(con,code,auto_analyze):
    row=con.execute('SELECT body FROM balances WHERE code=?',(code,)).fetchone()
    if not row:fail('天平不存在')
    balance=json.loads(row['body'])
    if not balance['active']:fail('天平已停用')
    if auto_analyze:require_configured(balance,fail)
    if balance.get('plan_id'):load_plan(con,balance['plan_id'],fail)
    group=assigned_group(con,balance,fail) if configured(balance) else None
    if group:balance['weight_group_version']=group['version']
    return balance,group


@app.post('/api/records')
async def upload(tasks:BackgroundTasks,balance:str=Form(...),captured_at:str=Form(''),date_reason:str=Form(''),auto_analyze:bool=Form(True),template_id:str=Form(''),file:UploadFile=File(...),u=Depends(current)):
    roles(u,'operator')
    if not file.filename.lower().endswith('.mp4'): fail('仅支持 MP4 视频')
    if captured_at:
        try: datetime.fromisoformat(captured_at)
        except ValueError: fail('拍摄日期格式错误')
    with connect() as con:upload_configuration(con,balance,auto_analyze)
    ident=secrets.token_hex(8); name=ident+'.mp4'; path=DATA/'videos'/name
    sha=hashlib.sha256(); size=0
    try:
        with path.open('wb') as out:
            while chunk:=await file.read(1024*1024):
                size+=len(chunk)
                if size>2*1024**3: fail('视频不能超过2GB',413)
                sha.update(chunk); out.write(chunk)
        cap=cv2.VideoCapture(str(path))
        fps=cap.get(cv2.CAP_PROP_FPS); count=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        ok,_=cap.read(); cap.release()
        if not ok or fps<=0 or count/fps>7200: fail('无法读取视频，请转换为H.264 MP4，且时长不超过2小时')
    except Exception:
        path.unlink(missing_ok=True)
        raise
    r=dict(id=ident,video=name,filename=file.filename,size=size,sha256=sha.hexdigest(),duration=count/fps,captured_at=captured_at,date_reason=date_reason,imported_at=now(),operator=u['code'],operator_name=u['name'],status='identity_pending',stage='临时视频，待核对人员与天平编号',progress=0,roi=None,identity_status='unknown',identity_pending=True,balance_verified=False,readings=[],candidates=[],cards=[],notes='无',checks={'clean':False,'level':False,'internal':'未确认'},review=None)
    r['shooting_date_evidence'] = camera_date(path)
    jobs=[]
    if auto_analyze:
        r['identity_ocr']={'status':'running','progress':0,'message':'核对视频中的人员与天平编号','started_at':now()}
        if yolo_available():
            r.update(status='analyzing',stage='等待自动识别编号与称量',analyzed_at=now())
        else:
            r['stage']='自动定位不可用，请在汇总中框选显示区补做称量识别'
            r['ocr_warnings']=[r['stage']]
        if speech_available():
            r['speech']={'status':'running','progress':0,'message':'等待自动识别语音','started_at':now()}
            jobs.append(transcribe_record)
        else:
            r['speech']={'status':'failed','progress':0,'message':'语音模型不可用，可在汇总中补录日期'}
        tasks_order = [*jobs, scan_record_cards]
        if r['status']=='analyzing':tasks_order.append(analyze)
        jobs=tasks_order
    try:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            b,group=upload_configuration(con,balance,auto_analyze)
            template=template_by_id(con,template_id,'daily',fail) if template_id else ensure_default_template(con)
            r.update(balance=b,weight_group_snapshot=group,template=template,date_confirmed=bool(captured_at))
            save(con,r)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    for job in jobs:
        if job is scan_record_cards:
            tasks.add_task(job,ident,early=True)
        else:
            tasks.add_task(job,ident)
    return r

class AnalyzeInput(BaseModel):
    roi:list[float]|None=None
    refresh_balance:bool=False
    retry:bool=False

def validate_roi(roi):
    if roi is not None and (len(roi)!=4 or not all(0<=v<=1 for v in roi) or not roi[0]<roi[2] or not roi[1]<roi[3]):fail('显示区域坐标无效')

def current_balance_for_analysis(con,r):
    if r['readings']:fail('已有填入的示值，不能在此记录更新天平资料',409)
    saved=con.execute('SELECT body FROM balances WHERE code=?',(r['balance']['code'],)).fetchone()
    if not saved:fail('当前天平资料已不存在，请先核对天平清单',409)
    balance=json.loads(saved['body'])
    if not balance['active']:fail('当前天平已停用，请先核对天平清单',409)
    if configured(balance):balance['weight_group_version']=assigned_group(con,balance,fail)['version']
    return balance

class PreviewInput(BaseModel):
    roi:list[float]|None=Field(min_length=4,max_length=4)
    timestamp:float=Field(ge=0)
    refresh_balance:bool=False

@app.post('/api/records/{ident}/ocr-preview')
def ocr_preview(ident:str,body:PreviewInput,u=Depends(current)):
    validate_roi(body.roi)
    with connect() as con:
        r=record(con,ident,u)
        if body.refresh_balance:
            editable(r,u,con)
            r['balance']=current_balance_for_analysis(con,r)
    if body.timestamp>=r['duration']:fail('时间超出视频范围')
    if body.roi is None and not yolo_available():fail('自动定位不可用，请手动框选',503)
    return preview_reading(DATA/'videos'/r['video'],body.timestamp,body.roi,stability_mode(r['balance']),
                           sartorius=supports_range_video(r['balance']),maximum=r['balance'].get('maximum'))

@app.post('/api/records/{ident}/analyze')
def start_analysis(ident:str,body:AnalyzeInput,tasks:BackgroundTasks,u=Depends(current)):
    validate_roi(body.roi)
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u); editable(r,u,con)
        if body.roi is None and not yolo_available():fail('自动定位不可用，请手动框选',503)
        if r.get('identity_ocr',{}).get('status')=='running':fail('编号卡片仍在识别，请等待完成后开始示值分析')
        if body.retry:
            if not can_retry_video_analysis(r) or body.refresh_balance or body.roi!=r.get('roi'):
                fail('只能用原显示区域重新识别尚未确认的称量',409)
        elif r['readings']:
            fail('已有分析结果，请新建记录以保留原始识别值',409)
        updated_balance=current_balance_for_analysis(con,r) if body.refresh_balance or not configured(r['balance']) else r['balance']
        require_configured(updated_balance,fail)
        if r.get('analyzed_at'):
            r.setdefault('analysis_history',[]).append({k:r.get(k) for k in ('analyzed_at','balance','roi','cards','candidates','readings','ocr_diagnostics','ocr_warnings','stage','stability_policy','range_evidence')})
        if updated_balance!=r['balance']:
            audit(con,u,'重新分析时更新天平资料',ident,{'before':r['balance'],'after':updated_balance})
            if updated_balance.get('dual') and updated_balance.get('rules') != r['balance'].get('rules'):
                r['range_confirmed'] = False
            r['balance']=updated_balance
            r['weight_group_snapshot']=assigned_group(con,updated_balance,fail)
        r.update(status='analyzing',roi=body.roi,progress=0,stage='等待识别',analyzed_at=now())
        save(con,r); audit(con,u,'开始分析',ident,body.model_dump())
    tasks.add_task(analyze,ident)
    return {'ok':True}

@app.get('/api/records/{ident}/video')
def video(ident:str,u=Depends(current)):
    with connect() as con: r=record(con,ident,u)
    return FileResponse(DATA/'videos'/r['video'],media_type='video/mp4')

@app.get('/api/records/{ident}/frame')
def frame(ident:str,t:float=0,u=Depends(current)):
    with connect() as con: r=record(con,ident,u)
    if not 0<=t<r['duration']: fail('时间超出视频范围')
    image=frame_at(DATA/'videos'/r['video'],t)
    ok,buf=cv2.imencode('.jpg',image)
    return Response(buf.tobytes(),media_type='image/jpeg')

class IdentityInput(BaseModel):
    timestamp:float=Field(ge=0)
    reason:str=Field(min_length=3,max_length=500)
    person:str
    balance:str

@app.post('/api/records/{ident}/identity')
def identity(ident:str,body:IdentityInput,u=Depends(current)):
    roles(u,'reviewer')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u)
        if r['status'] not in ('confirming','identity_pending','failed','returned'): fail('当前记录状态不可核对身份',409)
        if identity_conflict(r,con): fail(REJECTION_MESSAGE,409)
        if r.get('identity_ocr',{}).get('status')=='running':fail('编号卡片仍在识别，请等待完成后核对')
        if body.timestamp>=r['duration']/2: fail('请定位视频前半段的编号卡片')
        frame_at(DATA/'videos'/r['video'],body.timestamp)
        person=canonical_code(body.person.strip().upper(),con)
        if not con.execute('SELECT 1 FROM users WHERE code=? AND role="operator" AND active=1',(person,)).fetchone(): fail('人员编号不存在或已停用')
        if body.balance!=r['balance']['code']: fail('视频天平编号与上传时所选不一致，请重新上传到正确天平')
        if r.get('detected_balance') and r['detected_balance'] not in (r['balance']['code'],r['balance']['unique']):
            fail('视频天平编号与上传时所选不一致，请重新上传到正确天平',409)
        old={'identity_status':r['identity_status'],'detected_operator':r.get('detected_operator')}
        if person!=canonical_code(r['operator'],con):
            r.update(identity_status='mismatch',detected_operator=person)
            if not settle_identity(con,r,u['code']):
                save(con,r); audit(con,u,REJECTED_UPLOAD,ident,{'detected_operator':person})
                return {'rejected':True,'message':REJECTION_MESSAGE}
        else:
            confirmation=dict(body.model_dump(),person=person,source='reviewer',by=u['code'],at=now())
            r.update(identity_status='verified',balance_verified=True,identity_confirmation=confirmation)
            settle_identity(con,r)
            save(con,r); audit(con,u,'依据视频核对编号',ident,{'before':old,'after':confirmation})
            return r
    cleanup_rejected_upload(ident)
    return {'rejected':True,'message':REJECTION_MESSAGE}

@app.post('/api/records/{ident}/identity-ocr')
def start_identity_ocr(ident:str,tasks:BackgroundTasks,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=record(con,ident,u);editable(r,u,con)
        if r.get('identity_ocr',{}).get('status')=='running':fail('编号卡片正在识别，请等待完成',409)
        if r.get('identity_ocr'):r.setdefault('identity_ocr_history',[]).append(r['identity_ocr'])
        r['identity_ocr']={'status':'running','progress':0,'message':'准备扫描视频前半段的人员与天平卡片','started_at':now()}
        save(con,r);audit(con,u,'开始OCR识别编号卡片',ident)
    tasks.add_task(scan_record_cards,ident)
    return {'ok':True}

class ReadingInput(BaseModel):
    rule_index:int=Field(ge=0,le=2)
    repeat:int=Field(ge=1,le=10)
    candidate_id:str
    value:str
    unit:Literal['g','mg']
    evidence_confirmed:bool
    range_confirmed:bool|None=None
    confirm_unload:bool=False
    reason:str=Field(min_length=3,max_length=500)

def read_evidence_frame(record, timestamp, roi):
    frame = frame_at(DATA/'videos'/record['video'], timestamp)
    box = roi or record.get('roi') or (detect(frame) if record.get('analyzed_at') and yolo_available() else None)
    patch = crop(frame, box) if box else frame
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    readable = gray.size and gray.mean() > 25 and gray.std() > 8
    balance = record['balance']
    result = read_display(patch, stability_mode(balance), sartorius=supports_range_video(balance),
                          maximum=balance.get('maximum'))
    return dict(result, readable=bool(readable))


def verify_neighbour_unloads(record, timestamp, neighbours, roi):
    previous = max((x['timestamp'] for x in neighbours if x['timestamp'] < timestamp), default=None)
    following = min((x['timestamp'] for x in neighbours if x['timestamp'] > timestamp), default=None)
    for left, right in ((previous, timestamp), (timestamp, following)):
        if left is None or right is None:
            continue
        tolerance = unload_tolerance(record['balance'])
        unitless_steps = set()
        samples = range(1, max(1, int((right-left-2)*2)))
        # The unloaded interval usually lies between the two stable plateaus.
        for step in sorted(samples, key=lambda n: abs(n - (right-left-2))):
            observed = read_evidence_frame(record, left + step*.5, roi)
            if not observed.get('readable', True):
                continue
            if observed.get('zero_without_unit'):
                if step-1 in unitless_steps or step+1 in unitless_steps:
                    break
                unitless_steps.add(step)
            parsed = observed.get('parsed')
            if parsed and observed.get('confidence', 0) >= .8 and abs(grams(*parsed)) <= tolerance:
                break
        else:
            fail('相邻称量之间未找到清晰的卸载回零证据，不能把同一次称量拆为多次')


class RoiReadingInput(BaseModel):
    roi: list[float] = Field(min_length=4, max_length=4)
    timestamp: float = Field(ge=0, allow_inf_nan=False)
    rule_index: int = Field(ge=0, le=2)
    value: str
    unit: Literal['g', 'mg']
    confirm_unload: bool = False
    review_token: str = Field(pattern=r'^[0-9a-f]{64}$')


@app.post('/api/records/{ident}/roi-reading')
def insert_roi_reading(ident: str, body: RoiReadingInput, u=Depends(current)):
    validate_roi(body.roi)
    with connect() as con:
        r = record(con, ident, u)
        editable(r, u, con)
    if record_review_token(r) != body.review_token:
        fail('记录已更新，请刷新后重新试读', 409)
    require_configured(r['balance'], fail)
    if body.timestamp >= r['duration']:
        fail('时间超出视频范围')
    val = grams(body.value, body.unit)
    if abs(val) <= unload_tolerance(r['balance']):
        fail('空载示值不能作为称量结果')
    rows = r['readings']
    if any(abs(x['timestamp'] - body.timestamp) < 2 for x in rows):
        fail('所选时间已存在称量记录或离已有记录不足2秒', 409)
    group = [x for x in rows if x['rule_index'] == body.rule_index]
    rule = r['balance']['rules'][body.rule_index]
    if len(group) >= rule.get('repeats', 3):
        fail('该砝码组已满，请核对已有记录', 409)
    observed = read_evidence_frame(r, body.timestamp, body.roi)
    parsed = observed.get('parsed')
    if not body.confirm_unload:
        verify_neighbour_unloads(r, body.timestamp, rows, body.roi)
    candidate = dict(id=secrets.token_hex(8), timestamp=body.timestamp,
                     value=parsed[0] if parsed else None, unit=parsed[1] if parsed else None,
                     roi=body.roi, source='手动框选识别', confidence=observed.get('confidence', 0))
    proof = dict(status='manual_frame', confirmed_by=u['code'], timestamp=body.timestamp)
    if body.confirm_unload:
        proof['unload_confirmed'] = True
    row = dict(rule_index=body.rule_index, candidate_id=candidate['id'], original=candidate.copy(),
               value=body.value, unit=body.unit, timestamp=body.timestamp, stability_evidence=proof,
               confirmed=True, evidence_confirmed=True, confirmation_source='manual_roi',
               range_confirmed=not r['balance']['dual'])
    shifts = []
    for repeat, item in enumerate(sorted([*group, row], key=lambda x: x['timestamp']), 1):
        if item is not row and item['repeat'] != repeat:
            shifts.append(dict(candidate_id=item['candidate_id'], before=item['repeat'], after=repeat))
            item.pop('speech_reviewed', None)
        item['repeat'] = repeat
    rows.append(row)
    rows.sort(key=lambda x: (x['rule_index'], x['repeat']))
    r['candidates'].append(candidate)
    auto_accept_readings(r)
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        latest = record(con, ident, u)
        editable(latest, u, con)
        if record_review_token(latest) != body.review_token:
            fail('记录已更新，请刷新后重新试读', 409)
        save(con, r)
        audit(con, u, '手动框选加入称量', ident, dict(candidate=candidate, value=row['value'], unit=row['unit'], rule_index=body.rule_index,
                                                repeat=row['repeat'], reordered=shifts))
        if body.confirm_unload:
            audit(con, u, '人工确认卸载回零', ident, dict(timestamp=body.timestamp, rule_index=body.rule_index,
                                                        repeat=row['repeat'], source='手动框选补录'))
    return dict(repeat=row['repeat'], nominal=rule['nominal'], timestamp=row['timestamp'])


@app.put('/api/records/{ident}/reading')
def reading_save(ident:str,body:ReadingInput,u=Depends(current)):
    try: val=grams(body.value,body.unit)
    except ValueError as e: fail(str(e))
    if val==0: fail('空载零值不能作为称量结果')
    if not body.evidence_confirmed: fail('请先播放证据并确认本次称量实际存在')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u); editable(r,u,con)
        require_configured(r['balance'],fail)
        if r['balance']['dual'] and body.range_confirmed is not None:
            fail('双量程切换由视频识别确认')
        if body.repeat>r['balance']['rules'][body.rule_index].get('repeats',3):fail('称量次数超过本记录规则要求')
        c=next((c for c in r['candidates'] if c['id']==body.candidate_id),None)
        if not c: fail('请选择已有候选，或通过框选识别与补录添加读数')
        stability=c.get('stability_evidence',{})
        if stability.get('status')!='verified' or not c.get('value') or grams(c['value'],c['unit'])!=val:
            observed = read_evidence_frame(r, c['timestamp'], c.get('roi'))
            if not observed['readable']:fail('画面偏暗或对比度不足，请选择清晰显示画面')
            stability = dict(status='manual_frame', confirmed_by=u['code'], timestamp=c['timestamp'])
            if body.confirm_unload:
                stability['unload_confirmed'] = True
            else:
                neighbours = [x for x in r['readings'] if (x['rule_index'], x['repeat']) != (body.rule_index, body.repeat)]
                verify_neighbour_unloads(r, c['timestamp'], neighbours, c.get('roi'))
        old=next((x for x in r['readings'] if x['rule_index']==body.rule_index and x['repeat']==body.repeat),None)
        if any(x['candidate_id']==c['id'] and x is not old for x in r['readings']): fail('同一次视频证据不能用于多次称量')
        if any(abs(x['timestamp']-c['timestamp'])<2 and x is not old for x in r['readings']): fail('证据时间与另一次称量相距不足2秒，请核实独立的称量过程')
        legacy_range = bool(old and old.get('range_confirmed'))
        updated=dict(rule_index=body.rule_index,repeat=body.repeat,candidate_id=c['id'],value=body.value,unit=body.unit,timestamp=c['timestamp'],grams=str(val),original=old['original'] if old else c.copy(),stability_evidence=stability,speech_reviewed=True,speech_evidence=(old.get('speech_evidence') or {}) if old else {},confirmed=True,evidence_confirmed=True,range_confirmed=legacy_range if r['balance']['dual'] else True)
        if old: r['readings'].remove(old)
        r['readings'].append(updated); save(con,r)
        audit(con,u,'确认或修正示值',ident,{'before':old,'after':updated,'reason':body.reason})
        if body.confirm_unload:
            audit(con,u,'人工确认卸载回零',ident,{'timestamp':c['timestamp'],'rule_index':body.rule_index,
                                                  'repeat':body.repeat,'source':'确认示值'})
    return r

@app.post('/api/records/{ident}/stability-review')
def start_stability_review(ident:str,tasks:BackgroundTasks,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=record(con,ident,u);editable(r,u,con)
        if not any(row.get('stability_evidence',{}).get('status') != 'manual_frame' for row in r['readings']) or not (r.get('roi') or yolo_available()):fail('需要已有显示区域和称量候选才能复查稳定取点')
        r['stability_review']={'status':'running','progress':0,'message':'正在按天平规则复查连续稳定窗口'}
        save(con,r);audit(con,u,'开始复查稳定取点',ident)
    tasks.add_task(review_stability,ident)
    return {'ok':True}

@app.post('/api/records/{ident}/auto-verify')
def verify_automatic_readings(ident:str,u=Depends(current)):
    from backend.speech_calls import extract_calls
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=record(con,ident,u);editable(r,u,con)
        speech = r.get('speech') or {}
        if speech.get('status') == 'completed' and speech.get('segments'):
            speech['weighing_calls'] = extract_calls(speech['segments'])
        result=auto_accept_readings(r)
        save(con,r);audit(con,u,'自动核验已有稳定示值',ident,result)
    return r

class Remark(BaseModel):
    model_config = ConfigDict(extra='forbid')
    notes:str=Field(max_length=2000)

class Notes(Remark):
    clean:bool
    level:bool
    internal:Literal['是','否','NA','未确认']
    range_confirmed:bool|None=None

@app.put('/api/records/{ident}/notes')
def notes(ident:str,body:Notes | Remark,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u); editable(r,u,con,notes_only=True)
        action = '修改备注'
        if isinstance(body, Notes):
            checks = {'clean':body.clean,'level':body.level,'internal':body.internal}
            if r['status']=='pending':
                if checks != r['checks'] or body.range_confirmed is not None:
                    fail('已提交复核，仅可修改备注',409)
            else:
                if r['balance']['dual'] and body.range_confirmed is not None:
                    fail('请提供量程切换按键的视频帧')
                r['checks'] = checks
                r['checks_confirmation']={'by':u['code'],'name':u['name'],'at':now()}
                action = '确认仪器状态与备注'
        r['notes'] = body.notes or '无'
        save(con,r); audit(con,u,action,ident,body.model_dump() if action!='修改备注' else {'notes':r['notes']})
    return r

@app.post('/api/records/{ident}/submit')
def submit(ident:str,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u); editable(r,u,con)
        require_configured(r['balance'],fail)
        if r.get('speech',{}).get('status')=='running': fail('语音仍在转写，请等待完成后提交')
        if r.get('identity_ocr',{}).get('status')=='running':fail('编号卡片仍在识别，请等待完成后提交')
        if not r.get('date_confirmed',bool(r['captured_at'])) or not r['captured_at']: fail('请在汇总中核对拍摄日期')
        if identity_conflict(r,con): fail(REJECTION_MESSAGE,409)
        if r.get('identity_pending') or not identity_eligible(r,con): fail('请先完成开头人员和天平编号核对')
        if not range_operation_confirmed(r): fail('请先提供按下量程切换键的视频帧',409)
        auto_accept_readings(r)
        r['status']='pending'; save(con,r); audit(con,u,'提交复核',ident,{'conclusion':r['conclusion']})
    return r

class RangeFrame(BaseModel):
    timestamp:float=Field(ge=0,allow_inf_nan=False)

@app.put('/api/records/{ident}/range-frame')
def save_range_frame(ident:str,body:RangeFrame,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u)
        editable(r,u,con)
        if not r['balance'].get('dual') or r.get('range_evidence',{}).get('status')=='verified':
            fail('该记录无需补充量程切换帧',409)
        if body.timestamp>=r['duration']: fail('证据时间超出视频范围')
        image = frame_at(DATA/'videos'/r['video'],body.timestamp)
        ok, buffer = cv2.imencode('.jpg',image)
        if not ok: fail('无法保存该帧，请重新选择画面')
        jpeg = buffer.tobytes()
        evidence = {'timestamp':body.timestamp,'by':u['code'],'name':u['name'],'at':now(),
                    'sha256':hashlib.sha256(jpeg).hexdigest()}
        con.execute('INSERT OR REPLACE INTO range_frames VALUES(?,?)',(ident,jpeg))
        previous = r.get('range_frame')
        r['range_frame'] = evidence
        if 'automatic_verification' in r:
            r['automatic_verification']['range_review_required']=False
        save(con,r); audit(con,u,'保存量程切换帧',ident,{'before':previous,'after':evidence})
    return evidence

@app.get('/api/records/{ident}/range-frame')
def range_frame(ident:str,u=Depends(current)):
    with connect() as con:
        record(con,ident,u)
        row = con.execute('SELECT jpeg FROM range_frames WHERE record_id=?',(ident,)).fetchone()
    if row is None: fail('尚未保存量程切换帧',404)
    return Response(row['jpeg'],media_type='image/jpeg')

class Review(BaseModel):
    action:Literal['return','confirm']
    conclusion:Literal['校验有效','天平异常','过程无效']
    opinion:str=Field(min_length=3,max_length=1000)
    review_token:str|None=Field(default=None,pattern=r'^[0-9a-f]{64}$')

@app.post('/api/records/{ident}/review')
def review(ident:str,body:Review,u=Depends(current)):
    roles(u,'reviewer')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE'); r=record(con,ident,u)
        if r['status']!='pending': fail('仅待复核记录可执行此操作',409)
        if canonical_code(r['operator'])==u['code']: fail('不能复核本人记录',403)
        if any(r.get(key,{}).get('status')=='running' for key in ('speech','identity_ocr','stability_review')):
            fail('记录正在处理，请等待完成后刷新复核',409)
        if not body.review_token or not secrets.compare_digest(body.review_token,record_review_token(r)):
            fail('记录内容已更新或页面版本过旧，请刷新并核对最新内容后再复核',409)
        if body.action=='return': r['status']='returned'
        else:
            if r.get('identity_pending') or not identity_eligible(r,con): fail('身份核验未通过，不能确认复核',409)
            if not range_operation_confirmed(r): fail('请退回检验人员补充量程切换按键帧',409)
            calculated=assess(r)
            if body.conclusion!=calculated: fail('最终结论须与证据完整性及逐次判定一致：'+calculated)
            if not u['signature']: fail('请由管理员绑定复核签名后再确认')
            r['status']='reviewed'
            r['review']=dict(reviewer=u['code'],name=u['name'],at=now(),opinion=body.opinion,conclusion=calculated,signature=u['signature'])
        save(con,r); audit(con,u,'退回修改' if body.action=='return' else '复核确认并锁定',ident,body.model_dump())
    return r

@app.get('/api/audit')
def audit_list(u=Depends(current)):
    roles(u,'admin','reviewer')
    with connect() as con:
        if u['role']=='reviewer':
            from backend.numbering import log_references
            actions=('复核确认并锁定','退回修改','导出PDF','补核双量程切换')
            return log_references(con,[dict(x) for x in con.execute(
                "SELECT a.* FROM audit a WHERE a.action IN (?,?,?,?) AND EXISTS ("
                "SELECT 1 FROM users u WHERE u.role='reviewer' AND u.code=COALESCE("
                "(SELECT code FROM user_code_aliases WHERE old_code=a.actor),a.actor)) "
                "ORDER BY a.id DESC LIMIT 500",actions)])
        from backend.admin_audit import process_logs
        return process_logs(con)

def yolo_available():
    try:
        return detector_session() is not None
    except Exception:
        import logging
        logging.getLogger(__name__).exception('无法加载本地 YOLO ONNX 模型')
        return False

@app.get('/api/health')
def health(u=Depends(current)):
    import importlib.util
    return {'ocr':bool(importlib.util.find_spec('rapidocr_onnxruntime')),'yolo':yolo_available(),'speech':speech_available(),'offline':True}

@app.post('/api/records/{ident}/speech')
def start_speech(ident:str,tasks:BackgroundTasks,u=Depends(current)):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=record(con,ident,u);editable(r,u,con)
        if r.get('speech',{}).get('status')=='running':fail('语音正在识别，请等待完成',409)
        if not speech_available():fail('语音模型尚未准备好，请联系部署人员配置模型，或手动确认日期',503)
        if r.get('speech'):r.setdefault('speech_history',[]).append(r['speech'])
        r['speech']={'status':'running','progress':0,'message':'正在载入语音模型','started_at':now()}
        save(con,r);audit(con,u,'开始语音转写',ident)
    tasks.add_task(transcribe_record,ident)
    return {'ok':True}

@app.get('/api/records/{ident}/subtitles')
def get_subtitles(ident:str,format:Literal['vtt','srt']='vtt',u=Depends(current)):
    with connect() as con:r=record(con,ident,u)
    speech=r.get('speech',{})
    if speech.get('status')!='completed':fail('字幕尚未生成',404)
    return Response(subtitles(speech['segments'],format),media_type='text/vtt' if format=='vtt' else 'text/plain',headers={'Content-Disposition':f'attachment; filename="{ident}.{format}"'})

class ShootingDateConfirmation(BaseModel):
    day: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    reason: str = Field(min_length=3, max_length=500)


@app.put('/api/records/{ident}/shooting-date')
def confirm_shooting_date(ident: str, body: ShootingDateConfirmation, u=Depends(current)):
    try:
        datetime.fromisoformat(body.day)
    except ValueError:
        fail('请输入有效的拍摄日期')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        r = record(con, ident, u)
        editable(r, u, con)
        before = shooting_evidence(r)
        after = dict(date=body.day, source='manual', reason=body.reason,
                     confirmed_by=u['code'], confirmed_at=now())
        r['shooting_date_evidence'] = after
        save(con, r)
        audit(con, u, '核对视频拍摄日期', ident, {'before': before, 'after': after})
    return after


class DateConfirmation(BaseModel):
    captured_at:str
    reason:str=Field(min_length=3,max_length=500)
    candidate_id:str|None=None
    reference:Literal['reported','video_start','utterance']='reported'

@app.put('/api/records/{ident}/date')
def confirm_date(ident:str,body:DateConfirmation,u=Depends(current)):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T\d{2}(?::\d{2}(?::\d{2})?)?)?',body.captured_at):fail('请输入有效的拍摄日期')
    try:
        dt=datetime.fromisoformat(body.captured_at)
        if not 1900<=dt.year<=2099:fail('年份应在1900至2099之间')
    except ValueError:fail('请输入有效的拍摄日期')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE');r=record(con,ident,u);editable(r,u,con)
        if r.get('speech',{}).get('status')=='running':fail('语音仍在转写，请等待完成后确认日期')
        candidate=None
        if body.candidate_id:
            candidate=next((c for c in r.get('speech',{}).get('candidates',[]) if c['id']==body.candidate_id),None)
            if not candidate:fail('语音日期候选不存在，请刷新后重试')
        before={'captured_at':r['captured_at'],'date_reason':r.get('date_reason')}
        precision={10:'date',13:'hour',16:'minute',19:'second'}[len(body.captured_at)]
        r.update(captured_at=body.captured_at,date_confirmed=True,date_reason=body.reason,date_evidence={'source':'speech' if candidate else 'manual','candidate':candidate,'reference':'spoken' if candidate else body.reference,'entered_time':body.captured_at,'precision':precision,'confirmed_by':u['code'],'confirmed_at':now()})
        if r.get('speech',{}).get('status')=='completed':
            from backend.speech import match_spoken_date
            r['speech']['date_match']=match_spoken_date(r['captured_at'],[candidate] if candidate else r['speech'].get('candidates',[]))
        save(con,r);audit(con,u,'确认校验拍摄时间',ident,{'before':before,'after':r['captured_at'],'evidence':r['date_evidence'],'reason':body.reason})
    return r

DEFAULT_TEMPLATE={'title':'电子天平日常校验记录表','footer':'','version':1}

class TemplateInput(BaseModel):
    title:str=Field(min_length=1,max_length=80)
    footer:str=Field(max_length=500)
    base_version:int|None=Field(default=None,ge=0)

@app.get('/api/template')
def template_read(u=Depends(current)):
    roles(u,'admin','reviewer')
    with connect() as con:
        return ensure_default_template(con)

@app.put('/api/template')
def template_save(body:TemplateInput,u=Depends(current)):
    roles(u,'admin','reviewer')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        old=ensure_default_template(con)
        if body.base_version!=old['version']:fail('模板已被更新，请打开新版后再保存',409)
        out={**old,**body.model_dump(exclude={'base_version'}),'version':old['version']+1}
        con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('template:'+DEFAULT_DAILY,json.dumps(out,ensure_ascii=False)))
        version=out['version']
        audit(con,u,'发布报告模板',str(version),out)
    return out

from backend.reports import generate_report

@app.get('/api/reports')
def report_export(kind:Literal['daily','range','inventory']='daily',balance:str='',start:str='',end:str='',conclusion:str='',record_id:str='',preview:bool=False,render_preview:bool=False,template_id:str='',template_version:int=0,u=Depends(current)):
    roles(u,'reviewer','admin')
    with connect() as con:
        from backend.numbering import record_number
        rows=[json.loads(x['body']) for x in con.execute('SELECT body FROM records ORDER BY rowid')]
        rows=[r for r in rows if r['status']=='reviewed' and (not balance or r['balance']['code']==balance) and (not conclusion or r['conclusion']==conclusion)]
        if record_id: rows=[r for r in rows if r['id']==record_id]
        for r in rows:
            r['shooting_date_evidence'] = shooting_evidence(r)
        if start or end:
            rows = [r for r in rows if (day := shooting_date(r)) and (not start or start <= day) and (not end or day <= end)]
        if record_id and rows and not identity_eligible(rows[0],con):fail('此记录的人员身份核验未通过，不能导出报告',409)
        rows=[r for r in rows if not r.get('identity_pending') and identity_eligible(r,con)]
        for r in rows:r['record_no']=record_number(con,r['id'])
        bs=[json.loads(x['body']) for x in con.execute('SELECT body FROM balances')]
        if balance: bs=[b for b in bs if b['code']==balance]
        if kind!='inventory' and not rows: fail('所选范围内没有已复核记录')
        template = None
        if template_id:
            template = template_by_id(con, template_id, kind, fail)
        elif kind != 'daily':
            template = ensure_summary_template(con, kind)
        if template and template_version and template.get('version')!=template_version:fail('模板版本已更新，请刷新页面后重新预览',409)
        template_info={key:template.get(key) for key in ('code','name','version')} if template else None
        if preview: return {'count':len(rows) if kind=='daily' else 1,'records':len(rows),'balances':len(bs),'reviewer':u['name'],'kind':kind,'template':template_info,'items':[{'id':r['id'],'record_no':r['record_no'],'balance':r['balance']['code'],'date':shooting_date(r),'operator':r['operator_name'],'reviewer':r['review']['name'],'conclusion':r['conclusion'],'readings':[{'mass':r['balance']['rules'][x['rule_index']]['nominal'],'repeat':x['repeat'],'value':x['value'],'unit':x['unit'],'timestamp':x['timestamp']} for x in r['readings']]} for r in rows[:5]],'inventory':[{'code':b['code'],'unique':b['unique'],'weight_group':b['weight_group']} for b in bs]}
        export_id=None
        if not render_preview:
            audit(con,u,'导出PDF',kind,{'kind':kind,'file':'','records':[r['id'] for r in rows]})
            export_id=con.execute('SELECT last_insert_rowid()').fetchone()[0]
        report_no=f'BG-{export_id:06d}' if export_id else 'BG-预览'
        path=generate_report(kind,rows[:1] if render_preview and kind=='daily' else rows,bs,template,report_no=report_no)
        if render_preview:return FileResponse(path,media_type='application/pdf',filename=path.name,content_disposition_type='inline')
        for r in rows:audit(con,u,'导出记录报告',r['id'],{'kind':kind,'file':path.name})
        con.execute('UPDATE audit SET detail=? WHERE id=?',(json.dumps({'kind':kind,'report_no':report_no,'start':start,'end':end,'balance':balance,'file':path.name,'records':[r['id'] for r in rows],'template':template_info},ensure_ascii=False),export_id))
    return FileResponse(path,media_type='application/zip' if path.suffix=='.zip' else 'application/pdf',filename=report_no+path.suffix)

install_catalog(app,current,roles,fail)

@app.get('/api/report-files/{filename}')
def saved_report(filename:str,u=Depends(current)):
    if not re.fullmatch(r'(daily|range|inventory)-[a-f0-9]{12}\.(pdf|zip)',filename):fail('报告不存在',404)
    with connect() as con:
        from backend.numbering import report_number
        number=report_number(con,filename)
        export=next((d for x in con.execute("SELECT detail FROM audit WHERE action='导出PDF'") if (d:=json.loads(x['detail'])).get('file')==filename),None)
        found=export is not None
        if export:
            linked=(get_record(con,ident) for ident in export.get('records',[]))
            if any(r and not identity_eligible(r,con) for r in linked):
                fail('报告关联的记录存在身份冲突，不能下载',409)
        if u['role']=='operator':
            if not export or not export.get('records'):fail('仅可下载本人记录对应的报告',403)
            for ident in export['records']:record(con,ident,u)
    path=DATA/'reports'/filename
    if not found or not path.is_file():fail('报告不存在',404)
    return FileResponse(path,media_type='application/zip' if path.suffix=='.zip' else 'application/pdf',filename=(number+path.suffix) if number else filename)

from pathlib import Path
frontend_directory=Path(os.getenv('BALANCE_FRONTEND',str(ROOT/'frontend'/'dist')))
if not (frontend_directory/'index.html').is_file():
    raise RuntimeError('缺少前端构建文件，请在 frontend 目录执行 npm ci 和 npm run build')
app.mount('/',StaticFiles(directory=frontend_directory,html=True),name='frontend')
