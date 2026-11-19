"""Stable human-facing record/report references, independent of mutable rowids."""
import json


def install_numbers(con):
    con.execute('CREATE TABLE IF NOT EXISTS record_numbers(sequence INTEGER PRIMARY KEY AUTOINCREMENT,record_id TEXT UNIQUE NOT NULL)')
    con.execute("INSERT INTO record_numbers(record_id) SELECT id FROM records WHERE id NOT IN (SELECT record_id FROM record_numbers) AND COALESCE(json_extract(body,'$.identity_pending'),0)=0 ORDER BY COALESCE(json_extract(body,'$.imported_at'),''),id")


def record_number(con,ident):
    row=con.execute('SELECT sequence FROM record_numbers WHERE record_id=?',(ident,)).fetchone()
    if not row:
        con.execute('INSERT OR IGNORE INTO record_numbers(record_id) VALUES(?)',(ident,))
        row=con.execute('SELECT sequence FROM record_numbers WHERE record_id=?',(ident,)).fetchone()
    return f'JL-{row[0]:06d}'


def report_number(con,filename):
    row=con.execute("SELECT id FROM audit WHERE action='导出PDF' AND json_extract(detail,'$.file')=? ORDER BY id LIMIT 1",(filename,)).fetchone()
    return f'BG-{row[0]:06d}' if row else None


def log_references(con,rows):
    for row in rows:
        try:detail=json.loads(row.get('detail') or '{}')
        except (ValueError,TypeError):detail={}
        if not isinstance(detail,dict):detail={}
        ids=[row['target']] if con.execute('SELECT 1 FROM records WHERE id=?',(row['target'],)).fetchone() else detail.get('records',[])
        row['record_links']=[{'id':ident,'number':record_number(con,ident)} for ident in ids]
        row['record_no']=row['record_links'][0]['number'] if len(ids)==1 else None
        if row['action'] in ('导出PDF','导出记录报告'):
            row['report_no']=report_number(con,detail.get('file'))
            row['report_kind']={'daily':'单日校验报告','range':'日期范围统计','inventory':'天平清单'}.get(detail.get('kind') or row.get('target'),'报告')
            row['report_file']=detail.get('file')
    return rows
