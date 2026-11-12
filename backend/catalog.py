"""Versioned business catalogues; record snapshots remain independent of edits."""
import copy
import json
from datetime import datetime
from pydantic import BaseModel, Field, field_validator
from typing import Literal
from fastapi import Depends, BackgroundTasks
from fastapi.responses import FileResponse
from backend.store import connect, audit
from backend.reports import generate_report

COLUMNS=['weighing','limits','value','grams','time','result']

class ReportTemplate(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    title:str=Field(min_length=1,max_length=80)
    footer:str=Field(default='',max_length=500)
    kind:Literal['daily','range','inventory']='daily'
    orientation:Literal['portrait','landscape']='portrait'
    columns:list[Literal['weighing','limits','value','grams','time','result']]=Field(default_factory=lambda:COLUMNS.copy(),min_length=1,max_length=6)
    active:bool=True

    @field_validator('columns')
    @classmethod
    def essential_columns(cls,value):
        if len(set(value))!=len(value) or not {'weighing','value','time','result'}.issubset(value):
            raise ValueError('模板必须保留砝码次数、原单位示值、读取时间和判定列，且列不能重复')
        return value

class WeightGroup(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    masses:list[str]=Field(min_length=1,max_length=30)
    active:bool=True
    notes:str=Field(default='',max_length=500)

    @field_validator('masses')
    @classmethod
    def positive_masses(cls,value):
        from backend.domain import grams
        if any(grams(x,'g')<=0 for x in value):raise ValueError('砝码标称质量须大于零')
        return value

class BackupSettings(BaseModel):
    enabled:bool=True
    interval_hours:int=Field(default=24,ge=6,le=168)

def entries(con,prefix):
    return [dict(json.loads(row['body']),code=row['key'][len(prefix):]) for row in con.execute('SELECT key,body FROM settings WHERE key LIKE ? ORDER BY key',(prefix+'%',))]

def groups(con):
    saved={g['code']:g for g in entries(con,'weight-group:')}
    for row in con.execute('SELECT body FROM balances'):
        b=json.loads(row['body']);code=b.get('weight_group','')
        if not code:continue
        if code not in saved:saved[code]={'code':code,'name':code,'active':True,'masses':[],'notes':'','version':0}
        if saved[code]['version']==0:
            saved[code]['masses']=sorted(set(saved[code]['masses']+[r['nominal'] for r in b['rules']]),key=float)
    return list(saved.values())

def ensure_active_group(con,code,fail):
    row=con.execute('SELECT body FROM settings WHERE key=?',('weight-group:'+code,)).fetchone()
    if row and not json.loads(row['body'])['active']:fail('该砝码组已停用，请选择启用的砝码组')

def template_by_id(con,code,kind,fail):
    row=con.execute('SELECT body FROM settings WHERE key=?',('template:'+code,)).fetchone()
    if not row:fail('报告模板不存在')
    template=dict(json.loads(row['body']),code=code)
    if not template['active'] or template['kind']!=kind:fail('模板已停用或与记录类型不匹配')
    return template

def install_catalog(app,current,roles,fail):
    @app.get('/api/backups')
    def backup_status(u=Depends(current)):
        roles(u,'admin')
        with connect() as con:row=con.execute("SELECT body FROM settings WHERE key='backup'").fetchone()
        return json.loads(row['body']) if row else {'enabled':True,'interval_hours':24}

    @app.put('/api/backups')
    def backup_settings(body:BackupSettings,u=Depends(current)):
        roles(u,'admin')
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row=con.execute("SELECT body FROM settings WHERE key='backup'").fetchone()
            config=json.loads(row['body']) if row else {}
            config.update(body.model_dump())
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('backup',json.dumps(config,ensure_ascii=False)))
            audit(con,u,'设置自动备份','backup',body.model_dump())
        return config

    @app.post('/api/backups')
    def backup_now(tasks:BackgroundTasks,u=Depends(current)):
        roles(u,'admin')
        from backend.backup import run_backup
        tasks.add_task(run_backup)
        with connect() as con:audit(con,u,'请求立即备份','backup')
        return {'message':'已开始备份，请稍后刷新查看最近成功时间或失败原因'}

    @app.get('/api/weight-groups')
    def list_groups(u=Depends(current)):
        with connect() as con:return groups(con)

    @app.put('/api/weight-groups/{code}')
    def save_group(code:str,body:WeightGroup,u=Depends(current)):
        roles(u,'admin','reviewer')
        if not code.strip() or len(code)>80:fail('请输入1～80字的整盒砝码组编号')
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            old=next((x for x in groups(con) if x['code']==code),{})
            out=dict(body.model_dump(),version=old.get('version',0)+1)
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('weight-group:'+code,json.dumps(out,ensure_ascii=False)))
            audit(con,u,'维护砝码组',code,{'before':old,'after':out})
        return dict(out,code=code)

    @app.get('/api/templates')
    def list_templates(u=Depends(current)):
        with connect() as con:return entries(con,'template:')

    @app.put('/api/templates/{code}')
    def publish_template(code:str,body:ReportTemplate,u=Depends(current)):
        roles(u,'admin','reviewer')
        import re
        if not re.fullmatch('[A-Za-z0-9_-]{2,40}',code):fail('模板编号须为2～40位字母、数字、下划线或短横线')
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row=con.execute('SELECT body FROM settings WHERE key=?',('template:'+code,)).fetchone()
            old=json.loads(row['body']) if row else {}
            out=dict(body.model_dump(),version=old.get('version',0)+1)
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('template:'+code,json.dumps(out,ensure_ascii=False)))
            audit(con,u,'发布报告模板',code,{'before':old,'after':out})
        return dict(out,code=code)

    @app.post('/api/template-preview')
    def preview_template(body:ReportTemplate,u=Depends(current)):
        roles(u,'admin','reviewer')
        with connect() as con:b=json.loads(con.execute('SELECT body FROM balances ORDER BY code LIMIT 1').fetchone()['body'])
        rows=[dict(rule_index=i,repeat=j,value=rule['nominal'],unit='g',timestamp=10+j*5) for i,rule in enumerate(b['rules']) for j in range(1,rule.get('repeats',3)+1)]
        sample=dict(id='PREVIEW-SAMPLE',balance=b,template=body.model_dump(),captured_at='2026-01-01T09:00',readings=rows,checks={'clean':True,'level':True,'internal':'是'},conclusion='校验有效',notes='模板预览样本，不是正式校验记录',operator_name='示例检验人员',sha256='预览样本',review={'name':'示例复核人员','signature':None,'opinion':'仅供版式预览','at':'2026-01-01T10:00'})
        path=generate_report(body.kind,[sample],[b],body.model_dump())
        return FileResponse(path,media_type='application/pdf',filename=path.name,content_disposition_type='inline')
