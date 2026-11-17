import copy

from backend.speech_calls import associate_calls


def sample():
    return {'status':'confirming','balance':{'rules':[{'nominal':'200'},{'nominal':'50'}]},
            'readings':[{'rule_index':0,'repeat':i,'timestamp':t,'confirmed':True} for i,t in enumerate([39.5,68.5,95],1)],
            'speech':{'weighing_calls':[{'timestamp':t,'end':t+1,'repeat':i,'mass_g':'200','text':f'第{i}次称重'} for i,t in enumerate([40.48,70.58,97.8],1)]}}


def test_spoken_calls_after_stable_frames_match_correct_weighing():
    r=sample()
    r['readings'][1]['speech_evidence']={'status':'conflict','repeat':1}
    associate_calls(r)
    assert [x['speech_evidence']['repeat'] for x in r['readings']]==[1,2,3]
    assert all(x['speech_evidence']['status']=='matched' for x in r['readings'])


def test_missing_call_does_not_reuse_previous_weighing():
    r=sample();r['speech']['weighing_calls'].pop(1)
    associate_calls(r)
    assert 'speech_evidence' not in r['readings'][1]


def test_real_wrong_mass_or_repeat_still_blocks_confirmation():
    for change in ({'repeat':3},{'mass_g':'50'}):
        r=sample();r['speech']['weighing_calls'][1].update(change)
        associate_calls(r)
        assert r['readings'][1]['speech_evidence']['status']=='conflict'
        assert not r['readings'][1]['confirmed']


def test_late_or_ambiguous_calls_are_not_forced_to_match():
    r=sample();r['speech']['weighing_calls'][1]['timestamp']=75
    associate_calls(r)
    assert 'speech_evidence' not in r['readings'][1]
    r=sample();extra=copy.deepcopy(r['speech']['weighing_calls'][1]);extra['timestamp']+=.1
    r['speech']['weighing_calls'].append(extra);associate_calls(r)
    assert 'speech_evidence' not in r['readings'][1]


def test_manual_speech_review_and_locked_record_are_preserved():
    r=sample();row=r['readings'][1];row.update(speech_reviewed=True,speech_evidence={'status':'conflict','repeat':1})
    before=copy.deepcopy(row);associate_calls(r);assert row==before
    r=sample();r['status']='reviewed';before=copy.deepcopy(r);associate_calls(r);assert r==before
