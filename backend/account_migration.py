"""Correct the two initial staff codes without rewriting historical ownership."""
import json

CORRECTIONS=(('LY001','JY001','李一'),('LE002','JY002','李二'))

def migrate_operator_codes(con,audit,data):
    changes=[]
    for old,new,name in CORRECTIONS:
        source=con.execute('SELECT * FROM users WHERE code=?',(old,)).fetchone()
        if not source or source['name']!=name or source['role']!='operator':continue
        if con.execute('SELECT 1 FROM users WHERE code=? COLLATE NOCASE',(new,)).fetchone():
            raise ValueError(f'账号编号修正冲突：{new} 已存在，不能自动合并 {old}')
        con.execute('UPDATE users SET code=? WHERE code=?',(new,old))
        con.execute('DELETE FROM sessions WHERE code=?',(old,))
        con.execute('INSERT INTO user_code_aliases VALUES(?,?)',(old,new))
        audit(con,None,'修正初始操作人员编号',new,{'previous_code':old,'code':new,'name':name})
        changes.append((old,new))
    aliases=dict(con.execute('SELECT old_code,code FROM user_code_aliases').fetchall())
    active={row['code'] for row in con.execute("SELECT code FROM users WHERE active=1 AND role='operator'")}
    # Only re-evaluate an editable record when its preserved OCR proves the new ID.
    for row in con.execute('SELECT id,body FROM records').fetchall():
        r=json.loads(row['body']);expected=aliases.get(r['operator'])
        if not expected or expected not in active or r['status']=='reviewed' or r.get('identity_status')=='verified':continue
        persons={c['code'] for c in r.get('identity_ocr',{}).get('candidates',[]) if c['kind']=='person' and c.get('confirmed_by_frames')}
        if persons!={expected} or r.get('detected_operator')!=expected:continue
        before=r.get('identity_status');r['identity_status']='verified'
        from backend.domain import assess
        r['conclusion']=assess(r)
        r['identity_warnings']=[w for w in r.get('identity_warnings',[]) if not w.startswith(('视频人员编号','识别到人员编号'))]
        con.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(r,ensure_ascii=False),r['id']))
        audit(con,None,'按修正编号重新匹配已有人员证据',r['id'],{'before':before,'after':'verified','original_operator':r['operator'],'current_code':expected})
    if changes:
        path=data/'首次登录.txt'
        if path.is_file():
            lines=path.read_text(encoding='utf-8').splitlines(keepends=True)
            if lines and lines[0].startswith('初始账号：'):
                for old,new in changes:lines[0]=lines[0].replace(old,new)
                temporary=path.with_suffix('.tmp')
                temporary.write_text(''.join(lines),encoding='utf-8');temporary.replace(path)
