import json
import sqlite3

from backend.balance_migration import migrate_preset_balances

SCHEMA = '''
CREATE TABLE balances(code TEXT PRIMARY KEY,body TEXT);
CREATE TABLE records(id TEXT PRIMARY KEY,body TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY,body TEXT);
CREATE TABLE audit(id INTEGER PRIMARY KEY,at TEXT,actor TEXT,action TEXT,target TEXT,detail TEXT);
'''

def balance(code, unique):
    return dict(code=code, unique=unique, active=True, weight_group='FM2512920',
                rules=[dict(nominal='200', lower='199.9', upper='200.1')])

def connect():
    con = sqlite3.connect(':memory:')
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con

def noop(*args, **kwargs):
    pass

def test_legacy_presets_are_renamed_with_references():
    con = connect()
    con.execute('INSERT INTO balances VALUES(?,?)', ('TP001', json.dumps(balance('TP001', 'DZTP2401567'))))
    con.execute('INSERT INTO balances VALUES(?,?)', ('TP002', json.dumps(balance('TP002', 'DZTP2401568'))))
    con.execute('INSERT INTO records VALUES(?,?)', ('r1', json.dumps(dict(balance=dict(code='TP001'), plan_id='existing-TP001'))))
    con.execute('INSERT INTO settings VALUES(?,?)', ('plan:existing-TP001', json.dumps(dict(name='TP001 现有校验方案'))))
    migrate_preset_balances(con, noop)
    assert [row['code'] for row in con.execute('SELECT code FROM balances ORDER BY code')] == ['F001', 'F002']
    bodies = {row['code']: json.loads(row['body']) for row in con.execute('SELECT code,body FROM balances')}
    assert bodies['F001']['code'] == 'F001' and bodies['F002']['code'] == 'F002'
    record = json.loads(con.execute("SELECT body FROM records WHERE id='r1'").fetchone()['body'])
    assert record['balance']['code'] == 'F001' and record['plan_id'] == 'existing-F001'
    keys = [row['key'] for row in con.execute("SELECT key FROM settings WHERE key LIKE 'plan:%'")]
    assert keys == ['plan:existing-F001']
    migrate_preset_balances(con, noop)
    assert con.execute('SELECT COUNT(*) FROM balances').fetchone()[0] == 2

def test_duplicate_preset_is_removed_only_without_records():
    con = connect()
    con.execute('INSERT INTO balances VALUES(?,?)', ('TP002', json.dumps(balance('TP002', 'DZTP2401568'))))
    con.execute('INSERT INTO balances VALUES(?,?)', ('F002', json.dumps(dict(balance('F002', 'DZTP2401568'), plan_id='P-REAL'))))
    con.execute('INSERT INTO settings VALUES(?,?)', ('plan:existing-TP002', json.dumps(dict(name='TP002 现有校验方案'))))
    migrate_preset_balances(con, noop)
    assert [row['code'] for row in con.execute('SELECT code FROM balances')] == ['F002']
    assert not con.execute("SELECT 1 FROM settings WHERE key='plan:existing-TP002'").fetchone()

    con.execute('INSERT INTO balances VALUES(?,?)', ('TP001', json.dumps(balance('TP001', 'DZTP2401567'))))
    con.execute('INSERT INTO balances VALUES(?,?)', ('F001', json.dumps(dict(balance('F001', 'DZTP170911C'), plan_id='P-REAL'))))
    con.execute('INSERT INTO records VALUES(?,?)', ('r2', json.dumps(dict(balance=dict(code='TP001')))))
    migrate_preset_balances(con, noop)
    assert con.execute("SELECT 1 FROM balances WHERE code='TP001'").fetchone()
    assert json.loads(con.execute("SELECT body FROM records WHERE id='r2'").fetchone()['body'])['balance']['code'] == 'TP001'

def test_user_device_with_same_code_is_not_touched():
    con = connect()
    con.execute('INSERT INTO balances VALUES(?,?)', ('TP001', json.dumps(balance('TP001', 'REAL-UNIQUE'))))
    migrate_preset_balances(con, noop)
    assert json.loads(con.execute("SELECT body FROM balances WHERE code='TP001'").fetchone()['body'])['unique'] == 'REAL-UNIQUE'
