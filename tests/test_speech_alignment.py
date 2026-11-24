import copy

from backend.speech_calls import align_partial_repeats, associate_calls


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


def test_missing_second_reading_keeps_third_reading_in_third_slot():
    record=sample()
    record['range_evidence']={'method':'sartorius_r1','status':'not_found'}
    record['speech']['status']='completed'
    record['readings'].pop(1)
    for index,row in enumerate(record['readings'],1):
        row.update(candidate_id=f'auto-{index}', repeat=index, confirmed=False)
    associate_calls(record)
    align_partial_repeats(record)
    assert [row['repeat'] for row in record['readings']]==[1,3]
    assert all(row['speech_evidence']['status']=='matched' for row in record['readings'])
def test_split_mass_uses_adjacent_number_and_never_reuses_old_group():
    from backend.speech_calls import extract_calls
    segments = [
        {'start': 46, 'end': 49, 'text': '100克 第一次称量'},
        {'start': 120, 'end': 121, 'text': '20'},
        {'start': 162, 'end': 164, 'text': '克 第一次称量'},
        {'start': 190, 'end': 193, 'text': '20克 第二次称量'},
        {'start': 275, 'end': 276, 'text': '两'},
        {'start': 276, 'end': 278, 'text': '克 第一次称量'},
        {'start': 320, 'end': 323, 'text': '第二次称量'},
    ]
    assert [(x['mass_g'], x['repeat']) for x in extract_calls(segments)] == [
        ('100', 1), (None, 1), ('20', 2), ('2', 1), ('2', 2),
    ]


def test_transcribed_mass_homophone_requires_an_explicit_repeat():
    from backend.speech_calls import extract_calls
    segments = [{'start': 30, 'end': 32, 'text': '200课第一次'},
                {'start': 60, 'end': 62, 'text': '20课的资料，第一次'}]
    assert [call['mass_g'] for call in extract_calls(segments)] == ['200', None]
