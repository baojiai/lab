from backend.guided_weighing import weighing_windows


def test_missing_spoken_repeat_uses_bounded_gap_and_preserves_slot():
    record = {
        'balance': {'rules': [{'nominal': '50', 'repeats': 3}]},
        'speech': {'weighing_calls': [
            {'repeat': 1, 'mass_g': '50', 'timestamp': 128},
            {'repeat': 3, 'mass_g': '50', 'timestamp': 172},
        ]},
    }
    assert weighing_windows(record) == [(128, 5, 0, 1), (150, 11, 0, 2), (172, 5, 0, 3)]
    record['speech']['weighing_calls'][1]['mass_g'] = '20'
    assert weighing_windows(record) == []
