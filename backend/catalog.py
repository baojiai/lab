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
from backend.table_layout import TableLayout
from backend.template_defaults import with_layout

COLUMNS=['weighing','limits','value','grams','result']
DEFAULT_DAILY='default-daily'


def ensure_default_template(con):
    row=con.execute("SELECT body FROM settings WHERE key='template:default-daily'").fetchone()
    if row:return dict(json.loads(row['body']),code=DEFAULT_DAILY)
    legacy=con.execute("SELECT body FROM settings WHERE key='template'").fetchone()
    old=json.loads(legacy['body']) if legacy else {}
    body=with_layout(dict(name='默认日常校验模板',title=old.get('title','电子天平日常校验记录表'),footer=old.get('footer',''),kind='daily',orientation='portrait',columns=COLUMNS.copy(),active=True,version=old.get('version',1),signature_label='签名：',column_titles={}))
    con.execute('INSERT INTO settings VALUES(?,?)',('template:'+DEFAULT_DAILY,json.dumps(body,ensure_ascii=False)))
    return dict(body,code=DEFAULT_DAILY)

class ReportTemplate(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    title:str=Field(min_length=1,max_length=80)
    footer:str=Field(default='',max_length=500)
    kind:Literal['daily','range','inventory']='daily'
    orientation:Literal['portrait','landscape']='portrait'
    columns:list[Literal['weighing','limits','value','grams','time','result']]=Field(default_factory=lambda:COLUMNS.copy(),min_length=1,max_length=6)
    active:bool=True
    signature_label:str=Field(default='签名：',min_length=1,max_length=40)
    column_titles:dict[str,str]=Field(default_factory=dict)
    layout:TableLayout|None=None

    @field_validator('column_titles')
    @classmethod
    def valid_titles(cls,value):
        if any(key not in (*COLUMNS,'time') or not title.strip() or len(title)>40 for key,title in value.items()):raise ValueError('表头名称须为1至40字')
        return value

    @field_validator('columns')
    @classmethod
    def essential_columns(cls,value):
        if len(set(value))!=len(value) or not {'weighing','value','result'}.issubset(value):
            raise ValueError('模板必须保留砝码次数、原单位示值和判定列，且列不能重复')
        return value

SUMMARY_TITLES = {'range': '电子天平日期范围校验统计记录', 'inventory': '电子天平清单'}


def ensure_summary_template(con, kind):
    code = 'default-' + kind
    key = 'template:' + code
    row = con.execute('SELECT body FROM settings WHERE key=?', (key,)).fetchone()
    if not row:
        title = SUMMARY_TITLES[kind]
        template = ReportTemplate(name=title, title=title, kind=kind)
        body = dict(with_layout(template.model_dump()), version=1)
        con.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', (key, json.dumps(body, ensure_ascii=False)))
        row = con.execute('SELECT body FROM settings WHERE key=?', (key,)).fetchone()
    return dict(json.loads(row['body']), code=code)


class PublishTemplate(ReportTemplate):
    base_version:int|None=Field(default=None,ge=0)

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


def missing_masses(rules,masses):
    from backend.domain import grams
    available={grams(value,'g') for value in masses}
    return sorted({grams(rule['nominal'],'g') for rule in rules}-available)


def require_group(con,code,rules,fail):
    ensure_active_group(con,code,fail)
    group=next((g for g in groups(con) if g['code']==code),None)
    if not group:fail('请先维护并启用对应砝码组')
    missing=missing_masses(rules,group['masses'])
    if missing:fail('砝码组 '+code+' 缺少方案要求的砝码：'+', '.join(f'{mass:g} g' for mass in missing))
    return group


def group_version_key(code,version):
    return f'weight-group-history:{code.encode().hex()}:{version}'


def assigned_group(con,balance,fail):
    group=require_group(con,balance['weight_group'],balance['rules'],fail)
    version=balance.get('weight_group_version')
    if version is None or version==group['version']:return group
    row=con.execute('SELECT body FROM settings WHERE key=?',(group_version_key(group['code'],version),)).fetchone()
    if not row:fail('关联的砝码组版本不可用，请重新关联校验方案',409)
    return json.loads(row['body'])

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
            if body.active:
                from backend.calibration import plans
                balances=[json.loads(row['body']) for row in con.execute('SELECT body FROM balances')]
                affected=[]
                for label,items in (('天平',balances),('方案',plans(con))):
                    for item in items:
                        if item['active'] and item.get('weight_group')==code:
                            missing=missing_masses(item['rules'],body.masses)
                            if missing:affected.append(label+' '+item['code']+'（'+', '.join(f'{mass:g} g' for mass in missing)+'）')
                if affected:fail('在用天平或方案需要这些砝码。请先更新相应方案：'+'、'.join(affected),409)
            out=dict(body.model_dump(),version=old.get('version',0)+1)
            if old:
                con.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(group_version_key(code,old['version']),json.dumps(old,ensure_ascii=False)))
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('weight-group:'+code,json.dumps(out,ensure_ascii=False)))
            audit(con,u,'维护砝码组',code,{'before':old,'after':out})
        return dict(out,code=code)

    @app.get('/api/templates')
    def list_templates(u=Depends(current)):
        with connect() as con:
            ensure_default_template(con)
            for kind in SUMMARY_TITLES:
                ensure_summary_template(con, kind)
            return entries(con,'template:')

    @app.put('/api/templates/{code}')
    def publish_template(code:str,body:PublishTemplate,u=Depends(current)):
        roles(u,'admin','reviewer')
        import re
        if not re.fullmatch('[A-Za-z0-9_-]{2,40}',code):fail('模板编号须为2～40位字母、数字、下划线或短横线')
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            for kind in SUMMARY_TITLES:
                if code == 'default-' + kind and (body.kind != kind or not body.active):
                    fail('系统默认模板须保留原报告类型并保持启用')
            if code==DEFAULT_DAILY:
                ensure_default_template(con)
                if body.kind!='daily' or not body.active:fail('默认日常模板须为启用的单日校验模板')
            row=con.execute('SELECT body FROM settings WHERE key=?',('template:'+code,)).fetchone()
            old=json.loads(row['body']) if row else {}
            old_version=old.get('version',0)
            if (row and body.base_version!=old_version) or (not row and body.base_version not in (None,0)):
                fail('模板已被保存或更新。当前草稿已保留，请打开新版比对后重试。',409)
            out=dict(with_layout(body.model_dump(exclude={'base_version'})),version=old_version+1)
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('template:'+code,json.dumps(out,ensure_ascii=False)))
            audit(con,u,'发布报告模板',code,{'before':old,'after':out})
        return dict(out,code=code)

    @app.post('/api/template-preview')
    def preview_template(body:ReportTemplate,format:Literal['pdf','images']='pdf',u=Depends(current)):
        roles(u,'admin','reviewer')
        from backend.template_preview import sample_record,render_pages
        with connect() as con:
            candidates=[json.loads(row['body']) for row in con.execute('SELECT body FROM balances ORDER BY code')]
        b=next((b for b in candidates if len(b.get('rules',[]))==3),None)
        if b is None:
            b=dict(code='TP001',unique='示例天平',department='示例科室',maximum='220',division='0.1',correction='内部校正',active=True,weight_group='FM001',rules=[dict(nominal=str(n),lower=str(n*.9995),upper=str(n*1.0005),repeats=3) for n in (200,50,10)])
        template=with_layout(body.model_dump())
        sample=sample_record(b,template)
        path=generate_report(body.kind,[sample],[b],template,report_no='BG-预览')
        if format=='images':
            try:return {'pages':render_pages(path),'sample':sample}
            finally:path.unlink(missing_ok=True)
        return FileResponse(path,media_type='application/pdf',filename=path.name,content_disposition_type='inline')
