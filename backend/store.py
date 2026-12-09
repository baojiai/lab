import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv('BALANCE_DATA', str(ROOT / 'data'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
for folder in ('videos', 'reports', 'signatures'):
    (DATA / folder).mkdir(exist_ok=True)

def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')

def connect():
    con = sqlite3.connect(DATA / 'lab.sqlite3', timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    return con

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ':' + hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 260000).hex()

def verify(password, stored):
    return secrets.compare_digest(password_hash(password, stored.split(':')[0]), stored)

def audit(con, user, action, target, detail=None):
    con.execute('INSERT INTO audit(at,actor,action,target,detail) VALUES(?,?,?,?,?)',
                (now(), user['code'] if user else 'system', action, target, json.dumps(detail, ensure_ascii=False)))

def init():
    with connect() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS users(code TEXT PRIMARY KEY,name TEXT,role TEXT,active INTEGER,password TEXT,signature TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,code TEXT,expires REAL);
        CREATE TABLE IF NOT EXISTS balances(code TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS range_frames(record_id TEXT PRIMARY KEY,jpeg BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at TEXT,actor TEXT,action TEXT,target TEXT,detail TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS user_code_aliases(old_code TEXT PRIMARY KEY COLLATE NOCASE,code TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS records_operator ON records(json_extract(body,'$.operator'));
        CREATE INDEX IF NOT EXISTS records_balance ON records(json_extract(body,'$.balance.code'));
        CREATE INDEX IF NOT EXISTS records_status ON records(json_extract(body,'$.status'));
        CREATE INDEX IF NOT EXISTS records_date ON records(substr(json_extract(body,'$.captured_at'),1,10));
        ''')
        from backend.numbering import install_numbers
        install_numbers(con)
        from backend.template_defaults import migrate_current_templates
        migrate_current_templates(con,audit)
        if not con.execute('SELECT 1 FROM users').fetchone():
            password = os.getenv('BALANCE_INITIAL_PASSWORD') or secrets.token_urlsafe(12)
            for code, name, role in [('admin','管理员','admin'), ('JY001','李一','operator'), ('JY002','李二','operator'), ('QY001','齐一','reviewer')]:
                con.execute('INSERT INTO users VALUES(?,?,?,?,?,?)', (code,name,role,1,password_hash(password),None))
            (DATA / '首次登录.txt').write_text('初始账号：admin / JY001 / JY002 / QY001\n初始密码：'+password+'\n请登录后修改密码。此文件仅供部署人员保管。',encoding='utf-8')
        from backend.account_migration import migrate_operator_codes
        migrate_operator_codes(con,audit,DATA)
        from backend.balance_migration import migrate_preset_balances
        migrate_preset_balances(con,audit)
        if not con.execute('SELECT 1 FROM balances').fetchone():
            for code, unique, weights, maximum, division, dual in [('F001','DZTP2401567',[200,50,10],'220','0.1',False),('F002','DZTP2401568',[100,20,2],'120 / 41','0.1 / 0.01',True)]:
                from decimal import Decimal
                body = dict(code=code,unique=unique,department='检验一室',maximum=maximum,division=division,dual=dual,active=True,weight_group='FM2512920',correction='手动触发',rules=[])
                for w in weights:
                    d = Decimal(str(w))
                    body['rules'].append(dict(nominal=str(w),lower=str(d*Decimal('.9995')),upper=str(d*Decimal('1.0005')),range='120g量程' if w==100 else ('41g量程' if dual else '单量程')))
                con.execute('INSERT INTO balances VALUES(?,?)',(code,json.dumps(body,ensure_ascii=False)))
        # 单进程服务重启后不把中断任务误显示为仍在执行。
        from backend.domain import range_operation_confirmed
        for row in con.execute('SELECT id,body FROM records').fetchall():
            r=json.loads(row['body'])
            if r['status']!='reviewed':
                if r.get('conclusion') in ('校验有效','天平异常') and not range_operation_confirmed(r):
                    save(con,r)
                invalidated=[]
                for reading in r.get('readings',[]):
                    proof=reading.get('stability_evidence',{})
                    if proof.get('status')=='operator_confirmed':
                        reading['previous_stability_evidence']=proof.copy()
                        reading['stability_evidence']=dict(proof,status='requires_verification')
                        reading['confirmed']=False
                        invalidated.append(reading.get('candidate_id'))
                if invalidated:
                    save(con,r)
                    audit(con,None,'旧人工稳定证据需重新验证',r['id'],{'candidates':invalidated})
            if r['status']!='reviewed':
                from backend.domain import assess
                if r.get('conclusion')!=assess(r):
                    save(con,r)
            if r['status']=='analyzing':
                r.update(status='failed',stage='服务重启导致分析中断，请重新分析')
                save(con,r)
            if r.get('speech',{}).get('status')=='running':
                r['speech'].update(status='failed',message='服务重启导致语音转写中断，请重试')
                save(con,r)
            if r.get('identity_ocr',{}).get('status')=='running':
                r['identity_ocr'].update(status='failed',message='服务重启导致编号识别中断，请重试')
                save(con,r)
            if r.get('stability_review',{}).get('status')=='running':
                r['stability_review'].update(status='failed',message='服务重启导致稳定复查中断，请重试')
                save(con,r)

def save(con, record):
    if not record.get('identity_pending'):
        con.execute('INSERT INTO record_numbers(record_id) SELECT ? WHERE NOT EXISTS (SELECT 1 FROM record_numbers WHERE record_id=?)',(record['id'],record['id']))
    record['conclusion'] = __import__('backend.domain',fromlist=['assess']).assess(record)
    con.execute('INSERT OR REPLACE INTO records VALUES(?,?)',(record['id'],json.dumps(record,ensure_ascii=False)))

def get_record(con, ident):
    row=con.execute('SELECT body FROM records WHERE id=?',(ident,)).fetchone()
    return json.loads(row['body']) if row else None


def canonical_code(code,con=None):
    if con is None:
        with connect() as connection:return canonical_code(code,connection)
    row=con.execute('SELECT code FROM user_code_aliases WHERE old_code=?',(code,)).fetchone()
    return row['code'] if row else code

def public_user(user):
    with connect() as con:
        previous=[row['old_code'] for row in con.execute('SELECT old_code FROM user_code_aliases WHERE code=?',(user['code'],))]
    return {**{key:user[key] for key in ('code','name','role')},'previous_codes':previous}
