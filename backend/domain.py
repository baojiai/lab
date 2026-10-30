"""业务规则不依赖识别引擎；所有比较使用十进制定点数。"""
from decimal import Decimal, InvalidOperation
import re

def grams(value, unit):
    if unit not in ('g', 'mg'):
        raise ValueError('单位必须为 g 或 mg')
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError('示值必须为有效数字')
    if not number.is_finite() or abs(number) > Decimal('100000000'):
        raise ValueError('示值超出可处理范围')
    return number / 1000 if unit == 'mg' else number

def parse_reading(text):
    match = re.fullmatch(r'\s*([+-]?\d+(?:\.\d+)?)\s*(mg|g)\s*', text.lower())
    return (match[1], match[2]) if match else None

def assess(record):
    if record.get('identity_status') == 'mismatch':
        return '身份不一致'
    if record.get('identity_status') != 'verified' or not record.get('balance_verified'):
        return '过程无效'
    checks=record.get('checks',{})
    if not checks.get('clean') or not checks.get('level') or checks.get('internal') not in ('是','NA'):
        return '过程无效'
    rows = record['readings']
    expected = {(i, j) for i in range(3) for j in range(1, 4)}
    if {(x['rule_index'], x['repeat']) for x in rows} != expected or len(rows) != 9:
        return '过程无效'
    abnormal = False
    for row in rows:
        rule = record['balance']['rules'][row['rule_index']]
        if record.get('stability_policy')=='circle_absent_v1' and row.get('stability_evidence',{}).get('status') not in ('verified','operator_confirmed'):
            return '过程无效'
        if not row.get('confirmed') or not row.get('evidence_confirmed') or not row.get('range_confirmed'):
            return '过程无效'
        val = grams(row['value'], row['unit'])
        if val == 0:
            return '过程无效'
        abnormal |= not (Decimal(rule['lower']) <= val <= Decimal(rule['upper']))
    return '天平异常' if abnormal else '校验有效'

class StableCollector:
    """连续稳定2秒；零值重新武装；读数缺失/暗屏打断稳定计时。"""
    def __init__(self, seconds=2, zero_tolerance='0'):
        self.seconds = seconds
        self.zero_tolerance=Decimal(str(zero_tolerance))
        self.key = None
        self.start = 0
        self.last = -1
        self.armed = True

    def feed(self, timestamp, parsed, confidence=0, readable=True, instrument_stable=True):
        if not readable or not parsed or confidence < .8 or not instrument_stable:
            self.key = None
            self.last = timestamp
            return None
        value, unit = parsed
        key = grams(value, unit)
        if abs(key) <= self.zero_tolerance:
            self.armed = True
            self.key = None
            self.last = timestamp
            return None
        if key != self.key or timestamp - self.last > .8:
            self.key, self.start = key, timestamp
        self.last = timestamp
        if self.armed and timestamp - self.start >= self.seconds:
            self.armed = False
            return {'value': value, 'unit': unit, 'timestamp': timestamp, 'confidence': confidence}
        return None
