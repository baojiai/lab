"""Keep the two preset balances aligned with the lab device codes F001/F002.

Older deployments were seeded with TP001/TP002.  A preset is only touched when it
still carries the original placeholder unique number, so devices created by users
are never renamed or removed by this migration.
"""
import json

PRESETS=(('TP001','F001','DZTP2401567'),('TP002','F002','DZTP2401568'))

def _record_count(con,code):
    return con.execute("SELECT COUNT(*) FROM records WHERE json_extract(body,'$.balance.code')=?",(code,)).fetchone()[0]

def _rename_plan_key(con,old,new):
    old_key='plan:existing-'+old
    row=con.execute('SELECT body FROM settings WHERE key=?',(old_key,)).fetchone()
    if not row:return
    con.execute('DELETE FROM settings WHERE key=?',(old_key,))
    con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('plan:existing-'+new,row['body']))

def _point_plan_references(con,old,new):
    old_plan='existing-'+old
    new_plan='existing-'+new
    for row in con.execute('SELECT code,body FROM balances').fetchall():
        body=json.loads(row['body'])
        if body.get('plan_id')!=old_plan:continue
        body['plan_id']=new_plan
        con.execute('UPDATE balances SET body=? WHERE code=?',(json.dumps(body,ensure_ascii=False),row['code']))
    for row in con.execute('SELECT id,body FROM records').fetchall():
        body=json.loads(row['body'])
        if body.get('plan_id')!=old_plan:continue
        body['plan_id']=new_plan
        con.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(body,ensure_ascii=False),row['id']))

def _rename_records(con,old,new):
    for row in con.execute('SELECT id,body FROM records').fetchall():
        body=json.loads(row['body'])
        balance=body.get('balance') or {}
        if balance.get('code')!=old:continue
        balance['code']=new
        con.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(body,ensure_ascii=False),row['id']))

def migrate_preset_balances(con,audit):
    for old,new,unique in PRESETS:
        row=con.execute('SELECT body FROM balances WHERE code=?',(old,)).fetchone()
        if not row:continue
        body=json.loads(row['body'])
        if body.get('unique')!=unique:continue
        if con.execute('SELECT 1 FROM balances WHERE code=?',(new,)).fetchone():
            # A real device already uses the correct code.  Only drop the untouched
            # placeholder, and only when no record depends on it.
            if _record_count(con,old):continue
            con.execute('DELETE FROM balances WHERE code=?',(old,))
            plan='existing-'+old
            used=con.execute("SELECT COUNT(*) FROM balances WHERE json_extract(body,'$.plan_id')=?",(plan,)).fetchone()[0]
            linked=con.execute("SELECT COUNT(*) FROM records WHERE json_extract(body,'$.plan_id')=?",(plan,)).fetchone()[0]
            if not used and not linked:
                con.execute('DELETE FROM settings WHERE key=?',('plan:'+plan,))
            audit(con,None,'移除重复预置天平',old,{'kept':new})
            continue
        con.execute('UPDATE balances SET code=? WHERE code=?',(new,old))
        body['code']=new
        con.execute('UPDATE balances SET body=? WHERE code=?',(json.dumps(body,ensure_ascii=False),new))
        _rename_records(con,old,new)
        _rename_plan_key(con,old,new)
        _point_plan_references(con,old,new)
        audit(con,None,'修正预置天平编号',new,{'from':old,'to':new})
