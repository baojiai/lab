"""Online SQLite snapshot plus the immutable files referenced by it."""
from datetime import datetime
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
import threading

lock=threading.Lock()

def digest(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):value.update(block)
    return value.hexdigest()

def referenced_files(database):
    files=set()
    with sqlite3.connect(database) as con:
        for (body,) in con.execute('SELECT body FROM records'):
            record=json.loads(body);files.add('videos/'+record['video'])
            for candidate in record.get('candidates',[]):
                if candidate.get('source')=='人工定位原视频证据':files.add(f"evidence/{record['id']}-{candidate['id']}.jpg")
            if record.get('review') and record['review'].get('signature'):files.add('signatures/'+record['review']['signature'])
        for (signature,) in con.execute('SELECT signature FROM users WHERE signature IS NOT NULL'):files.add('signatures/'+signature)
        for (detail,) in con.execute("SELECT detail FROM audit WHERE action='导出PDF'"):
            name=json.loads(detail).get('file')
            if name:files.add('reports/'+name)
    return files

def verify_backup(directory):
    directory=Path(directory).resolve()
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    for name,checksum in manifest['files'].items():
        path=(directory/name).resolve()
        if not path.is_relative_to(directory) or not path.is_file() or digest(path)!=checksum:raise ValueError('备份文件缺失或校验失败：'+name)
    with sqlite3.connect(directory/'lab.sqlite3') as con:
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('备份数据库完整性检查失败')
    if not (referenced_files(directory/'lab.sqlite3')|{'lab.sqlite3'}).issubset(manifest['files']):raise ValueError('备份清单缺少业务引用文件')
    return manifest

def create_backup(data,destination):
    data=Path(data).resolve();destination=Path(destination).resolve()
    if destination.is_relative_to(data):raise ValueError('备份位置不能位于业务数据目录内')
    with lock:
        out=destination/datetime.now().strftime('%Y%m%d-%H%M%S-%f');out.mkdir(parents=True,exist_ok=False)
        with sqlite3.connect(data/'lab.sqlite3') as source,sqlite3.connect(out/'lab.sqlite3') as target:source.backup(target)
        files=referenced_files(out/'lab.sqlite3')
        for folder in ('videos','evidence','reports','signatures'):(out/folder).mkdir()
        for name in files:
            source=(data/name).resolve()
            if not source.is_relative_to(data):raise ValueError('业务文件引用超出数据目录')
            if not source.is_file():raise ValueError('业务引用文件缺失：'+name)
            shutil.copy2(source,out/name)
        manifest={'created_at':datetime.now().astimezone().isoformat(),'files':{name:digest(out/name) for name in sorted(files|{'lab.sqlite3'})}}
        (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8');verify_backup(out)
        return out

def restore_backup(source,target):
    source=Path(source).resolve();target=Path(target).resolve();manifest=verify_backup(source)
    if target.exists():raise ValueError('恢复目标必须不存在；请先停服并另存原数据目录')
    if target.is_relative_to(source) or source.is_relative_to(target):raise ValueError('恢复目标不能与备份目录重叠')
    target.mkdir(parents=True)
    for folder in ('videos','evidence','reports','signatures'):(target/folder).mkdir()
    for name in manifest['files']:shutil.copy2(source/name,target/name)
    return target

def run_backup():
    from backend.store import DATA,ROOT,connect,audit,now
    try:
        path=create_backup(DATA,ROOT/'backups')
        updates={'last_success':now(),'last_path':str(path),'error':''}
    except Exception as exc:
        updates={'error':str(exc)}
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute("SELECT body FROM settings WHERE key='backup'").fetchone()
        config=json.loads(row['body']) if row else {'enabled':True,'interval_hours':24}
        config.update(updates)
        con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('backup',json.dumps(config,ensure_ascii=False)))
        audit(con,None,'自动备份失败' if updates.get('error') else '自动备份完成','backup',updates)
    return config

def start_scheduler(stop_event):
    from backend.store import DATA,ROOT,connect,audit,now
    def work():
        while not stop_event.wait(30):
            config={}
            try:
                with connect() as con:row=con.execute("SELECT body FROM settings WHERE key='backup'").fetchone()
                config=json.loads(row['body']) if row else {'enabled':True,'interval_hours':24}
                if not config.get('enabled',True):continue
                last=config.get('last_success')
                if last and (datetime.now().astimezone()-datetime.fromisoformat(last)).total_seconds()<config.get('interval_hours',24)*3600:continue
                result=run_backup()
                if result.get('error') and stop_event.wait(3600):break
            except Exception as exc:
                with connect() as con:
                    config['error']=str(exc)
                    con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('backup',json.dumps(config,ensure_ascii=False)))
                    audit(con,None,'自动备份失败','backup',{'error':str(exc)})
                if stop_event.wait(3600):break
    thread=threading.Thread(target=work,name='daily-backup',daemon=True);thread.start();return thread
