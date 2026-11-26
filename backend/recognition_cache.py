"""持久化纯视觉结果；不缓存账号匹配、仪器状态、结论或人工确认。"""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from backend.store import DATA

REVISION='rapidocr144-pad12-circle-unit-v1'
DISPLAY_REVISION=REVISION+'-upright-display'

def cache_key(image,revision):
    from backend.inference_runtime import image_key
    version,shape,dtype,digest=image_key(image,revision)
    return hashlib.sha256(json.dumps([version,shape,dtype]).encode()+digest).hexdigest()

class RecognitionCache:
    def __init__(self,path=None,limit=10000):
        self.path=Path(path) if path else DATA/'recognition-cache.sqlite3'
        self.limit=limit
    @contextmanager
    def connect(self):
        con=sqlite3.connect(self.path,timeout=30)
        try:
            con.execute('CREATE TABLE IF NOT EXISTS results(key TEXT PRIMARY KEY,body TEXT NOT NULL)')
            with con:yield con
        finally:con.close()
    def get(self,key):
        try:
            with self.connect() as con:row=con.execute('SELECT body FROM results WHERE key=?',(key,)).fetchone()
            return json.loads(row[0]) if row else None
        except (OSError,sqlite3.Error,ValueError):return None
    def put(self,key,body):
        try:
            with self.connect() as con:
                con.execute('INSERT OR REPLACE INTO results VALUES(?,?)',(key,json.dumps(body,ensure_ascii=False,allow_nan=False)))
                # 只保存有界结果；缓存故障不能影响主流程。
                count=con.execute('SELECT COUNT(*) FROM results').fetchone()[0]
                if count>self.limit:
                    con.execute('DELETE FROM results WHERE rowid IN (SELECT rowid FROM results ORDER BY rowid LIMIT ?)',(count-self.limit,))
        except (OSError,sqlite3.Error,ValueError):pass

cache=RecognitionCache()

def video_key(record):
    if not record.get('sha256') or not record.get('roi'):return None
    import cv2
    # 空载阈值依赖分度值和最小砝码；规则变更后重新构建稳定候选。
    from decimal import Decimal
    from backend.domain import stability_mode
    from backend.range_video import supported
    mode=stability_mode(record['balance'])
    revision=DISPLAY_REVISION+'-main-digits-v3-'+mode
    from backend import fixed_camera
    if fixed_camera.enabled():
        revision += '-fixed-camera-v1'
    payload=[revision,cv2.__version__,record['sha256'],record['roi'],record['balance']['division'],record['balance'].get('maximum'),
             str(min(Decimal(x['nominal']) for x in record['balance']['rules'])),
             bool(record['balance'].get('dual')),bool(supported(record['balance']))]
    return 'video:'+hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
