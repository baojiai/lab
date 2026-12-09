import os
from pathlib import Path
import copy
import json
import io
import tempfile
test_root=Path(__file__).resolve().parent.parent/'tmp'
test_root.mkdir(exist_ok=True)
os.environ['BALANCE_DATA']=tempfile.mkdtemp(prefix='balance-test-',dir=test_root)
os.environ['BALANCE_INITIAL_PASSWORD']='TestPassword123!'
os.environ['BALANCE_DISABLE_SCHEDULER']='1'
from fastapi.testclient import TestClient
from backend.main import app
from backend.store import connect, save, DATA
from backend.domain import grams, parse_reading, assess, StableCollector
from backend.vision import reading_from_lines
from PIL import Image
import pytest

def sample_video():
    root=Path(__file__).resolve().parent.parent
    name='295ed49aaa4dc37eadf402db4d0b7434.mp4'
    return root/name if (root/name).is_file() else root/'video'/name

def login(client,code):
    assert client.post('/api/login',json={'code':code,'password':'TestPassword123!'}).status_code==200


def test_create_personnel_rejects_duplicate_codes_without_updating_the_account():
    account={'code':'STAFF001','name':'测试人员','role':'operator','active':True,'password':'OriginalTestPassword123!'}
    with TestClient(app) as c:
        login(c,'admin')
        assert c.post('/api/users',json=account).status_code==201
        replacement=dict(account,name='重复账号',role='reviewer',active=False,password='ReplacementTestPassword123!')
        for code in (account['code'],account['code'].lower()):
            response=c.post('/api/users',json=dict(replacement,code=code))
            assert response.status_code==409
            assert '编号已存在' in response.json()['detail']
        assert c.put('/api/users/STAFF001',json=replacement).status_code==405
        users=[u for u in c.get('/api/users').json() if u['code'].upper()==account['code']]
        assert len(users)==1
        assert (users[0]['name'],users[0]['role'],users[0]['active'])==(account['name'],'operator',1)
        assert c.post('/api/login',json={'code':account['code'],'password':replacement['password']}).status_code==401
        assert c.post('/api/login',json={'code':account['code'],'password':account['password']}).status_code==200


def test_frontend_release_is_served_without_a_node_development_server():
    import re
    with TestClient(app) as c:
        response=c.get('/')
        assert response.status_code==200 and '/assets/' in response.text
        assert 'src="/app.js"' not in response.text
        script=re.search(r'<script[^>]+src="([^"]+)"',response.text).group(1)
        asset=c.get(script)
        assert asset.status_code==200 and 'javascript' in asset.headers['content-type']
        cards=c.get('/cards.html')
        assert cards.status_code==200 and 'JY001' in cards.text
        assert c.get('/api/me').status_code==401

def test_operator_can_register_balance_and_use_it_without_overwriting():
    import cv2
    import numpy as np
    from backend.identity import card_candidates,summarize,apply_identity_result
    with TestClient(app) as c:
        assert c.post('/api/balances',json={}).status_code==401
        login(c,'JY001')
        original=c.get('/api/balances').json()[0]
        body=copy.deepcopy(original)
        body.update(code='  zz009  ',unique='DZTP-NEW-009',weight_group='FM009')
        invalid=copy.deepcopy(body);invalid['rules'][0]['lower']='999'
        assert c.post('/api/balances',json=invalid).status_code==400
        assert c.post('/api/balances',json=body).status_code==400
        login(c,'QY001')
        group={'name':'登记测试砝码组','masses':[rule['nominal'] for rule in body['rules']]}
        assert c.put('/api/weight-groups/FM009',json=group).status_code==200
        login(c,'JY001')
        res=c.post('/api/balances',json=body)
        assert res.status_code==201,res.text
        created=res.json();assert created['code']=='ZZ009'
        duplicate=copy.deepcopy(body);duplicate['unique']='SHOULD-NOT-REPLACE'
        assert c.post('/api/balances',json=duplicate).status_code==409
        assert c.put('/api/balances/ZZ009',json=created).status_code==403
        assert next(b for b in c.get('/api/balances').json() if b['code']=='ZZ009')==created
        video=DATA/'new-balance-test.mp4'
        writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'mp4v'),10,(320,240))
        for _ in range(30):writer.write(np.full((240,320,3),180,dtype=np.uint8))
        writer.release()
        uploaded=c.post('/api/records',data={'balance':'ZZ009','auto_analyze':'false'},files={'file':('new.mp4',video.read_bytes(),'video/mp4')})
        assert uploaded.status_code==200,uploaded.text
        r=uploaded.json();assert r['balance']==created
        hits=[]
        for t in (0,.5):
            lines=[{'text':code,'confidence':.99,'box':[[0,0],[200,0],[200,80],[0,80]]} for code in ('ZZ009','JY001')]
            hits+=card_candidates(lines,t,544,{'JY001'},{'ZZ009':'ZZ009'})
        apply_identity_result(r,{'candidates':summarize(hits)},{'JY001'},{'ZZ009':'ZZ009'})
        assert r['balance_verified'] and r['identity_status']=='verified'
        login(c,'admin')
        edited=copy.deepcopy(created);edited['department']='检验二室'
        assert c.put('/api/balances/ZZ009',json=edited).status_code==200
        assert c.get('/api/records/'+r['id']).json()['balance']==created
        with connect() as con:assert con.execute("SELECT 1 FROM audit WHERE action='录入新天平' AND target='ZZ009'").fetchone()

def test_decimal_and_stability():
    assert grams('200042.4','mg')==grams('200.0424','g')
    assert parse_reading('200.01 mg')==('200.01','mg')
    with pytest.raises(ValueError): grams('NaN','g')
    c=StableCollector()
    assert all(c.feed(t,('0.000','g'),1) is None for t in [0,.5,1,1.5,2])
    result=[c.feed(t,('200.0000','g'),1) for t in [3,3.5,4,4.5,5,5.5,6]]
    assert sum(x is not None for x in result)==1
    assert c.feed(7,None) is None
    assert c.feed(7.5,('200','g'),1) is None
    c.feed(8,('0','g'),1)
    result=[c.feed(t,('200','g'),1) for t in [8.5,9,9.5,10,10.5]]
    assert result[-1] is not None
    c=StableCollector(zero_tolerance='.0002')
    assert c.feed(1,('0.0001','g'),1) is None
    result=[c.feed(t,('200.0424','g'),1) for t in [2,2.5,3,3.5,4]]
    assert result[-1] is not None

def test_separate_unit_boxes():
    lines=[{'text':'200.0424','confidence':.99,'box':[[0,0],[100,0],[100,25],[0,25]]},{'text':'g','confidence':.98,'box':[[115,0],[130,0],[130,25],[115,25]]}]
    assert reading_from_lines(lines)==(('200.0424','g'),.98)

def make_record(balance,ident='test1'):
    rows=[]
    for i,rule in enumerate(balance['rules']):
        for j in range(1,4):
            v=rule['nominal']
            rows.append(dict(rule_index=i,repeat=j,candidate_id=f'{i}-{j}',value=v,unit='g',timestamp=i*30+j*5,original={'value':v,'unit':'g'},confirmed=True,evidence_confirmed=True,range_confirmed=True))
    return dict(id=ident,status='confirming',identity_status='verified',balance_verified=True,operator='JY001',operator_name='李一',balance=balance,readings=rows,candidates=[dict(id=x['candidate_id'],timestamp=x['timestamp'],value=x['value'],unit=x['unit']) for x in rows],captured_at='2026-10-30T09:00',sha256='ab'*32,notes='无',checks={'clean':True,'level':True,'internal':'是'},review=None,duration=200,video='test.mp4',filename='test.mp4',size=100)

def test_pending_analysis_has_no_review_conclusion_or_attention_match():
    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code'] == 'F001')
        record = make_record(balance, 'analysis-conclusion')
        record.update(status='analyzing', readings=[], candidates=[])
        with connect() as con:
            save(con, record)
        path = '/api/records/analysis-conclusion'
        detail = client.get(path).raise_for_status().json()
        assert detail['analysis_pending'] and not detail['assessment_issues']
        for query in ('?summary=true', '?paginated=true'):
            result = client.get('/api/records'+query).raise_for_status().json()
            rows = result['items'] if isinstance(result, dict) else result
            assert next(row for row in rows if row['id']==record['id'])['analysis_pending']

        record.update(status='confirming', speech={'status':'running'})
        with connect() as con:
            save(con, record)
        assert client.get(path).raise_for_status().json()['analysis_pending']
        for query in ('?attention=true','?conclusion=过程无效'):
            assert record['id'] not in {row['id'] for row in client.get('/api/records'+query).raise_for_status().json()}

        record['speech']['status']='completed'
        with connect() as con:
            save(con, record)
        detail = client.get(path).raise_for_status().json()
        assert not detail['analysis_pending'] and detail['conclusion']=='天平异常'
        assert record['id'] in {row['id'] for row in client.get('/api/records?attention=true').raise_for_status().json()}


def test_workflow_permissions_lock_and_reports():
    with TestClient(app) as c:
        assert c.get('/api/records').status_code==401
        login(c,'JY001')
        assert c.put('/api/balances/F001',json={}).status_code in (403,422)
        balance=c.get('/api/balances').json()[0]
        r=make_record(balance)
        r['shooting_date_evidence'] = {'date': '2026-10-29', 'source': 'camera'}
        assert assess(r)=='校验有效'
        boundary=copy.deepcopy(r); boundary['readings'][0]['value']=balance['rules'][0]['upper']; assert assess(boundary)=='校验有效'
        boundary['readings'][0]['value']=str(float(balance['rules'][0]['upper'])+.00001); assert assess(boundary)=='天平异常'
        missing=copy.deepcopy(r);missing['readings'].pop();assert assess(missing)=='天平异常'
        mismatch=copy.deepcopy(r);mismatch['identity_status']='mismatch';assert assess(mismatch)=='身份不一致'
        with connect() as con: save(con,r)
        invalid={'rule_index':0,'repeat':1,'candidate_id':'nonexistent','value':'200','unit':'g','evidence_confirmed':True,'reason':'测试无证据修改'}
        assert c.put('/api/records/test1/reading',json=invalid).status_code==400
        assert c.post('/api/records/test1/submit').status_code==200
        assert c.put('/api/records/test1/notes',json={'notes':'提交后补充备注','clean':True,'level':True,'internal':'是'}).status_code==200
        assert c.post('/api/records/test1/review',json={'action':'confirm','opinion':'已核对证据','conclusion':'校验有效'}).status_code==403
        login(c,'QY001')
        assert c.post('/api/records/test1/review',json={'action':'return','opinion':'请核对第二次示值','conclusion':'校验有效','review_token':c.get('/api/records/test1').json()['review_token']}).status_code==200
        login(c,'JY001'); assert c.post('/api/records/test1/submit').status_code==200
        login(c,'admin')
        image=Image.new('RGB',(200,60),'white');buf=io.BytesIO();image.save(buf,format='PNG')
        assert c.post('/api/users/QY001/signature',files={'file':('signature.png',buf.getvalue(),'image/png')}).status_code==200
        login(c,'QY001')
        review={'action':'confirm','opinion':'已核对九次称量和视频证据','conclusion':'天平异常','review_token':c.get('/api/records/test1').json()['review_token']}
        assert c.post('/api/records/test1/review',json=review).status_code==400
        review['conclusion']='校验有效'
        assert c.post('/api/records/test1/review',json=review).status_code==200
        assert c.post('/api/records/test1/review',json=review).status_code==409
        for kind in ('daily','range','inventory'):
            res=c.get('/api/reports?kind='+kind)
            assert res.status_code==200,res.text
            assert res.content.startswith(b'%PDF')
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(res.content)); text=''.join(p.extract_text() for p in reader.pages)
            assert '电子天平' in text
            if kind=='daily': assert '2026-10-29' in text
            if kind=='range': assert '拍摄日期' in text and '2026-10-29' in text and '2026-10-30' not in text
        login(c,'JY001')
        assert c.get('/api/signature-preview').status_code==403
        assert c.get('/api/reports').status_code==403
        assert c.put('/api/records/test1/notes',json={'notes':'篡改','clean':True,'level':True,'internal':'是'}).status_code==409
        detail=c.get('/api/records/test1').json()
        assert detail['readings'][0]['original']['value']=='200'
        assert any(x['action']=='退回修改' for x in detail['audit'])
        exported=next(json.loads(x['detail'])['file'] for x in detail['audit'] if x['action']=='导出记录报告' and json.loads(x['detail'])['kind']=='daily')
        assert c.get('/api/report-files/'+exported).status_code==200
        login(c,'JY002')
        assert c.get('/api/report-files/'+exported).status_code==403

def test_pending_owner_edits_and_stale_review_protection():
    with TestClient(app) as c:
        login(c,'JY001');balance=c.get('/api/balances').json()[0]
        r=make_record(balance,'pending-edits')
        with connect() as con:save(con,r)
        assert c.post('/api/records/pending-edits/submit').status_code==200
        stale=c.get('/api/records/pending-edits').json()['review_token']
        notes={'notes':'提交后直接补充备注'}
        result=c.put('/api/records/pending-edits/notes',json=notes)
        assert result.status_code==200 and result.json()['status']=='pending'
        assert result.json()['notes']==notes['notes'] and result.json()['checks']==r['checks']
        assert 'checks_confirmation' not in result.json()
        assert c.put('/api/records/pending-edits/notes',json=notes | {'clean':False,'level':True,'internal':'是'}).status_code==409
        assert c.put('/api/records/pending-edits/date',json={'captured_at':'2026-10-30T09:30','reason':'提交后核对口述时间'}).status_code==409
        login(c,'JY002');assert c.put('/api/records/pending-edits/notes',json=notes).status_code==403
        login(c,'QY001');assert c.put('/api/records/pending-edits/notes',json=notes).status_code==403
        body={'action':'confirm','conclusion':'校验有效','opinion':'检查最新备注与时间','review_token':stale}
        assert c.post('/api/records/pending-edits/review',json=body).status_code==409
        body.pop('review_token');assert c.post('/api/records/pending-edits/review',json=body).status_code==409
        latest=c.get('/api/records/pending-edits').json()
        assert latest['notes']==notes['notes'] and latest['captured_at']==r['captured_at']
        body['review_token']=latest['review_token']
        login(c,'admin');image=Image.new('RGB',(200,60),'white');buf=io.BytesIO();image.save(buf,format='PNG')
        assert c.post('/api/users/QY001/signature',files={'file':('signature.png',buf.getvalue(),'image/png')}).status_code==200
        login(c,'QY001');assert c.post('/api/records/pending-edits/review',json=body).status_code==200
        login(c,'JY001');assert c.put('/api/records/pending-edits/notes',json=notes).status_code==409
        assert c.put('/api/records/pending-edits/date',json={'captured_at':'2026-10-30','reason':'复核后修改日期'}).status_code==409


def test_identity_and_evidence_guards():
    with TestClient(app) as c:
        login(c,'JY001'); b=c.get('/api/balances').json()[0]
        r=make_record(b,'mismatch');r['identity_status']='mismatch'
        with connect() as con:save(con,r)
        assert c.post('/api/records/mismatch/submit').status_code==409
        login(c,'JY002')
        assert c.post('/api/records/mismatch/submit').status_code==403
        assert c.post('/api/logout').status_code==200
        assert c.get('/api/me').status_code==401


def test_confirmed_video_mismatch_removes_provisional_upload(monkeypatch):
    import cv2
    import numpy as np
    from backend import main,vision
    from backend.identity import REJECTED_UPLOAD
    path=DATA/'identity-gate-input.mp4'
    writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),4,(320,240))
    assert writer.isOpened()
    for _ in range(16):writer.write(np.full((240,320,3),220,dtype=np.uint8))
    writer.release()
    box=[[0,0],[160,0],[160,80],[0,80]]
    monkeypatch.setattr(vision,'ocr',lambda image:[{'text':'JY002','confidence':.99,'box':box}])
    monkeypatch.setattr(main,'yolo_available',lambda:False)
    monkeypatch.setattr(main,'speech_available',lambda:False)
    with TestClient(app) as c:
        login(c,'JY001')
        upload=c.post('/api/records',data={'balance':'F001'},files={'file':('mismatch.mp4',path.read_bytes(),'video/mp4')})
        assert upload.status_code==200
        ident=upload.json()['id'];record_url='/api/records/'+ident
        assert c.get(record_url).status_code==409
        assert c.post(record_url+'/submit').status_code==409
        assert not (DATA/'videos'/f'{ident}.mp4').exists()
        assert all(row['id']!=ident for row in c.get('/api/records').json())
        with connect() as con:
            assert not con.execute('SELECT 1 FROM record_numbers WHERE record_id=?',(ident,)).fetchone()
            assert [x['action'] for x in con.execute('SELECT action FROM audit WHERE target=?',(ident,))]==[REJECTED_UPLOAD]
        login(c,'QY001')
        assert c.get(record_url).status_code==404


def test_reviewer_only_resolves_uncertain_identity_and_cannot_override_known_conflict(monkeypatch):
    from backend import main
    monkeypatch.setattr(main,'frame_at',lambda *args: object())
    with TestClient(app) as c:
        login(c,'JY001'); balance=c.get('/api/balances').json()[0]
        unknown=make_record(balance,'identity-awaiting-review')
        unknown.update(identity_status='unknown',identity_pending=True,balance_verified=False,status='identity_pending')
        conflict=make_record(balance,'legacy-contradictory-identity')
        conflict.update(detected_operator='JY002',status='pending')
        with connect() as con:save(con,unknown);save(con,conflict)
        body={'person':'JY001','balance':balance['code'],'timestamp':1,'reason':'复核视频中的编号证据'}
        assert c.get('/api/records/identity-awaiting-review').json()['record_no'] is None
        assert c.post('/api/records/identity-awaiting-review/identity',json=body).status_code==403
        login(c,'QY001')
        resolved=c.post('/api/records/identity-awaiting-review/identity',json=body)
        assert resolved.status_code==200 and resolved.json()['identity_confirmation']['source']=='reviewer'
        assert c.get('/api/records/identity-awaiting-review').json()['record_no'].startswith('JL-')
        url='/api/records/legacy-contradictory-identity'
        token=c.get(url).json()['review_token']
        review={'action':'confirm','conclusion':'校验有效','opinion':'复核样本','review_token':token}
        assert c.post(url+'/review',json=review).status_code==409
        conflict.update(status='reviewed',review={'name':'齐一','at':'2026-11-18T09:00','signature':None})
        with connect() as con:save(con,conflict)
        assert c.get('/api/reports?record_id='+conflict['id']).status_code==409

def test_real_mp4_upload_and_seek(monkeypatch):
    import cv2
    import numpy as np
    video=DATA/'input-test.mp4'
    writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'mp4v'),10,(320,240))
    for n in range(30):
        f=np.full((240,320,3),240,dtype=np.uint8)
        cv2.putText(f,'200.0000 g',(20,120),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,0,0),2)
        writer.write(f)
    writer.release()
    content=video.read_bytes()
    with TestClient(app) as c:
        login(c,'JY001')
        fields={'balance':'F001','auto_analyze':'false','captured_at':'2026-10-30T10:00'}
        invalid=c.post('/api/records',data=fields,files={'file':('bad.mp4',b'not video','video/mp4')})
        assert invalid.status_code==400
        res=c.post('/api/records',data=fields,files={'file':('actual.mp4',content,'video/mp4')})
        assert res.status_code==200,res.text
        r=res.json();ident=r['id']
        import hashlib
        assert r['sha256']==hashlib.sha256(content).hexdigest()
        assert r['captured_at']=='2026-10-30T10:00' and r['date_reason']==''
        assert 2.5<r['duration']<3.5
        assert c.get(f'/api/records/{ident}/frame?t=1').headers['content-type']=='image/jpeg'
        assert c.get(f'/api/records/{ident}/frame?t=999').status_code==400
        stream=c.get(f'/api/records/{ident}/video',headers={'Range':'bytes=0-99'})
        assert stream.status_code==206 and len(stream.content)==100
        unknown=c.post(f'/api/records/{ident}/submit')
        assert unknown.status_code==400
        login(c,'JY002')
        assert c.post(f'/api/records/{ident}/analyze',json={'roi':[0,0,1,1]}).status_code==403

        login(c,'JY001')
        from backend import main, speech, vision
        from backend.reports import measurement_time
        stages=[]
        def recognize_audio(*args):
            stages.append('speech')
            return [{'start':1,'end':2,'text':'2026年9月10日'}]
        def scan_cards(ident, *, early):
            assert early
            stages.append('cards')
        def finish_vision(ident):
            stages.append('weighing')
            vision.progress(ident,status='confirming',progress=100,stage='识别完成')
        monkeypatch.setattr(main,'yolo_available',lambda:True)
        monkeypatch.setattr(main,'speech_available',lambda:True)
        monkeypatch.setattr(main,'analyze',finish_vision)
        monkeypatch.setattr(main,'scan_record_cards',scan_cards)
        monkeypatch.setattr(speech,'transcribe_file',recognize_audio)
        auto=c.post('/api/records',data={'balance':'F001'},files={'file':('auto.mp4',content,'video/mp4')}).json()
        assert auto['status']=='analyzing' and auto['speech']['status']=='running'
        summary=c.get(f"/api/records/{auto['id']}").json()
        assert summary['status']=='confirming' and summary['speech']['status']=='completed'
        assert stages==['speech','cards','weighing']
        assert summary['captured_at']=='2026-09-10' and summary['date_evidence']['source']=='speech_auto'
        assert measurement_time(summary,{'timestamp':2.5})=='视频 2.5 秒'

def test_spoken_date_parsing_and_subtitles():
    from backend.speech import extract_dates,subtitles
    def seg(text,start=2,end=8):return {'text':text,'start':start,'end':end}
    rows=extract_dates([seg('今天是二零二六年九月十日，下午三点四十五分，开始校验。')])
    assert rows[0]['datetime']=='2026-09-10T15:45'
    assert extract_dates([seg('2026年9月10日')])[0]['datetime'] is None
    assert extract_dates([seg('2026年9月10日下午3点')])[0]['datetime']=='2026-09-10T15'
    assert extract_dates([seg('2026年2月30日上午9点30分')])==[]
    assert extract_dates([seg('9月10日今天下午3点')])==[]
    assert extract_dates([seg('2026年9月10日，25点70分')])[0]['datetime'] is None
    rows=extract_dates([seg('2026年9月10日',2,5),seg('上午九点半',6,10)])
    assert rows[0]['datetime']=='2026-09-10T09:30'
    assert rows[0]['timestamp']==2
    assert '00:00:02,000 --> 00:00:08,000' in subtitles([seg('测试<字幕>')],'srt')
    assert '&lt;字幕&gt;' in subtitles([seg('测试<字幕>')],'vtt')

def test_date_confirmation_and_speech_api(monkeypatch):
    from backend.speech import extract_dates
    import backend.main as main
    def fake_transcribe(ident):
        with connect() as con:
            from backend.store import get_record
            r=get_record(con,ident);segments=[{'start':12,'end':18,'text':'2026年9月10日上午9点30分'}]
            r['speech']={'status':'completed','segments':segments,'candidates':extract_dates(segments)};save(con,r)
    monkeypatch.setattr(main,'speech_available',lambda:True)
    monkeypatch.setattr(main,'transcribe_record',fake_transcribe)
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0]
        r=make_record(b,'speech-date');r['captured_at']='';r['date_confirmed']=False
        with connect() as con:save(con,r)
        assert c.post('/api/records/speech-date/submit').status_code==400
        assert c.post('/api/records/speech-date/speech').status_code==200
        r=c.get('/api/records/speech-date').json();candidate=r['speech']['candidates'][0]
        assert c.get('/api/records/speech-date/subtitles?format=srt').status_code==200
        assert c.get('/api/records/speech-date/subtitles?format=vtt').text.startswith('WEBVTT')
        body={'captured_at':'2026-09-10','reason':'回听确认日期','candidate_id':candidate['id']}
        assert c.put('/api/records/speech-date/date',json=body).json()['captured_at']=='2026-09-10'
        body.update(captured_at='2026-09-10T09:30',reference='utterance')
        response=c.put('/api/records/speech-date/date',json=body)
        assert response.status_code==200,response.text
        assert response.json()['captured_at']=='2026-09-10T09:30'
        assert response.json()['date_evidence']['source']=='speech'
        login(c,'JY002')
        assert c.put('/api/records/speech-date/date',json=body).status_code==403
        login(c,'JY001');assert c.post('/api/records/speech-date/submit').status_code==200
        assert c.put('/api/records/speech-date/date',json=body).status_code==409
        assert c.get('/api/records/speech-date').json()['status']=='pending'
        with connect() as con:
            locked=json.loads(con.execute("SELECT body FROM records WHERE id='speech-date'").fetchone()[0]);locked['status']='reviewed';save(con,locked)
        assert c.put('/api/records/speech-date/date',json=body).status_code==409

def test_real_sample_roi_contains_all_digits_and_unit():
    from backend.vision import preview_reading
    source=sample_video()
    if not source.exists():pytest.skip('客户示例视频未提供')
    bad=preview_reading(source,39,[.2916235689,.6747652044,.6804550256,.7592008766])
    assert bad['reading'] is None
    assert bad['warnings']
    good=preview_reading(source,39,[.1,.65,.9,.8])
    assert good['reading']=={'value':'200.0009','unit':'g'}
    assert good['confidence']>=.8

def test_saved_instrument_checks_do_not_confirm_identity():
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0]
        r=make_record(b,'checks-only');r.update(identity_status='unknown',balance_verified=False,checks={'clean':False,'level':False,'internal':'未确认'})
        with connect() as con:save(con,r)
        response=c.put('/api/records/checks-only/notes',json={'notes':'已核对仪器状态','clean':True,'level':True,'internal':'是'})
        assert response.status_code==200
        r=c.get('/api/records/checks-only').json()
        assert r['checks']=={'clean':True,'level':True,'internal':'是'}
        assert r['checks_confirmation']['by']=='JY001'
        assert r['checks_confirmation']['at']
        assert r['identity_status']=='unknown' and not r['balance_verified']
        assert c.post('/api/records/checks-only/submit').status_code==400

def test_card_ocr_keeps_unregistered_codes_and_checks_match():
    from backend.identity import card_candidates,summarize,apply_identity_result
    def line(code,height=70,conf=.99):return {'text':code,'confidence':conf,'box':[[100,400],[300,400],[300,400+height],[100,400+height]]}
    people={'JY001'};devices={'F001':'F001'}
    hits=[]
    for t in (18,18.5,19):hits+=card_candidates([line('JY099'),line('ID1',15),line('DZTP170911C',25)],t,544,people,devices)
    for t in (11,11.5,12):hits+=card_candidates([line('F099')],t,544,people,devices)
    options=summarize(hits)
    assert {x['code'] for x in options}=={'JY099','F099'}
    assert all(x['confirmed_by_frames'] for x in options)
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0]
        r=make_record(b)
    original=copy.deepcopy(r['readings'])
    apply_identity_result(r,{'status':'completed','candidates':options},people,devices)
    assert r['detected_operator']=='JY099' and r['detected_balance']=='F099'
    assert r['identity_status']=='mismatch' and not r['balance_verified']
    assert any('尚未' in w for w in r['identity_warnings'])
    assert r['readings']==original
    good=[]
    for t in (40,40.5):good+=card_candidates([line('JY001'),line('F001')],t,544,people,devices)
    apply_identity_result(r,{'candidates':summarize(good)},people,devices)
    assert r['identity_status']=='verified' and r['balance_verified']
    conflict=good+card_candidates([line('JY002')],50,544,people,devices)+card_candidates([line('JY002')],50.5,544,people,devices)
    r.pop('identity_confirmation',None)
    apply_identity_result(r,{'candidates':summarize(conflict)},people,devices)
    assert r['detected_operator'] is None and r['identity_status']=='unknown'

def test_independent_card_scan_preserves_readings_and_permissions(monkeypatch):
    import backend.main as main
    from backend.identity import apply_identity_result
    def fake_scan(ident):
        with connect() as con:
            from backend.store import get_record
            r=get_record(con,ident)
            options=[{'kind':'person','code':'JY001','confirmed_by_frames':True,'frames':3,'timestamp':45}, {'kind':'balance','code':'F001','confirmed_by_frames':True,'frames':3,'timestamp':40}]
            apply_identity_result(r,{'status':'completed','candidates':options},{'JY001'},{'F001':'F001'});save(con,r)
    monkeypatch.setattr(main,'scan_record_cards',fake_scan)
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0]
        r=make_record(b,'id-scan');r.update(identity_status='unknown',balance_verified=False)
        before=copy.deepcopy(r['readings'])
        with connect() as con:save(con,r)
        assert c.post('/api/records/id-scan/identity-ocr').status_code==200
        r=c.get('/api/records/id-scan').json()
        assert r['detected_operator']=='JY001' and r['detected_balance']=='F001'
        assert r['identity_status']=='verified' and r['balance_verified']
        assert r['readings']==before
        login(c,'JY002');assert c.post('/api/records/id-scan/identity-ocr').status_code==403
        with connect() as con:r['status']='reviewed';save(con,r)
        login(c,'JY001');assert c.post('/api/records/id-scan/identity-ocr').status_code==409

def test_registration_login_ocr_matching_and_duplicate_protection():
    from backend.store import verify
    from backend.identity import card_candidates,summarize,apply_identity_result
    with TestClient(app) as c:
        body={'code':'  jy009  ','name':' 新检验员 ','password':'NewStaffPass123!','confirm_password':'NewStaffPass123!'}
        response=c.post('/api/register',json=body)
        assert response.status_code==201,response.text
        assert response.json()['code']=='JY009' and response.json()['role']=='operator'
        assert 'password' not in response.text
        with connect() as con:
            u=dict(con.execute('SELECT * FROM users WHERE code="JY009"').fetchone())
            assert u['name']=='新检验员' and u['active']==1 and u['signature'] is None
            assert u['password']!=body['password'] and verify(body['password'],u['password'])
            assert con.execute('SELECT 1 FROM audit WHERE action="新人注册检验账号" AND actor="JY009"').fetchone()
        assert c.post('/api/register',json={**body,'code':'JY009'}).status_code==409
        assert c.post('/api/register',json={**body,'code':'ADMIN'}).status_code==409
        assert c.post('/api/login',json={'code':'jy009','password':body['password']}).status_code==200
        assert c.get('/api/me').json()['code']=='JY009'
        assert c.get('/api/users').status_code==403
        assert c.get('/api/reports').status_code==403
        b=c.get('/api/balances').json()[0]
        r=make_record(b);r.update(operator='JY009',operator_name='新检验员')
        lines=[{'text':'JY009','confidence':.99,'box':[[10,10],[200,10],[200,80],[10,80]]}]
        hits=card_candidates(lines,18,544,{'JY009'},{})+card_candidates(lines,18.5,544,{'JY009'},{})
        apply_identity_result(r,{'candidates':summarize(hits)},{'JY009'},{})
        assert r['detected_operator']=='JY009' and r['identity_status']=='verified'
        # 纯数字人员编号注册后也能被卡片OCR作为已登记编号识别。
        numeric=[{'text':'123456','confidence':.99,'box':[[10,10],[200,10],[200,80],[10,80]]}]
        assert card_candidates(numeric,20,544,{'123456'}, {})[0]['kind']=='person'

def test_registration_rejects_privilege_fields_invalid_input_and_secrets():
    import backend.main as main
    with TestClient(app) as c:
        body={'code':'JY010','name':'检验员','password':'SecretPass123!','confirm_password':'SecretPass123!'}
        for injected in ({'role':'admin'},{'active':True},{'signature':'other.png'}):
            response=c.post('/api/register',json={**body,**injected})
            assert response.status_code==422
            assert body['password'] not in response.text
        for changed in ({'confirm_password':'DifferentPass123!'},{'code':'不合法编号'},{'name':'  '},{'password':'short','confirm_password':'short'}):
            response=c.post('/api/register',json={**body,**changed})
            assert response.status_code==422
            assert body['password'] not in response.text
        with connect() as con:assert not con.execute('SELECT 1 FROM users WHERE code="JY010"').fetchone()
        address='testclient';previous=main._registration_attempts.get(address)
        try:
            import time
            main._registration_attempts[address]=[time.time()]*10
            assert c.post('/api/register',json=body).status_code==429
        finally:
            if previous is None:main._registration_attempts.pop(address,None)
            else:main._registration_attempts[address]=previous

def test_busy_circle_blocks_constant_reading_and_resets_stable_window():
    collector=StableCollector()
    for t in (0,.5,1,1.5,2,2.5):
        assert collector.feed(t,('200.0009','g'),.99,instrument_stable=False) is None
    assert collector.feed(3,('200.0009','g'),.99,instrument_stable=True) is None
    assert collector.feed(3.5,('200.0009','g'),.99,instrument_stable=True) is None
    assert collector.feed(4,('200.0009','g'),.99,instrument_stable=False) is None
    found=[collector.feed(t,('200.0009','g'),.99,instrument_stable=True) for t in (4.5,5,5.5,6,6.5)]
    assert all(x is None for x in found[:-1]) and found[-1]['timestamp']==6.5

def test_real_circle_presence_and_unit_recognition_regression():
    from backend.vision import preview_reading,frame_at,crop,read_display
    source=sample_video()
    if not source.exists():pytest.skip('客户视频未提供')
    tight=[.107,.676,.841,.753]
    busy=preview_reading(source,35,tight)
    assert busy['reading']=={'value':'200.0424','unit':'g'}
    assert busy['unit_recovered']
    assert busy['indicator']['status']=='present'
    assert not busy['eligible_for_stability_window'] and not busy['single_frame_is_measurement']
    wide=[.1,.65,.9,.8]
    assert read_display(crop(frame_at(source,37),wide))['indicator']['status']=='present'
    assert read_display(crop(frame_at(source,38),wide))['indicator']['status']=='absent'
    collector=StableCollector();found=[]
    for t in (37,37.5,38,38.5,39,39.5,40):
        result=read_display(crop(frame_at(source,t),wide))
        point=collector.feed(t,result['parsed'],result['confidence'],instrument_stable=result['indicator']['status']=='absent')
        if point:found.append(point)
    assert len(found)==1 and found[0]['timestamp']==39.5

def test_single_frame_manual_correction_when_ocr_missing(monkeypatch):
    import backend.main as main
    from backend.domain import reading_status
    with TestClient(app) as c:
        login(c,'JY001'); balance=c.get('/api/balances').json()[0]
        r=make_record(balance,'single-frame')
        r.update(readings=[],candidates=[],stability_policy='circle_absent_v1')
        with connect() as con:save(con,r)
        path='/api/records/single-frame'
        assert '/api/records/{ident}/evidence' not in app.openapi()['paths']
        assert c.post(path+'/evidence',json={'timestamp':1,'reason':'test'}).status_code in (404,405)
        calls=[]
        def observe(record,timestamp,roi):
            calls.append(timestamp)
            return dict(parsed=None,confidence=0,indicator={'status':'unknown'})
        monkeypatch.setattr(main,'read_evidence_frame',observe)
        payload=dict(rule_index=0,roi=[0,0,1,1],timestamp=.5,value=balance['rules'][0]['nominal'],
                     unit='g',review_token=c.get(path).json()['review_token'])
        assert c.post(path+'/roi-reading',json=payload).status_code==200
        result=c.get(path).json();row=result['readings'][0]
        assert calls==[.5] and row['original']['value'] is None
        assert row['value']==payload['value'] and row['stability_evidence']['status']=='manual_frame'
        assert reading_status(result,0,1)['state']=='confirmed'

def test_exact_cache_requires_identical_pixels_and_isolates_mutable_results():
    from backend.inference_runtime import ExactCache,image_key
    import numpy as np
    cache=ExactCache(2);a=np.zeros((10,10,3),dtype=np.uint8);b=a.copy();b[0,0,0]=1
    ka=image_key(a,'model1');kb=image_key(b,'model1')
    assert ka!=kb and ka!=image_key(a,'model2')
    cache.put(ka,{'lines':[{'text':'200.0009'}]})
    changed=cache.get(ka);changed['lines'][0]['text']='999'
    assert cache.get(ka)['lines'][0]['text']=='200.0009'
    assert cache.get(kb) is None
    cache.put(kb,{'result':2});cache.put('third',{'result':3})
    assert cache.get(ka) is None

def test_parallel_frame_processing_preserves_chronological_order():
    from backend.inference_runtime import ordered_map
    import time
    import threading
    barrier=threading.Barrier(4)
    completed=[]
    def process(i):
        if i<4:barrier.wait(timeout=5)
        time.sleep((3-i%4)*.005)
        completed.append(i)
        return i
    result=list(ordered_map(process,range(12),workers=4))
    assert result==list(range(12))
    assert completed!=result

def test_parallel_ocr_matches_serial_reference_on_real_key_frames():
    import importlib.util
    from backend.vision import frame_at,crop,read_display
    from backend.inference_runtime import ordered_map
    root=Path(__file__).resolve().parent.parent
    source=sample_video()
    if not source.exists():pytest.skip('客户视频未提供')
    spec=importlib.util.spec_from_file_location('serial_test_reference',root/'tests/fixtures/vision_serial_reference.py')
    reference=importlib.util.module_from_spec(spec);spec.loader.exec_module(reference)
    images=[crop(frame_at(source,t),[.1,.65,.9,.8]) for t in (35,37,37.5,39.5,95,148.5,206.5,251.5)]
    expected=[reference.read_display(image) for image in images]
    actual=list(ordered_map(read_display,images))
    assert actual==expected

def automatic_record(balance,ident='automatic'):
    r=make_record(balance,ident);r['stability_policy']='circle_absent_v1'
    for row,c in zip(r['readings'],r['candidates']):
        row.update(confirmed=False,evidence_confirmed=False)
        proof={'mode':'circle_absent','status':'verified','indicator':'absent','window_start':c['timestamp']-2,'window_end':c['timestamp'],'window_seconds':2}
        c.update(confidence=.99,stability_evidence=proof)
        row['stability_evidence']=copy.deepcopy(proof)
    return r

def test_automatic_acceptance_requires_complete_unambiguous_stable_evidence():
    from backend.acceptance import auto_accept_readings
    from backend.domain import assessment_issues
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
    r=automatic_record(b)
    assert auto_accept_readings(r)['accepted']==9
    assert assess(r)=='校验有效' and assessment_issues(r)==[]
    assert all(x['confirmation_source']=='automatic' for x in r['readings'])
    # 超限示值也自动采纳，不能用“自动”掩盖异常。
    r=automatic_record(b);r['readings'][0]['value']=r['candidates'][0]['value']='200.11'
    assert auto_accept_readings(r)['accepted']==9 and assess(r)=='天平异常'
    for mutate in (
        lambda r:r['candidates'][0].update(confidence=.79),
        lambda r:r['candidates'][0]['stability_evidence'].update(indicator='present'),
        lambda r:r['candidates'][0]['stability_evidence'].update(window_start=4),
        lambda r:r['candidates'][0]['stability_evidence'].update(status='unknown'),
        lambda r:r['readings'][0].update(value='123'),
    ):
        r=automatic_record(b);mutate(r)
        assert auto_accept_readings(r)['accepted']==8 and not r['readings'][0]['confirmed']
        assert assess(r)=='天平异常' and assessment_issues(r)
    r=automatic_record(b);r['candidates'].append(copy.deepcopy(r['candidates'][0]))
    assert auto_accept_readings(r)['accepted']==0
    r=automatic_record(b);r['identity_status']='unknown';auto_accept_readings(r)
    assert assess(r)=='过程无效'
    r=automatic_record(b);r['balance']['dual']=True
    for row in r['readings']:row['range_confirmed']=False
    assert auto_accept_readings(r)['accepted']==9 and assess(r)=='过程无效'

def test_double_range_confirmation_is_independent_of_reading_status():
    from backend.domain import assessment_issues

    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code'] == 'F002')
        record = make_record(balance, 'range-confirmation')
        assert assess(record) == '过程无效'
        assert assess(dict(record,status='reviewed')) == '校验有效'
        for row in record['readings']:
            row['range_confirmed'] = False
        with connect() as con:
            save(con, record)
        path = '/api/records/range-confirmation'
        before = client.get(path).raise_for_status().json()
        assert before['assessment_issues'] == ['检验人员需提供按下量程切换键的视频帧']
        assert all(status['state'] == 'confirmed' for status in before['reading_statuses'])
        assert not before['range_confirmed'] and before['conclusion'] == '过程无效'

        checks = {'notes': '无', 'clean': True, 'level': True, 'internal': '是'}
        assert client.put(path + '/notes', json=checks | {'range_confirmed': True}).status_code == 400
        client.put(path + '/notes', json=checks).raise_for_status()
        with connect() as con:
            from backend.store import get_record
            detected = get_record(con, record['id'])
            detected['range_evidence'] = {'status': 'verified', 'timestamp': 130, 'high_timestamp': 52}
            save(con, detected)
        after = client.get(path).raise_for_status().json()
        assert after['range_confirmed'] and after['conclusion'] == '校验有效'
        assert after['readings'] == before['readings']
        assert after['review_token'] != before['review_token']

        assert client.put(path + '/notes', json=checks | {'range_confirmed': False}).status_code == 400
        assert assessment_issues(client.get(path).raise_for_status().json()) == []
        assert client.put(path + '/range-frame', json={'timestamp':0}).status_code == 409
        client.post(path + '/submit').raise_for_status()


def test_operator_supplies_original_range_frame_before_review():
    import cv2
    import numpy as np
    import hashlib

    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code'] == 'F002')
        record = make_record(balance, 'range-frame-flow')
        record.update(range_evidence={'status':'unsupported'}, duration=2, video='switch.mp4')
        writer = cv2.VideoWriter(str(DATA/'videos'/record['video']), cv2.VideoWriter_fourcc(*'mp4v'), 5, (160, 120))
        assert writer.isOpened()
        for i in range(10):
            writer.write(np.full((120,160,3), i*20, dtype=np.uint8))
        writer.release()
        with connect() as con:
            save(con, record)
        path = '/api/records/range-frame-flow'
        endpoint = path+'/range-frame'
        assert client.post(path+'/submit').status_code == 409
        assert client.get(endpoint).status_code == 404
        assert client.put(endpoint,json={'timestamp':2}).status_code == 400
        preview = client.get(path+'/frame?t=1.2').raise_for_status().content
        client.put(endpoint,json={'timestamp':0}).raise_for_status()
        proof = client.put(endpoint,json={'timestamp':1.2}).raise_for_status().json()
        assert proof['by'] == 'JY001' and proof['timestamp'] == 1.2
        assert proof['sha256'] == hashlib.sha256(preview).hexdigest()
        assert client.get(endpoint).content == preview
        submitted = client.post(path+'/submit').raise_for_status().json()
        assert submitted['status']=='pending' and submitted['conclusion']=='校验有效'
        assert client.put(endpoint,json={'timestamp':0}).status_code == 409
        assert client.post(path+'/identity-ocr').status_code == 409
        login(client,'JY002')
        assert client.get(endpoint).status_code == 403
        login(client,'QY001')
        assert client.get(endpoint).content == preview
        assert client.put(endpoint,json={'timestamp':0}).status_code == 403
        token = client.get(path).json()['review_token']
        client.post(path+'/review',json={'action':'return','opinion':'请重新核对按键帧',
                                        'conclusion':'校验有效','review_token':token}).raise_for_status()
        login(client,'JY001')
        client.put(endpoint,json={'timestamp':0.4}).raise_for_status()
        assert client.get(endpoint).content != preview


def test_range_video_requires_sustained_marker_after_high_range():
    from backend.range_video import RangeObserver

    def line(text, left, top, width, height):
        return {'text': text, 'confidence': .95,
                'box': [[left, top], [left + width, top],
                        [left + width, top + height], [left, top + height]]}

    def display(value, unit, marker=None):
        lines = [line(value, 111, 23, 210, 60)]
        if marker is not None:
            lines.append(line(marker, 135, 88, 25, 16))
        return {'parsed': (value, unit), 'confidence': .95, 'lines': lines}

    observer = RangeObserver()
    for t in (0, .5, 1):
        observer.observe(t, display('20000.1', 'mg', 'R1'))
    assert observer.evidence()['status'] == 'not_found'
    for t in (2, 2.5, 3):
        observer.observe(t, display('100.0004', 'g'))
    for t in (4, 4.5, 5):
        observer.observe(t, display('20000.1', 'mg'))
    assert observer.evidence()['status'] == 'not_found'
    for t in (6, 7, 7.5):
        observer.observe(t, display('20000.1', 'mg', 'R:'))
    assert observer.evidence()['status'] == 'not_found'
    observer.observe(8, display('20000.1', 'mg', 'R1'))
    assert observer.evidence()['status'] == 'verified'
    assert observer.evidence()['timestamp'] == 7


def test_sartorius_lcd_recovers_only_visible_decimal_and_final_one():
    import numpy as np
    from backend.range_video import recover_decimal, recover_final_one

    image = np.full((100, 330, 3), 180, dtype=np.uint8)
    digits = {'text': '200002', 'box': [[50, 10], [260, 10], [260, 70], [50, 70]]}
    assert recover_decimal(image, digits) is None
    image[60:64, 120:125] = 30
    assert recover_decimal(image, digits) == '20.0002'

    digits = {'text': '2.000', 'box': [[80, 10], [240, 10], [240, 70], [80, 70]]}
    assert recover_final_one(image, digits) is None
    image[22:38, 252:258] = 30
    image[42:58, 251:257] = 30
    assert recover_final_one(image, digits) == '2.0001'
    image[38:42, 244:260] = 30
    assert recover_final_one(image, digits) is None

    def line(text, x, y, w, h):
        return {'text': text, 'confidence': .92, 'box': [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}

    lines = [line('2.000', 100, 20, 140, 60), line('1', 250, 30, 8, 38), line('g', 320, 45, 18, 24)]
    assert reading_from_lines(lines) == (None, 0)
    assert reading_from_lines(lines, prefer_display=True) == (('2.000', 'g'), .92)


def test_unit_visible_evidence_requires_the_weight_unit():
    from backend.acceptance import auto_accept_readings
    with TestClient(app) as client:
        login(client,'JY001')
        balance=next(x for x in client.get('/api/balances').json() if x['code']=='F001')
    r=automatic_record(dict(balance,stability_indicator='unit_visible'))
    r['stability_policy']='unit_visible_v1'
    for candidate in r['candidates']:
        candidate['stability_evidence'].update(mode='unit_visible',indicator='present')
    assert auto_accept_readings(r)['accepted']==9
    r['candidates'][0]['stability_evidence']['indicator']='unknown'
    assert auto_accept_readings(r)['accepted']==8


def test_partial_scan_accepts_individual_weighings_corroborated_by_speech():
    from backend.acceptance import auto_accept_readings
    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(x for x in client.get('/api/balances').json() if x['code'] == 'F001')
    record = automatic_record(balance)
    record['readings'] = record['readings'][:4]
    record['candidates'] = record['candidates'][:4]
    record['speech'] = {'weighing_calls': [
        {'timestamp': row['timestamp'], 'repeat': row['repeat'],
         'mass_g': balance['rules'][row['rule_index']]['nominal']}
        for row in record['readings']
    ]}
    assert auto_accept_readings(record)['accepted'] == 4
    assert record['readings'][3]['confirmed']
    record['speech']['weighing_calls'][3]['mass_g'] = None
    assert auto_accept_readings(record)['accepted'] == 3
    assert not record['readings'][3]['confirmed']
    assert assess(record) == '天平异常'
    record['candidates'].append(dict(record['candidates'][0], id='unassigned'))
    assert auto_accept_readings(record)['accepted'] == 0


def test_auto_verify_api_submit_and_locked_history():
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        r=automatic_record(b,'auto-api')
        timestamp = r['readings'][0]['timestamp']
        r['speech'] = {'status': 'completed', 'segments': [
            {'start': timestamp, 'end': timestamp + 1, 'text': '克 第一次称量'},
        ], 'weighing_calls': [{'timestamp': timestamp, 'repeat': 1, 'mass_g': '100'}]}
        with connect() as con:save(con,r)
        login(c,'JY002');assert c.post('/api/records/auto-api/auto-verify').status_code==403
        login(c,'JY001');res=c.post('/api/records/auto-api/auto-verify')
        assert res.status_code==200 and res.json()['automatic_verification']['accepted']==9
        assert res.json()['speech']['weighing_calls'][0]['mass_g'] is None
        assert c.get('/api/records/auto-api').json()['assessment_issues']==[]
        assert c.post('/api/records/auto-api/submit').json()['conclusion']=='校验有效'
        assert c.post('/api/records/auto-api/auto-verify').status_code==409
        assert c.get('/api/records/auto-api').json()['status']=='pending'
        locked=automatic_record(b,'auto-locked');locked['status']='reviewed'
        with connect() as con:save(con,locked)
        assert c.post('/api/records/auto-locked/auto-verify').status_code==409
        assert not c.get('/api/records/auto-locked').json()['readings'][0]['confirmed']

def test_persistent_cache_survives_reload_and_isolates_config(tmp_path):
    from backend.recognition_cache import RecognitionCache,video_key,cache_key
    import numpy as np
    cache=RecognitionCache(tmp_path/'vision.sqlite3',limit=2)
    image=np.zeros((12,16,3),dtype=np.uint8);key=cache_key(image,'revision1')
    cache.put(key,{'lines':[{'text':'200.0009'}]})
    other=RecognitionCache(cache.path,limit=2)
    loaded=other.get(key);loaded['lines'][0]['text']='changed'
    assert cache.get(key)['lines'][0]['text']=='200.0009'
    changed=image.copy();changed[0,0,0]=1
    assert cache_key(changed,'revision1')!=key and cache_key(image,'revision2')!=key
    other.put('second',{});other.put('third',{})
    assert other.get(key) is None
    r={'sha256':'a'*64,'roi':[.1,.6,.9,.8],'balance':{'division':'.1','rules':[{'nominal':'200'},{'nominal':'50'},{'nominal':'10'}]}}
    first=video_key(r);r['operator']='NEW001';r['balance']['code']='NEWBAL'
    assert video_key(r)==first
    r['roi'][0]=.11;assert video_key(r)!=first
    r['roi'][0]=.1;r['balance']['division']='.01';assert video_key(r)!=first

def test_reused_video_rechecks_identity_and_rules_without_inference(monkeypatch):
    import backend.vision as vision
    from backend.recognition_cache import video_key
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        r=automatic_record(b,'video-cache');r.update(roi=[.1,.6,.9,.8],sha256='ab'*32)
        card_lines=[{'text':text,'confidence':.99,'box':[[0,0],[200,0],[200,80],[0,80]]} for text in ('JY001','F001')]
        observations=[{'timestamp':t,'width':544,'lines':card_lines} for t in (1,1.5)]
        bundle={'candidates':r['candidates'],'diagnostics':{'sampled':400,'parsed_frames':300,'performance':{'elapsed_seconds':123}},'card_observations':observations}
        vision.disk_cache.put(video_key(r),bundle)
        r.update(readings=[],candidates=[],identity_status='unknown',balance_verified=False)
        with connect() as con:save(con,r)
        monkeypatch.setattr(vision.cv2,'VideoCapture',lambda *a:pytest.fail('cache hit must not decode or OCR'))
        vision.analyze(r['id'])
        result=c.get('/api/records/'+r['id']).json()
        assert result['automatic_verification']['accepted']==9 and result['conclusion']=='校验有效'
        assert result['ocr_diagnostics']['performance']['cache']=='video'
        # 同视频换操作账号，复用视觉结果也不能复用身份结论。
        changed=copy.deepcopy(r);changed.update(id='video-cache-mismatch',operator='JY002')
        with connect() as con:save(con,changed)
        vision.analyze(changed['id'])
        login(c,'JY002')
        result=c.get('/api/records/'+changed['id']).json()
        assert result['identity_status']=='mismatch' and result['conclusion']=='身份不一致'


def test_operator_read_scope_and_blank_manual_evidence(monkeypatch):
    import backend.main as main
    import numpy as np
    monkeypatch.setattr(main,'frame_at',lambda *a:np.full((240,320,3),180,dtype=np.uint8))
    monkeypatch.setattr(main,'read_display',lambda *args,**kwargs:{'indicator':{'status':'unknown'},'parsed':None,'confidence':0})
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0]
        r=make_record(b,'blank-proof');r['stability_policy']='circle_absent_v1'
        with connect() as con:save(con,r)
        body={'rule_index':0,'repeat':1,'candidate_id':'0-1','value':'200','unit':'g','evidence_confirmed':True,'reason':'blank proof regression'}
        assert c.put('/api/records/blank-proof/reading',json=body).status_code==400
        login(c,'JY002')
        assert not any(x['id']=='blank-proof' for x in c.get('/api/records').json())
        for suffix in ('','/video','/frame?t=1'):
            assert c.get('/api/records/blank-proof'+suffix).status_code==403
        login(c,'QY001')
        assert c.get('/api/records/blank-proof').status_code==200


def test_configurable_repeats_and_limit_messages():
    from backend.acceptance import auto_accept_readings
    from backend.domain import assessment_issues
    with TestClient(app) as c:
        login(c,'admin');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        for rule,n in zip(b['rules'],(1,2,3)):rule['repeats']=n
        configured=c.put('/api/balances/F001',json=b)
        assert configured.status_code==200
        r=automatic_record(configured.json(),'variable-repeats')
        r['readings']=[x for x in r['readings'] if x['repeat']<=b['rules'][x['rule_index']]['repeats']]
        ids={x['candidate_id'] for x in r['readings']}
        r['candidates']=[x for x in r['candidates'] if x['id'] in ids]
        assert auto_accept_readings(r)['accepted']==6 and assess(r)=='校验有效'
        r['readings'][0]['value']='999'
        assert assess(r)=='天平异常'
        assert any('超出上限' in x for x in assessment_issues(r))
        b['rules'][0]['repeats']=0
        assert c.put('/api/balances/F001',json=b).status_code==422
        for rule in b['rules']:rule['repeats']=3
        assert c.put('/api/balances/F001',json=b).status_code==200


def test_catalog_templates_preview_and_historical_snapshots():
    import cv2
    import numpy as np
    from pypdf import PdfReader
    with TestClient(app) as c:
        login(c,'admin')
        body={'name':'审查模板','title':'模板第一版','kind':'daily','orientation':'landscape','columns':['weighing','value','time','result'],'footer':'审查尾注','active':True}
        assert c.put('/api/templates/audit-template',json=body).status_code==200
        preview=c.post('/api/template-preview',json=body)
        assert preview.status_code==200 and 'inline' in preview.headers['content-disposition']
        document=PdfReader(io.BytesIO(preview.content));text=''.join(p.extract_text() for p in document.pages)
        assert '模板第一版' in text and '预览样本' in text
        assert float(document.pages[0].mediabox.width)>float(document.pages[0].mediabox.height)
        invalid=dict(body,columns=['value'])
        assert c.put('/api/templates/bad-template',json=invalid).status_code==422
        group={'name':'测试整盒','masses':['200','50','10'],'notes':'独立维护','active':True}
        assert c.put('/api/weight-groups/AUDIT-GROUP',json=group).status_code==200
        b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        b=dict(b,code='CATALOG01',weight_group='AUDIT-GROUP')
        assert c.post('/api/balances',json=b).status_code==201
        video=DATA/'catalog-upload.mp4';writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'mp4v'),5,(320,240))
        for _ in range(15):writer.write(np.full((240,320,3),180,dtype=np.uint8))
        writer.release();content=video.read_bytes()
        login(c,'JY001')
        fields={'balance':'CATALOG01','auto_analyze':'false','template_id':'audit-template'}
        uploaded=c.post('/api/records',data=fields,files={'file':('catalog.mp4',content,'video/mp4')})
        assert uploaded.status_code==200,uploaded.text
        r=uploaded.json();assert r['template']['title']=='模板第一版' and r['weight_group_snapshot']['name']=='测试整盒'
        assert c.put('/api/weight-groups/AUDIT-GROUP',json=group).status_code==403
        login(c,'admin');body['title']='模板第二版';body['active']=False
        assert c.put('/api/templates/audit-template',json=dict(body,base_version=1)).json()['version']==2
        group['active']=False
        assert c.put('/api/weight-groups/AUDIT-GROUP',json=group).status_code==200
        assert c.get('/api/records/'+r['id']).json()['template']['title']=='模板第一版'
        login(c,'JY001')
        assert c.post('/api/records',data=fields,files={'file':('catalog.mp4',content,'video/mp4')}).status_code==400


def test_record_numbers_are_stable_after_save_and_migration():
    from backend.numbering import install_numbers
    with TestClient(app) as c:
        login(c,'JY001');b=c.get('/api/balances').json()[0];r=make_record(b,'stable-number')
        with connect() as con:save(con,r);install_numbers(con)
        first=c.get('/api/records/stable-number').json()['record_no']
        assert first.startswith('JL-')
        assert c.put('/api/records/stable-number/notes',json={'notes':'修改后编号不变','clean':True,'level':True,'internal':'是'}).status_code==200
        with connect() as con:
            before=con.execute('SELECT MAX(sequence) FROM record_numbers').fetchone()[0];install_numbers(con)
            assert con.execute('SELECT MAX(sequence) FROM record_numbers').fetchone()[0]==before
        assert c.get('/api/records/stable-number').json()['record_no']==first
        listing=c.get('/api/records?paginated=true&limit=200').json()['items']
        assert next(x for x in listing if x['id']=='stable-number')['record_no']==first
        numbers=[x['record_no'] for x in listing if x['record_no']]
        assert len(set(numbers))==len(numbers)
        assert all(x.get('identity_pending') for x in listing if x['record_no'] is None)


def free_layout():
    return {'rows':4,'cols':3,'widths':[80,120,140],'heights':[30,20,25,35],'cells':[
        {'row':0,'col':0,'colspan':3,'text':'{{title}}','bold':True,'align':'center','font_size':18},
        {'row':1,'col':0,'text':'自定义仪器名称'},
        {'row':1,'col':1,'colspan':2,'text':'{{balance_code}} / {{record_no}}'},
        {'row':2,'col':0,'rowspan':2,'text':'合并两行'},
        {'row':2,'col':1,'colspan':2,'text':'{{reading_0_1_value}} / {{calibration_time}}'},
        {'row':3,'col':1,'text':'签名：'},
        {'row':3,'col':2,'text':'{{signature}}'}]}


def test_free_table_layout_roundtrip_render_and_invalid_spans():
    from pypdf import PdfReader
    from backend.catalog import ReportTemplate
    with TestClient(app) as c:
        login(c,'QY001')
        body={'name':'自由表格','title':'自由表格校验报告','kind':'daily','layout':free_layout()}
        saved=c.put('/api/templates/free-grid',json=body)
        assert saved.status_code==200,saved.text
        assert saved.json()['layout']['cells'][0]['bold'] is True
        assert next(t for t in c.get('/api/templates').json() if t['code']=='free-grid')['layout']==saved.json()['layout']
        result=c.post('/api/template-preview',json=body)
        assert result.status_code==200,result.text
        text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(result.content)).pages)
        assert all(value in text for value in ['自由表格校验报告','自定义仪器名称','合并两行','200 g','签名：'])
        assert '{{' not in text
        assert c.post('/api/template-preview?format=images',json=body).json()['pages']
        for mutate in [lambda l:l['cells'].append(dict(l['cells'][0])),lambda l:l['cells'].pop(),lambda l:l['cells'][0].update(colspan=4),lambda l:l['cells'][1].update(text='{{not_a_field}}')]:
            invalid=copy.deepcopy(body);mutate(invalid['layout'])
            assert c.put('/api/templates/invalid-grid',json=invalid).status_code==422
        login(c,'JY001')
        assert c.put('/api/templates/free-grid',json=body).status_code==403
        assert c.post('/api/template-preview',json=body).status_code==403


def test_free_table_uses_actual_record_data_without_changing_snapshot():
    from pypdf import PdfReader
    from backend.catalog import ReportTemplate
    with TestClient(app) as c:
        login(c,'QY001');b=c.get('/api/balances').json()[0];r=make_record(b,'grid-export')
        r.update(status='reviewed',template=ReportTemplate(name='冻结模板',title='历史自由表格',layout=free_layout()).model_dump(),review={'name':'齐一','signature':None,'opinion':'通过','at':'2026-11-17T10:00'})
        r['readings'][0].update(value='200.0012',unit='g')
        with connect() as con:save(con,r)
        response=c.get('/api/reports',params={'kind':'daily','record_id':r['id']})
        assert response.status_code==200,response.text
        text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
        assert '历史自由表格' in text and '200.0012 g' in text and '签名：' in text
        with connect() as con:assert json.loads(con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0])['template']==r['template']


def test_free_table_paginates_merged_rows_and_long_text():
    from pypdf import PdfReader
    layout={'rows':50,'cols':3,'widths':[80,120,140],'heights':[25]*50,'cells':[{'row':0,'col':0,'rowspan':50,'text':'跨页合并单元格'}]+[{'row':row,'col':col,'text':f'第{row+1}行数据'} for row in range(50) for col in (1,2)]}
    with TestClient(app) as c:
        login(c,'QY001')
        result=c.post('/api/template-preview',json={'name':'跨页合并','title':'跨页合并','layout':layout})
        assert result.status_code==200,result.text
        pdf=PdfReader(io.BytesIO(result.content))
        assert len(pdf.pages)>=2
        assert '第50行数据' in ''.join(page.extract_text() for page in pdf.pages)
        layout['cells'][0]['text']='长内容跨页测试。'*180+'最终内容保留'
        result=c.post('/api/template-preview',json={'name':'长内容合并','title':'长内容合并','layout':layout})
        assert result.status_code==200,result.text
        assert '最终内容保留' in ''.join(page.extract_text() for page in PdfReader(io.BytesIO(result.content)).pages)


def test_free_table_dynamic_sections_for_all_report_types_and_orientations():
    from pypdf import PdfReader
    with TestClient(app) as c:
        login(c,'QY001')
        for kind,field in [('daily','readings'),('range','records'),('inventory','balances')]:
            for orientation in ('portrait','landscape'):
                body={'name':'动态表格','title':'动态区块报告','kind':kind,'orientation':orientation,'layout':{'rows':3,'cols':1,'widths':[100],'heights':[30,20,20],'cells':[{'row':0,'col':0,'text':'{{title}}'},{'row':1,'col':0,'text':'{{'+field+'}}'},{'row':2,'col':0,'text':'{{footer}}'}]}}
                result=c.post('/api/template-preview',json=body)
                assert result.status_code==200,result.text
                text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(result.content)).pages)
                assert '动态区块报告' in text and '{{' not in text


def test_daily_export_preview_and_zip_use_selected_current_template_without_rewriting_records():
    from pypdf import PdfReader
    import zipfile
    with TestClient(app) as c:
        login(c,'QY001');b=copy.deepcopy(c.get('/api/balances').json()[0]);b['code']='EXPORTGRID'
        originals={}
        for n in (1,2):
            r=make_record(b,f'current-template-{n}')
            r.update(status='reviewed',template={'title':'记录原模板标题'},review={'name':'齐一','signature':None,'opinion':'复核通过','at':'2026-11-18T09:00'})
            with connect() as con:
                save(con,r);originals[r['id']]=con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0]
        body={'name':'刚修改的模板','title':'当前模板新标题','kind':'daily','layout':free_layout()}
        saved=c.put('/api/templates/current-export-grid',json=body).json()
        params={'kind':'daily','balance':b['code'],'template_id':saved['code'],'template_version':saved['version']}
        summary=c.get('/api/reports',params={**params,'preview':True})
        assert summary.status_code==200,summary.text
        assert summary.json()['template']=={'code':saved['code'],'name':saved['name'],'version':saved['version']}
        preview=c.get('/api/reports',params={**params,'render_preview':True})
        assert preview.status_code==200,preview.text
        text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(preview.content)).pages)
        assert '当前模板新标题' in text and '记录原模板标题' not in text and '自定义仪器名称' in text
        exported=c.get('/api/reports',params=params)
        assert exported.status_code==200,exported.text
        with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
            assert len(archive.namelist())==2
            for filename in archive.namelist():
                text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(archive.read(filename))).pages)
                assert '当前模板新标题' in text and '记录原模板标题' not in text
        original=c.get('/api/reports',params={'kind':'daily','record_id':'current-template-1','render_preview':True})
        assert '记录原模板标题' in ''.join(p.extract_text() for p in PdfReader(io.BytesIO(original.content)).pages)
        audit=c.get('/api/audit').json()
        row=next(row for row in audit if row['action']=='导出PDF' and json.loads(row['detail']).get('balance')==b['code'])
        assert json.loads(row['detail'])['template']['version']==saved['version']
        assert c.put('/api/templates/current-export-grid',json={**body,'title':'下一版模板','base_version':saved['version']}).status_code==200
        for extra in ({'preview':True},{'render_preview':True},{}):assert c.get('/api/reports',params={**params,**extra}).status_code==409
        with connect() as con:
            for ident,raw in originals.items():assert con.execute('SELECT body FROM records WHERE id=?',(ident,)).fetchone()[0]==raw


def test_unified_default_template_and_actual_image_preview():
    import base64
    from pypdf import PdfReader
    with TestClient(app) as c:
        login(c,'QY001')
        default=next(t for t in c.get('/api/templates').json() if t['code']=='default-daily')
        body={**default,'title':'默认模板可修改','column_titles':{'value':'实际测量示值'},'signature_label':'签名：','base_version':default['version']}
        body=copy.deepcopy(body)
        next(cell for cell in body['layout']['cells'] if cell['text']=='测量示值')['text']='实际测量示值'
        result=c.put('/api/templates/default-daily',json=body)
        assert result.status_code==200 and result.json()['version']==default['version']+1
        stale=c.put('/api/templates/default-daily',json={**body,'title':'旧窗口内容'})
        assert stale.status_code==409
        assert c.get('/api/template').json()['title']=='默认模板可修改'
        preview=c.post('/api/template-preview?format=images',json=body)
        assert preview.status_code==200,preview.text
        assert preview.json()['pages']
        image=Image.open(io.BytesIO(base64.b64decode(preview.json()['pages'][0].split(',',1)[1])))
        assert image.width>600 and image.height>600
        pdf=c.post('/api/template-preview',json=body)
        text=''.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages)
        assert '实际测量示值' in text and '签名：' in text and 'JL-预览' in text
        assert '测量时间' not in text and '校验时间' in text
        assert len(PdfReader(io.BytesIO(pdf.content)).pages)==len(preview.json()['pages'])
        assert c.put('/api/templates/default-daily',json={**body,'kind':'range'}).status_code==400


def test_legacy_current_template_is_migrated_once_and_matches_preview_and_export_layout():
    from backend.store import init
    from pypdf import PdfReader
    legacy={'name':'旧格式模板','kind':'daily','title':'旧模板保留标题','version':8,'active':True,'columns':['weighing','value','time','result'],'column_titles':{'value':'客户自定表头'},'footer':'旧尾注保留','orientation':'portrait','signature_label':'签字：'}
    with TestClient(app) as c:
        login(c,'QY001');b=c.get('/api/balances').json()[0];r=make_record(b,'legacy-layout-record')
        r.update(status='reviewed',template=copy.deepcopy(legacy),review={'name':'齐一','signature':None,'opinion':'通过','at':'2026-11-18T09:00'})
        with connect() as con:
            con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('template:legacy-layout',json.dumps(legacy)))
            save(con,r);raw=con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0]
        init();init()
        current=next(t for t in c.get('/api/templates').json() if t['code']=='legacy-layout')
        assert current['version']==9 and current['layout']['cols']==3
        assert not any('_time}}' in cell['text'] and 'reading_' in cell['text'] for cell in current['layout']['cells'])
        assert any(cell['text']=='客户自定表头' for cell in current['layout']['cells'])
        preview=c.post('/api/template-preview?format=images',json=current).json()
        assert preview['sample']['template']['layout']==current['layout']
        exported=c.get('/api/reports',params={'kind':'daily','record_id':r['id'],'template_id':current['code'],'template_version':9,'render_preview':True})
        assert exported.status_code==200,exported.text
        text=''.join(page.extract_text() for page in PdfReader(io.BytesIO(exported.content)).pages)
        assert all(value in text for value in ['客户自定表头','旧模板保留标题','旧尾注保留','签字：'])
        with connect() as con:assert con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0]==raw


def test_export_has_report_and_record_references():
    from pypdf import PdfReader
    with TestClient(app) as c:
        login(c,'QY001');b=c.get('/api/balances').json()[0];r=make_record(b,'numbered-export')
        r.update(status='reviewed',review={'name':'齐一','signature':None,'opinion':'复核通过','at':'2026-11-17T10:00:00'})
        with connect() as con:save(con,r)
        number=c.get('/api/records/numbered-export').json()['record_no']
        response=c.get('/api/reports',params={'kind':'daily','record_id':r['id']})
        assert response.status_code==200,response.text
        assert 'BG-' in response.headers['content-disposition']
        text=''.join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
        assert number in text and '报告编号：BG-' in text and '签名：' in text
        logs=c.get('/api/audit').json()
        exported=next(x for x in logs if x['action']=='导出PDF' and any(link['id']==r['id'] for link in x['record_links']))
        assert exported['report_no'].startswith('BG-') and exported['report_kind']=='单日校验报告'
        assert exported['record_links']==[{'id':r['id'],'number':number}]
        assert c.get('/api/report-files/'+exported['report_file']).status_code==200


def test_spoken_weighing_calls_correlate_and_block_conflicts():
    from backend.speech_calls import extract_calls,associate_calls
    calls=extract_calls([{'start':1,'end':3,'text':'两百克，第一次称量'},{'start':12,'end':14,'text':'第二次称量'},{'start':80,'end':83,'text':'五十克，第一次称量'}])
    assert [(x['mass_g'],x['repeat']) for x in calls]==[('200',1),('200',2),('50',1)]
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
    r=automatic_record(b);r['speech']={'weighing_calls':calls}
    associate_calls(r)
    assert r['readings'][0]['speech_evidence']['status']=='matched'
    r['readings'][0]['repeat']=3
    associate_calls(r)
    assert not r['readings'][0]['confirmed'] and assess(r)=='天平异常'


def test_legacy_manual_evidence_migration_preserves_locked_records():
    import json
    from backend.store import init,get_record
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
    for status in ('confirming','reviewed'):
        r=automatic_record(b,'legacy-'+status);r['status']=status;r['conclusion']='校验有效'
        r['readings'][0]['stability_evidence']['status']='operator_confirmed'
        with connect() as con:con.execute('INSERT OR REPLACE INTO records VALUES(?,?)',(r['id'],json.dumps(r)))
    init()
    with connect() as con:
        editable=get_record(con,'legacy-confirming');locked=get_record(con,'legacy-reviewed')
    assert editable['readings'][0]['stability_evidence']['status']=='requires_verification'
    assert editable['conclusion']=='天平异常'
    assert locked['readings'][0]['stability_evidence']['status']=='operator_confirmed'
    assert locked['conclusion']=='校验有效'


def test_verified_backup_restore_and_tamper_detection(tmp_path):
    import sqlite3,json
    from backend.backup import create_backup,verify_backup,restore_backup
    data=tmp_path/'source';data.mkdir()
    for folder in ('videos','reports','signatures','evidence'):(data/folder).mkdir()
    (data/'videos/video.mp4').write_bytes(b'original video')
    (data/'reports/daily-test.pdf').write_bytes(b'%PDF-original')
    (data/'signatures/sign.png').write_bytes(b'original signature')
    r={'id':'record','video':'video.mp4','candidates':[],'review':{'signature':'sign.png'}}
    with sqlite3.connect(data/'lab.sqlite3') as con:
        con.executescript('CREATE TABLE records(id TEXT,body TEXT);CREATE TABLE users(signature TEXT);CREATE TABLE audit(action TEXT,detail TEXT);')
        con.execute('INSERT INTO records VALUES(?,?)',('record',json.dumps(r)))
        con.execute('INSERT INTO users VALUES(?)',('sign.png',))
        con.execute('INSERT INTO audit VALUES(?,?)',('导出PDF',json.dumps({'file':'daily-test.pdf'})))
    out=create_backup(data,tmp_path/'backups')
    assert len(verify_backup(out)['files'])==4
    restored=restore_backup(out,tmp_path/'restored')
    assert (restored/'videos/video.mp4').read_bytes()==b'original video'
    with pytest.raises(ValueError):restore_backup(out,restored)
    (out/'videos/video.mp4').write_bytes(b'tampered')
    with pytest.raises(ValueError):verify_backup(out)
    with pytest.raises(ValueError):create_backup(data,data/'nested-backup')


def test_paged_records_keep_operator_scope_and_omit_large_diagnostics():
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        for index in range(3):
            r=make_record(b,'page-scope-'+str(index));r['ocr_diagnostics']={'samples':['large']};r['operator']='JY002' if index==2 else 'JY001'
            with connect() as con:save(con,r)
        page=c.get('/api/records',params={'paginated':'true','limit':1,'operator':'JY001'}).json()
        assert len(page['items'])==1 and page['total']>=2
        assert page['items'][0]['operator']=='JY001' and 'ocr_diagnostics' not in page['items'][0]
        assert c.get('/api/records?paginated=true&operator=JY002').json()['total']==0
        assert c.get('/api/records?paginated=true&limit=99999').status_code==422
        assert c.get('/api/backups').status_code==403
        login(c,'admin')
        assert c.put('/api/backups',json={'enabled':True,'interval_hours':24}).status_code==200
        assert c.get('/api/backups').json()['interval_hours']==24
        assert c.put('/api/backups',json={'enabled':True,'interval_hours':0}).status_code==422


def test_record_list_orders_by_upload_time_before_pagination():
    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code']=='F001')
        fixtures = [
            ('new-calibration', '2090-07-04 15:30', '2090-08-01T12:00:00+08:00'),
            ('earlier-calibration', '2090-07-04T14:30', '2090-08-03T12:00:00+08:00'),
            ('later-upload', '2090-07-03', '2090-08-02T11:00:00+08:00'),
            ('earlier-upload', '2090-07-03', '2090-08-02T12:00:00+10:00'),
            ('old-calibration', '2090-07-02', '2090-08-04T12:00:00+08:00'),
            ('unknown-calibration', None, '2090-08-05T12:00:00+08:00'),
        ]
        with connect() as con:
            for ident, calibration, uploaded in fixtures:
                record = make_record(balance, f'calibration-order-{ident}')
                record.update(operator_name='日期排序测试', captured_at='2089-01-01' if calibration else '',
                              imported_at=uploaded, speech={'candidates':[{'datetime':calibration}]} if calibration else {})
                save(con, record)
        expected = [f'calibration-order-{ident}' for ident in (
            'unknown-calibration', 'old-calibration', 'earlier-calibration',
            'later-upload', 'earlier-upload', 'new-calibration',
        )]
        params = {'operator':'日期排序测试', 'summary':'true'}
        rows = client.get('/api/records', params=params).raise_for_status().json()
        assert [row['id'] for row in rows] == expected
        for offset in range(0, len(expected), 2):
            page = client.get('/api/records', params=params | {
                'paginated':'true', 'limit':2, 'offset':offset
            }).raise_for_status().json()
            assert page['total'] == len(expected)
            assert [row['id'] for row in page['items']] == expected[offset:offset+2]


def test_record_date_filters_use_video_time_and_preserve_original_timestamps():
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        for index,stamp in enumerate(['2098-01-02T00:00:00+08:00','2098-01-02T23:59:59+08:00','2098-01-03T00:00:00+08:00']):
            r=make_record(b,'upload-date-filter-'+str(index));r.update(imported_at='2099-02-03T12:34:56+08:00',captured_at='1999-12-31',speech={'candidates':[{'date':stamp[:10],'datetime':stamp[:16]}]})
            with connect() as con:save(con,r)
        for paginated in (False,True):
            result=c.get('/api/records',params={'start':'2098-01-02','end':'2098-01-02','paginated':str(paginated).lower()}).json()
            rows=result['items'] if paginated else result
            assert {r['id'] for r in rows}=={'upload-date-filter-0','upload-date-filter-1'}
            assert all(r['captured_at']=='1999-12-31' for r in rows)
            assert {r['imported_at'] for r in rows}=={'2099-02-03T12:34:56+08:00'}
            assert {r['calibration_time'] for r in rows}=={'2098-01-02T00:00','2098-01-02T23:59'}
        assert c.get('/api/records',params={'start':'1999-12-31','end':'1999-12-31','paginated':'true'}).json()['total']==0
        r['status']='reviewed'
        with connect() as con:save(con,r);before=con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0]
        result=c.get('/api/records/'+r['id']).json()
        assert result['calibration_time']=='2098-01-03T00:00'
        assert result['captured_at']=='1999-12-31'
        with connect() as con:assert con.execute('SELECT body FROM records WHERE id=?',(r['id'],)).fetchone()[0]==before


def test_reviewer_audit_only_contains_reviewer_review_and_export_work():
    from backend.store import audit
    with TestClient(app) as c:
        with connect() as con:
            for actor,action in [('QY001','复核确认并锁定'),('QY001','退回修改'),('QY001','导出PDF'),('QY001','导出记录报告'),('QY001','登录'),('JY001','上传校验视频'),('JY001','提交复核'),('JY001','导出PDF'),('admin','导出PDF'),('system','语音转写完成')]:
                audit(con,{'code':actor},action,'reviewer-audit-filter',{})
            # System activity must not crowd the relevant older rows out of the limit.
            for _ in range(501):audit(con,None,'分析完成','reviewer-audit-noise',{})
        login(c,'QY001');rows=c.get('/api/audit').json()
        filtered=[row for row in rows if row['target']=='reviewer-audit-filter']
        assert {row['action'] for row in filtered}=={'复核确认并锁定','退回修改','导出PDF'}
        assert all(row['actor']=='QY001' for row in filtered)
        assert all(row['action'] in {'复核确认并锁定','退回修改','导出PDF','导出记录报告','补核双量程切换'} for row in rows)
        assert len(rows)<=500
        login(c,'admin');admin_rows=c.get('/api/audit').json()
        assert all(row['action'] in {'提交复核','复核确认并锁定','退回修改','拒绝身份不一致视频'} for row in admin_rows)
        with connect() as con:assert con.execute("SELECT COUNT(*) FROM audit WHERE target='reviewer-audit-noise'").fetchone()[0]==501
        login(c,'JY001');assert c.get('/api/audit').status_code==403


def test_admin_audit_exposes_only_process_milestones_and_truthful_results():
    from backend.store import audit
    with TestClient(app) as c:
        with connect() as con:
            for actor,action,detail in [('JY001','提交复核',{}),('QY001','复核确认并锁定',{'conclusion':'校验有效'}),('QY001','复核确认并锁定',{'conclusion':'天平异常'}),('QY001','复核确认并锁定',{'conclusion':'过程无效'}),('QY001','退回修改',{}),('JY001','确认或修正示值',{'secret':'should-not-show'}),('QY001','导出PDF',{})]:
                audit(con,{'code':actor},action,'admin-workflow-log',detail)
            for _ in range(501):audit(con,None,'语音转写完成','admin-workflow-noise',{})
        login(c,'admin');rows=c.get('/api/audit').json()
        milestones=[row for row in rows if row['target']=='admin-workflow-log']
        assert len(milestones)==5
        assert all('detail' not in row for row in rows)
        assert all(row['action'] in {'提交复核','复核确认并锁定','退回修改','拒绝身份不一致视频'} for row in rows)
        assert all(row['record_no'] is None and row['record_links']==[] for row in rows if row['action']=='拒绝身份不一致视频')
        assert any('检验人员李一 JY001 提交复核' in row['summary'] and row['record_no'].startswith('JL-') for row in milestones)
        assert any('复核通过' in row['summary'] for row in milestones if row['conclusion']=='校验有效')
        assert all('复核通过' not in row['summary'] for row in milestones if row['conclusion'] in ('天平异常','过程无效'))
        with connect() as con:assert con.execute("SELECT COUNT(*) FROM audit WHERE target='admin-workflow-noise'").fetchone()[0]==501


def test_device_preview_recognizes_registered_cards_and_enforces_permissions(monkeypatch):
    import backend.main as main
    import cv2,numpy as np
    monkeypatch.setattr(main,'ocr',lambda image:[{'text':'BALANCE: F001','confidence':.99,'box':[[0,0],[250,0],[250,80],[0,80]]}])
    image=cv2.imencode('.jpg',np.full((240,320,3),180,dtype=np.uint8))[1].tobytes()
    with TestClient(app) as c:
        login(c,'JY001')
        response=c.post('/api/device-preview',data={'timestamp':'2'},files={'file':('frame.jpg',image,'image/jpeg')})
        assert response.status_code==200 and response.json()['codes']==['F001']
        assert c.post('/api/device-preview',files={'file':('bad.jpg',b'bad','image/jpeg')}).status_code==400
        login(c,'QY001')
        assert c.post('/api/device-preview',files={'file':('frame.jpg',image,'image/jpeg')}).status_code==403


@pytest.mark.parametrize('dark',[False,True])
def test_manual_evidence_rejects_dark_screen_and_duplicate_plateau(monkeypatch,dark):
    import backend.main as main
    import numpy as np
    frame=np.zeros((240,320,3),dtype=np.uint8) if dark else np.tile(np.arange(320,dtype=np.uint8),(240,1))[:,:,None].repeat(3,axis=2)
    monkeypatch.setattr(main,'frame_at',lambda *a:frame)
    monkeypatch.setattr(main,'read_display',lambda *args,**kwargs:{'indicator':{'status':'absent'},'parsed':('200','g'),'confidence':.99})
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        r=make_record(b,'proof-boundary-'+str(dark));r['roi']=[0,0,1,1]
        with connect() as con:save(con,r)
        response=c.put('/api/records/'+r['id']+'/reading',json={'rule_index':0,'repeat':1,'candidate_id':'0-1','value':'200','unit':'g','evidence_confirmed':True,'reason':'verify distinct visual evidence'})
        assert response.status_code==400
        assert ('偏暗' if dark else '回零') in response.json()['detail']


def test_basic_balance_can_be_saved_without_calibration_plan():
    from backend.domain import assessment_issues
    with TestClient(app) as c:
        login(c,'JY001')
        basic={'code':'BASIC01','unique':'ASSET-BASIC01','brand':'示例品牌','model':'MODEL-A','department':'检验室A','location':'台面1','maximum':'220','division':'0.1','correction':'手动触发','notes':'仅登记设备'}
        response=c.post('/api/balances',json=basic)
        assert response.status_code==201,response.text
        b=response.json();assert b['rules']==[] and b['weight_group']=='' and b['model']=='MODEL-A'
        assert not any(g['code']=='' for g in c.get('/api/weight-groups').json())
        assert c.post('/api/balances',json=basic).status_code==409
        bad=dict(basic,code='BASIC02');bad.pop('model')
        assert c.post('/api/balances',json=bad).status_code==422
        bad=dict(basic,code='BASIC03',dual=True)
        assert c.post('/api/balances',json=bad).status_code==422
        bad.update(maximum='120 / 41',division='0.1 / 0.01')
        assert c.post('/api/balances',json=bad).status_code==201
        blocked=c.post('/api/records',data={'balance':'BASIC01'},files={'file':('not-used.mp4',b'not video','video/mp4')})
        assert blocked.status_code==400 and '校验方案' in blocked.json()['detail']
        r=make_record(b,'unconfigured-record')
        with connect() as con:save(con,r)
        assert assess(r)=='过程无效' and any('校验方案' in issue for issue in assessment_issues(r))
        assert c.get('/api/records/'+r['id']).status_code==200
        assert c.post('/api/records/'+r['id']+'/submit').status_code==400
        assert c.post('/api/records/'+r['id']+'/analyze',json={'roi':[0,0,1,1]}).status_code==400
        assert c.put('/api/calibration-plans/forbidden',json={}).status_code in (403,422)


def test_plan_assignment_versions_and_equipment_edit_keep_record_snapshots(monkeypatch):
    import backend.main as main
    monkeypatch.setattr(main,'analyze',lambda ident:None)
    with TestClient(app) as c:
        login(c,'admin');legacy=next(b for b in c.get('/api/balances').json() if b['code']=='F001')
        assert any(p['code']=='existing-F001' for p in c.get('/api/calibration-plans').json())
        plan={'name':'独立单量程方案','dual':False,'weight_group':legacy['weight_group'],'rules':legacy['rules'],'active':True}
        assert c.put('/api/calibration-plans/PLAN-A',json=plan).json()['version']==1
        basic={'code':'BASIC04','unique':'ASSET-BASIC04','brand':'示例品牌','model':'MODEL-B','department':'检验室B','maximum':'220','division':'0.1'}
        assert c.post('/api/balances',json=basic).status_code==201
        assigned=c.put('/api/balances/BASIC04/plan',json={'plan_id':'PLAN-A'})
        assert assigned.status_code==200 and assigned.json()['plan_version']==1
        b=assigned.json();r=make_record(b,'plan-snapshot')
        with connect() as con:save(con,r)
        too_wide=copy.deepcopy(plan);too_wide['rules'][0]['upper']='200.2000'
        assert c.put('/api/calibration-plans/PLAN-A',json=too_wide).status_code==422
        plan['rules'][0]['upper']='200.0900'
        assert c.put('/api/calibration-plans/PLAN-A',json=plan).json()['version']==2
        master=next(x for x in c.get('/api/balances').json() if x['code']=='BASIC04')
        assert master['plan_version']==1 and master['rules'][0]['upper']!='200.0900'
        assert c.put('/api/balances/BASIC04/plan',json={'plan_id':'PLAN-A'}).json()['plan_version']==2
        snapshot=c.get('/api/records/plan-snapshot').json()['balance']
        assert snapshot['plan_version']==1 and snapshot['rules'][0]['upper']!='200.0900'
        master=next(x for x in c.get('/api/balances').json() if x['code']=='BASIC04');master['notes']='仅更新设备备注'
        edited=c.put('/api/balances/BASIC04',json=master).json()
        assert edited['rules']==master['rules'] and edited['plan_version']==2
        master.update(dual=True,maximum='120 / 41',division='0.1 / 0.01')
        changed=c.put('/api/balances/BASIC04',json=master)
        assert changed.status_code==200 and changed.json()['rules']==[]
        assert c.put('/api/balances/BASIC04/plan',json={'plan_id':'PLAN-A'}).status_code==400
        plan['active']=False
        assert c.put('/api/calibration-plans/PLAN-A',json=plan).status_code==200
        assert c.put('/api/balances/BASIC01/plan',json={'plan_id':'PLAN-A'}).status_code==400
        login(c,'JY001')
        assert c.put('/api/balances/BASIC01/plan',json={'plan_id':'PLAN-A'}).status_code==403


def test_weight_group_edits_protect_required_masses_and_keep_the_bound_version():
    from backend.main import upload_configuration
    from backend.store import init
    with TestClient(app) as c:
        login(c,'QY001')
        baseline=next(b for b in c.get('/api/balances').json() if b['code']=='F001')
        path='/api/weight-groups/PPT-GROUP'
        group={'name':'验收砝码组','masses':['200','50','10']}
        assert c.put(path,json=group).json()['version']==1
        plan={'name':'PPT 单量程方案','weight_group':'PPT-GROUP','rules':baseline['rules']}
        assert c.put('/api/calibration-plans/PPT-PLAN',json=plan).json()['weight_group_version']==1
        equipment=dict(code='PPT-BAL',unique='PPT-ASSET',brand='测试',model='示例',department='实验室',maximum='220',division='0.1',plan_id='PPT-PLAN')
        assert c.post('/api/balances',json=equipment).json()['weight_group_version']==1
        conflict=c.put(path,json=dict(group,masses=['200','50']))
        assert conflict.status_code==409 and 'PPT-BAL' in conflict.json()['detail'] and '10 g' in conflict.json()['detail']
        assert c.put(path,json=dict(group,name='只修改砝码组名称')).json()['version']==2
        init()
        with connect() as con:
            snapshot,group_snapshot=upload_configuration(con,'PPT-BAL',True)
            assert snapshot['weight_group_version']==1 and group_snapshot['name']=='验收砝码组'
        assert c.put('/api/calibration-plans/PPT-PLAN',json=plan).json()['weight_group_version']==2
        linked=c.put('/api/balances/PPT-BAL/plan',json={'plan_id':'PPT-PLAN'}).json()
        assert linked['plan_version']==2 and linked['weight_group_version']==2


def test_existing_plan_is_materialized_before_self_assignment():
    with TestClient(app) as c:
        login(c,'admin')
        b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        b.update(code='LEGACY07',unique='ASSET-LEGACY07',plan_id='',plan_version=0)
        created=c.post('/api/balances',json=b)
        assert created.status_code==201
        b=created.json()
        assert c.put('/api/balances/LEGACY07/plan',json={'plan_id':'existing-LEGACY07'}).status_code==200
        assert any(p['code']=='existing-LEGACY07' for p in c.get('/api/calibration-plans').json())
        basic={'code':'BASIC08','unique':'ASSET-BASIC08','brand':'示例品牌','model':'MODEL-C','department':'检验室C','maximum':'220','division':'0.1','plan_id':'existing-LEGACY07'}
        assigned=c.post('/api/balances',json=basic)
        assert assigned.status_code==201 and assigned.json()['rules']==b['rules']


def test_operator_code_migration_keeps_passwords_evidence_and_locked_history(tmp_path):
    import sqlite3
    from backend.account_migration import migrate_operator_codes
    con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
    con.executescript('CREATE TABLE users(code TEXT PRIMARY KEY,name TEXT,role TEXT,active INTEGER,password TEXT,signature TEXT);CREATE TABLE sessions(token TEXT,code TEXT,expires REAL);CREATE TABLE records(id TEXT PRIMARY KEY,body TEXT);CREATE TABLE user_code_aliases(old_code TEXT PRIMARY KEY,code TEXT);')
    con.executemany('INSERT INTO users VALUES(?,?,?,?,?,?)',[('LY001','李一','operator',1,'preserved-hash-1',None),('LE002','李二','operator',1,'preserved-hash-2',None)])
    con.execute('INSERT INTO sessions VALUES(?,?,?)',('old-session','LY001',9999999999))
    with TestClient(app) as c:
        login(c,'admin');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
    record=make_record(b,'migration-record');record.update(operator='LY001',detected_operator='JY001',identity_status='mismatch',identity_ocr={'candidates':[{'kind':'person','code':'JY001','confirmed_by_frames':True}]})
    locked=dict(record,id='locked-migration',status='reviewed');locked_body=json.dumps(locked)
    con.execute('INSERT INTO records VALUES(?,?)',(record['id'],json.dumps(record)));con.execute('INSERT INTO records VALUES(?,?)',(locked['id'],locked_body))
    (tmp_path/'首次登录.txt').write_text('初始账号：admin / LY001 / LE002 / QY001\n初始密码：unchanged-test-secret\n',encoding='utf-8')
    events=[]
    with con:migrate_operator_codes(con,lambda *args:events.append(args),tmp_path)
    assert con.execute('SELECT password FROM users WHERE code="JY001"').fetchone()[0]=='preserved-hash-1'
    assert con.execute('SELECT password FROM users WHERE code="JY002"').fetchone()[0]=='preserved-hash-2'
    assert con.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0
    changed=json.loads(con.execute('SELECT body FROM records WHERE id=?',(record['id'],)).fetchone()[0])
    assert changed['operator']=='LY001' and changed['identity_status']=='verified'
    assert changed['readings']==record['readings']
    assert con.execute('SELECT body FROM records WHERE id=?',(locked['id'],)).fetchone()[0]==locked_body
    assert 'JY001 / JY002' in (tmp_path/'首次登录.txt').read_text(encoding='utf-8')
    assert 'unchanged-test-secret' in (tmp_path/'首次登录.txt').read_text(encoding='utf-8')
    count=len(events)
    with con:migrate_operator_codes(con,lambda *args:events.append(args),tmp_path)
    assert len(events)==count


def test_renumbered_operator_keeps_legacy_scope_and_retired_code_is_reserved():
    from backend.store import init
    import backend.main as main
    with TestClient(app) as c:
        login(c,'admin');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        record=make_record(b,'legacy-owner');record['operator']='LY001'
        with connect() as con:
            save(con,record)
            con.execute('UPDATE users SET code="LY001" WHERE code="JY001"')
            con.execute('UPDATE users SET code="LE002" WHERE code="JY002"')
        init()
        login(c,'JY001')
        assert 'LY001' in c.get('/api/me').json()['previous_codes']
        legacy=c.get('/api/records/legacy-owner')
        assert legacy.status_code==200 and legacy.json()['operator_current_code']=='JY001' and legacy.json()['operator']=='LY001'
        assert any(r['id']=='legacy-owner' for r in c.get('/api/records?operator=JY001').json())
        assert c.put('/api/records/legacy-owner/notes',json={'notes':'same owner after correction','clean':True,'level':True,'internal':'是'}).status_code==200
        login(c,'JY002');assert c.get('/api/records/legacy-owner').status_code==403
        assert c.post('/api/login',json={'code':'LY001','password':'TestPassword123!'}).status_code==401
        main._registration_attempts.clear()
        assert c.post('/api/register',json={'code':'LY001','name':'不能冒用','password':'TestPassword123!','confirm_password':'TestPassword123!'}).status_code==409


def test_operator_code_collision_rolls_back_both_renames(tmp_path):
    import sqlite3
    from backend.account_migration import migrate_operator_codes
    con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
    con.executescript('CREATE TABLE users(code TEXT PRIMARY KEY,name TEXT,role TEXT,active INTEGER);CREATE TABLE sessions(code TEXT);CREATE TABLE user_code_aliases(old_code TEXT PRIMARY KEY,code TEXT);')
    con.executemany('INSERT INTO users VALUES(?,?,?,?)',[('LY001','李一','operator',1),('LE002','李二','operator',1),('JY002','其他人员','operator',1)])
    con.commit()
    with pytest.raises(ValueError):
        with con:migrate_operator_codes(con,lambda *args:None,tmp_path)
    assert {row['code'] for row in con.execute('SELECT code FROM users')}=={'LY001','LE002','JY002'}
    assert con.execute('SELECT COUNT(*) FROM user_code_aliases').fetchone()[0]==0


def test_entered_date_is_compared_to_speech_without_being_overwritten(monkeypatch):
    import backend.speech as speech
    dates=[{'date':'2026-09-10','datetime':None},{'date':'2026-09-11','datetime':None}]
    assert speech.match_spoken_date('2026-09-10T09:30',dates[:1])['status']=='matched'
    assert speech.match_spoken_date('2026-09-12T09:30',dates)['status']=='conflict'
    assert speech.match_spoken_date('2026-09-10T09:30',dates)['status']=='ambiguous'
    assert speech.match_spoken_date('2026-09-10T09:30',[])['status']=='unavailable'
    monkeypatch.setattr(speech,'transcribe_file',lambda *args:[{'start':1,'end':3,'text':'2026年9月10日上午九点半'}])
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
        r=make_record(b,'date-comparison');r.update(captured_at='2026-09-11T10:00',date_reason='',speech={'status':'running'})
        with connect() as con:save(con,r)
        speech.transcribe_record(r['id'])
        result=c.get('/api/records/'+r['id']).json()
        assert result['captured_at']=='2026-09-11T10:00' and result['date_reason']==''
        assert result['speech']['date_match']['status']=='conflict'


def test_reading_colors_distinguish_pending_from_confirmed_out_of_range():
    from backend.domain import reading_status
    with TestClient(app) as c:
        login(c,'JY001');b=next(x for x in c.get('/api/balances').json() if x['code']=='F001')
    r=make_record(b,'color-status')
    assert reading_status(r,0,1)['state']=='confirmed'
    r['readings'][0]['confirmed']=False
    pending=reading_status(r,0,1)
    assert pending['state']=='attention' and pending['label']=='待处理'
    r['readings'][0].update(confirmed=True,value='200100',unit='mg')
    assert reading_status(r,0,1)['state']=='confirmed'
    r['readings'][0]['value']='200100.1'
    exceeded=reading_status(r,0,1)
    assert exceeded['state']=='attention' and exceeded['label']=='已确认 · 读数超限'
    assert any('超出上限' in reason for reason in exceeded['reasons'])
    r['readings'].pop(0)
    assert reading_status(r,0,1)['label']=='缺少称量'

def test_summary_defaults_edit_and_five_day_pdf():
    from backend.reports import generate_report
    from backend.template_preview import sample_record
    from pypdf import PdfReader
    with TestClient(app) as client:
        login(client, 'QY001')
        templates = {t['code']: t for t in client.get('/api/templates').json()}
        balance = client.get('/api/balances').json()[0]
        for kind in ('range', 'inventory'):
            template = templates['default-' + kind]
            body = dict(template, title='修改后的报告', base_version=template['version'])
            response = client.put('/api/templates/' + template['code'], json=body)
            assert response.status_code == 200, response.text
            try:
                if kind == 'inventory':
                    pdf = client.get('/api/reports', params={'kind': kind})
                    assert '修改后的报告' in PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
                else:
                    rows = []
                    for day in reversed(range(1, 7)):
                        record = sample_record(balance, template)
                        record.update(record_no=f'JL-DAY-{day}', captured_at='2020-01-01',
                                      shooting_date_evidence={'date': f'2026-11-{day:02d}', 'source': 'camera'},
                                      imported_at='2025-01-01', speech={'candidates': [{'date': '2024-01-01'}]})
                        rows.append(record)
                    pdf = generate_report(kind, rows, [balance], response.json())
                    pages = [page.extract_text() for page in PdfReader(pdf).pages]
                    assert len(pages) == 2
                    assert all(f'JL-DAY-{day}' in pages[0] for day in range(1, 6))
                    assert 'JL-DAY-6' in pages[1] and 'JL-DAY-6' not in pages[0]
                    assert '2026-11-06' in pages[1] and '2020-01-01' not in pages[1]
            finally:
                restore = dict(template, base_version=response.json()['version'])
                assert client.put('/api/templates/' + template['code'], json=restore).status_code == 200

def test_report_date_filters_and_daily_pdf_use_filming_date():
    from pypdf import PdfReader

    with TestClient(app) as client:
        login(client, 'QY001')
        balance = dict(client.get('/api/balances').json()[0], code='FILM-DATE')
        record = make_record(balance, 'report-filming-date')
        record.update(status='reviewed', captured_at='2026-11-17',
                      shooting_date_evidence={'date': '2026-09-10', 'source': 'camera'},
                      review={'name': '复核人', 'signature': None, 'opinion': '通过', 'at': '2026-11-19'})
        undated = dict(record, id='report-filming-date-unknown', shooting_date_evidence=None)
        with connect() as con:
            save(con, record)
            save(con, undated)
        for kind in ('daily', 'range'):
            params = {'kind': kind, 'balance': balance['code'], 'preview': True}
            for bounds in ({'start': '2026-09-10', 'end': '2026-09-10'}, {'end': '2026-09-10'}):
                response = client.get('/api/reports', params=params | bounds)
                assert response.status_code == 200, response.text
                assert [(item['id'], item['date']) for item in response.json()['items']] == [('report-filming-date', '2026-09-10')]
            assert client.get('/api/reports', params=params | {'start': '2026-11-17'}).status_code == 400
        for preview in (True, False):
            pdf = client.get('/api/reports', params={'balance': balance['code'], 'start': '2026-09-10', 'render_preview': preview})
            assert pdf.status_code == 200, pdf.text
            content = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
            assert '拍摄日期' in content and '2026-09-10' in content and '2026-11-17' not in content


def test_shooting_date_reads_original_camera_tag_only(tmp_path):
    import av
    import numpy as np
    from backend.shooting_date import camera_date, shooting_date
    for tagged in (False, True):
        path = tmp_path / f'{tagged}.mp4'
        with av.open(str(path), 'w', options={'movflags': 'use_metadata_tags'}) as output:
            output.metadata['creation_time'] = '2026-11-20T03:00:00Z'
            if tagged:
                output.metadata['com.apple.quicktime.creationdate'] = '2026-11-05T00:10:00+0800'
            stream = output.add_stream('mpeg4', rate=1)
            stream.width = stream.height = 32
            frame = av.VideoFrame.from_ndarray(np.zeros((32,32,3), dtype=np.uint8), format='rgb24')
            for packet in stream.encode(frame) + stream.encode():
                output.mux(packet)
        assert camera_date(path) == ({'date':'2026-11-05','source':'camera'} if tagged else None)
    assert shooting_date({'captured_at':'2026-11-17', 'imported_at':'2026-11-17'}) == ''


def test_shooting_date_from_saved_speech_and_conflicting_days():
    from backend.shooting_date import shooting_evidence
    spoken = {'date':'2026-09-10', 'text':'2026年9月10日，天平校验', 'timestamp':1.23}
    record = {'imported_at':'2026-11-17', 'shooting_date_evidence':None,
              'speech':{'candidates':[spoken, dict(spoken, datetime='2026-09-10T09:30')]}}
    assert shooting_evidence(record) == {'date':'2026-09-10', 'source':'speech', 'candidate':spoken}
    record['speech']['candidates'].append({'date':'2026-09-11'})
    assert shooting_evidence(record) is None
    record['shooting_date_evidence'] = {'date':'2026-09-12', 'source':'manual'}
    assert shooting_evidence(record) == record['shooting_date_evidence']



def test_manual_shooting_date_is_independent():
    with TestClient(app) as client:
        login(client,'JY001')
        balance = client.get('/api/balances').json()[0]
        r = make_record(balance, 'manual-shoot-date')
        with connect() as con:
            save(con,r)
        path = '/api/records/' + r['id']
        assert client.put(path+'/shooting-date',json={'day':'2026-02-31','reason':'原机核对'}).status_code == 400
        saved = client.put(path+'/shooting-date',json={'day':'2026-10-26','reason':'原机核对'})
        assert saved.status_code == 200, saved.text
        detail = client.get(path).json()
        assert detail['shooting_date_evidence']['date'] == '2026-10-26'
        assert detail['captured_at'] == r['captured_at']


@pytest.mark.parametrize('suffix,start,value', [('164748', 98, '20.0001'), ('163741', 28, '199.9932')])
def test_stable_decimal_window_on_local_displays(suffix, start, value):
    from backend.vision import frame_at, detect, crop, read_display
    path = Path(__file__).resolve().parents[1] / 'video' / f'VID_20261124_{suffix}.mp4'
    if not path.exists():
        pytest.skip('Local calibration video unavailable')
    collector = StableCollector()
    for step in range(5):
        timestamp = start + step / 2
        frame = frame_at(path, timestamp)
        patch = crop(frame, detect(frame))
        result = read_display(patch, maximum='220')
        assert result['parsed'] == (value, 'g')
        found = collector.feed(timestamp, result['parsed'], result['confidence'],
                               instrument_stable=result['indicator']['status'] == 'absent')
    assert found and found['timestamp'] == start + 2


def test_roi_insert_between_existing_readings(monkeypatch):
    import backend.main as main
    box = [.12, .58, .85, .78]
    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code'] == 'F001')
        r = make_record(balance, 'roi-time-insertion')
        r['readings'] = r['readings'][:2] + r['readings'][3:4]
        for row, timestamp in zip(r['readings'], (10, 50, 90)):
            row['timestamp'] = timestamp
        with connect() as con:
            save(con, r)
        path = '/api/records/' + r['id']
        token = client.get(path).json()['review_token']
        payload = dict(roi=box, timestamp=30, rule_index=0, value='200', unit='g', review_token=token)
        def observe(record, timestamp, roi):
            assert roi == box
            value = '200' if 28 <= timestamp <= 30 else '0'
            return dict(parsed=(value, 'g'), confidence=.99, indicator={'status':'absent'})
        monkeypatch.setattr(main, 'read_evidence_frame', observe)
        result = client.post(path+'/roi-reading', json=payload)
        assert result.status_code == 200, result.text
        assert result.json()['repeat'] == 2
        detail = client.get(path).json()
        assert [(x['rule_index'], x['repeat'], x['timestamp']) for x in detail['readings']] == [
            (0, 1, 10), (0, 2, 30), (0, 3, 50), (1, 1, 90)]
        assert detail['readings'][1]['original']['roi'] == box
        assert detail['readings'][2]['candidate_id'] == r['readings'][1]['candidate_id']
        assert client.post(path+'/roi-reading', json=payload).status_code == 409
        payload['review_token'] = detail['review_token']
        assert client.post(path+'/roi-reading', json=payload).status_code == 409
        payload.update(rule_index=1, timestamp=60, value='50.001')
        assert client.post(path+'/roi-reading', json=payload).status_code == 200
        added = next(x for x in client.get(path).json()['readings'] if x['timestamp'] == 60)
        assert added['value'] == '50.001' and added['original']['value'] == '0'


def test_roi_reading_requires_explicit_unload_confirmation(monkeypatch):
    import backend.main as main
    box = [.12, .58, .85, .78]
    with TestClient(app) as client:
        login(client, 'JY001')
        balance = next(b for b in client.get('/api/balances').json() if b['code'] == 'F001')
        r = make_record(balance, 'roi-unload-confirmation')
        r['readings'] = r['readings'][:2] + r['readings'][3:]
        with connect() as con:
            save(con, r)
        path = '/api/records/' + r['id']
        token = client.get(path).json()['review_token']
        payload = dict(roi=box, timestamp=30, rule_index=0, value='200', unit='g', review_token=token)
        def observe(record, timestamp, roi):
            return dict(parsed=('200', 'g'), confidence=.99, indicator={'status': 'absent'}, readable=True)
        monkeypatch.setattr(main, 'read_evidence_frame', observe)
        rejected = client.post(path+'/roi-reading', json=payload)
        assert rejected.status_code == 400 and '卸载回零' in rejected.json()['detail']
        saved = client.post(path+'/roi-reading', json={**payload, 'confirm_unload': True})
        assert saved.status_code == 200, saved.text
        detail = client.get(path).json()
        row = next(x for x in detail['readings'] if x['timestamp'] == 30)
        assert row['stability_evidence']['unload_confirmed'] is True
        assert any(a['action'] == '人工确认卸载回零' for a in detail['audit'])


def test_generic_display_requires_both_strokes_to_restore_final_one(monkeypatch):
    import numpy as np
    from backend import vision
    digits = {'text':'100.000', 'confidence':.99, 'box':[[80,10],[240,10],[240,70],[80,70]]}
    unit = {'text':'g', 'confidence':.99, 'box':[[295,35],[309,35],[309,65],[295,65]]}
    monkeypatch.setattr(vision, 'ocr', lambda *args, **kwargs: [digits, unit])
    image = np.full((100,330,3), 180, dtype=np.uint8)
    assert vision.read_display(image)['parsed'] == ('100.000', 'g')
    image[22:38,252:258] = 30
    assert vision.read_display(image)['parsed'] == ('100.000', 'g')
    image[42:58,251:257] = 30
    assert vision.read_display(image)['parsed'] == ('100.0001', 'g')


@pytest.mark.parametrize('value,unit', [('100.0573','g'),('99940','mg')])
def test_process_failure_precedes_confirmed_outlier(value,unit):
    b={'rules':[{'nominal':'100','lower':'99.9500','upper':'100.0500'},
                {'nominal':'20','lower':'19.99','upper':'20.01'},
                {'nominal':'2','lower':'1.999','upper':'2.001'}],
       'weight_group':'test','division':'0.1','dual':False}
    r=make_record(b)
    assert assess(r)=='校验有效'
    r['readings'][0].update(value=value,unit=unit)
    assert assess(r)=='天平异常'
    for mutate in (
        lambda r:r['checks'].update(clean=False),
        lambda r:r['checks'].update(level=False),
        lambda r:r['checks'].update(internal='否'),
        lambda r:r['balance'].update(dual=True),
    ):
        invalid=copy.deepcopy(r)
        mutate(invalid)
        assert assess(invalid)=='过程无效'
    r['identity_status']='mismatch'
    assert assess(r)=='身份不一致'


def test_confirmed_outlier_with_partial_recognition_after_process_passes():
    from backend.domain import assessment_issues
    b={'rules':[{'nominal':'100','lower':'99.9500','upper':'100.0500'},
                {'nominal':'20','lower':'19.99','upper':'20.01'},
                {'nominal':'2','lower':'1.999','upper':'2.001'}],
       'weight_group':'test','division':'0.1','dual':True}
    r=make_record(b)
    r['range_frame']={'timestamp':147}
    r['readings']=[x for x in r['readings'] if x['rule_index']==0 or (x['rule_index']==1 and x['repeat']!=2)]
    for row in r['readings']:
        if row['rule_index']==0:row['value']='100.0573'
    assert assess(r)=='天平异常'
    issues=assessment_issues(r)
    assert any('缺失' in issue for issue in issues)
    r['checks']['level']=False
    assert assess(r)=='过程无效'
    r['checks']['level']=True
    r.pop('range_frame')
    assert assess(r)=='过程无效'
    r['range_frame']={'timestamp':147}
    for row in r['readings']:
        if row['rule_index']==0:row['value']='100'
    assert assess(r)=='天平异常'  # 过程通过后，数值缺失也判为不合格。
    r['readings'][0]['value']='100.0573'
    r['readings'].append(copy.deepcopy(r['readings'][0]))
    assert assess(r)=='天平异常'  # 数值证据重复也属于不合格，仍须核对。


def test_missing_all_values_is_nonconforming_only_after_process_confirmation():
    b={'rules':[{'nominal':str(n),'lower':str(n*.999),'upper':str(n*1.001)} for n in (100,20,2)],
       'weight_group':'test','division':'0.1','dual':False}
    r=make_record(b)
    r['readings']=[]
    assert assess(r)=='天平异常'
    r['checks']['clean']=False
    assert assess(r)=='过程无效'


@pytest.mark.parametrize('change', ['unconfirmed','unverified','unstable','speech_conflict'])
def test_reading_evidence_failure_is_nonconforming_after_process_passes(change):
    b={'rules':[{'nominal':str(n),'lower':str(n*.999),'upper':str(n*1.001)} for n in (100,20,2)],
       'weight_group':'test','division':'0.1','dual':False}
    r=make_record(b)
    if change=='unconfirmed':r['readings'][-1]['confirmed']=False
    if change=='unverified':r['readings'][-1]['evidence_confirmed']=False
    if change=='unstable':r.update(stability_policy='circle_absent_v1')
    if change=='speech_conflict':r['readings'][-1]['speech_evidence']={'status':'conflict'}
    assert assess(r)=='天平异常'
    r['checks']['level']=False
    assert assess(r)=='过程无效'


def test_screenshot_partial_unconfirmed_two_gram_readings_are_nonconforming():
    b={'rules':[{'nominal':str(n),'lower':str(n*.999),'upper':str(n*1.001)} for n in (100,20,2)],
       'weight_group':'test','division':'0.1','dual':True}
    r=make_record(b)
    r['range_frame']={'timestamp':0}
    r['readings'].pop()
    for row in r['readings'][-2:]:row.update(confirmed=False,evidence_confirmed=False)
    assert assess(r)=='天平异常'
    assert all(not row['confirmed'] for row in r['readings'][-2:])
    r['checks']['internal']='否'
    assert assess(r)=='过程无效'
