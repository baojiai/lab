from backend.record_time import calibration_time,time_fields


def test_unique_spoken_time_takes_precedence_over_upload_day():
    assert calibration_time('2026-11-17',[{'date':'2026-09-10','datetime':'2026-09-10T15:45'}])=='2026-09-10T15:45'


def test_date_only_speech_does_not_invent_a_clock():
    assert calibration_time('2026-11-17',[{'date':'2026-09-10'}])=='2026-09-10'
    assert calibration_time('2026-09-10T15:45',[{'date':'2026-09-10'}])=='2026-09-10T15:45'


def test_consistent_date_and_hour_candidates_keep_greatest_precision():
    assert calibration_time('',[{'date':'2026-09-10'},{'datetime':'2026-09-10T15'},{'datetime':'2026-09-10T15:45'}])=='2026-09-10T15:45'


def test_conflicting_spoken_times_require_confirmation():
    assert calibration_time('2026-11-17',[{'datetime':'2026-09-10T15:45'},{'datetime':'2026-09-10T15:46'}]) is None
    fields=time_fields({'captured_at':'2026-11-17','speech':{'candidates':[{'date':'2026-09-10'},{'date':'2026-09-11'}]}})
    assert fields['calibration_date_match']['status']=='ambiguous'


def test_explicit_human_video_confirmation_is_preserved():
    assert calibration_time('2026-09-10T15:45',[{'date':'2026-09-11'}],{'source':'manual'})=='2026-09-10T15:45'
    assert calibration_time('',[]) is None


def test_old_upload_day_conflict_is_not_reused_for_spoken_display():
    fields=time_fields({'captured_at':'2026-11-17','speech':{'candidates':[{'date':'2026-09-10','datetime':None}],'date_match':{'status':'conflict'}}})
    assert fields['calibration_time']=='2026-09-10'
    assert fields['calibration_date_match']['status']=='matched'
