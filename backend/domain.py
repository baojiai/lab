"""业务规则不依赖识别引擎；所有比较使用十进制定点数。"""
from decimal import Decimal, InvalidOperation
import re

def stability_mode(balance):
    return balance.get('stability_indicator', 'circle_absent')

def stable_indicator_status(mode):
    return 'present' if mode == 'unit_visible' else 'absent'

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

def unload_tolerance(balance):
    divisions = [Decimal(x) for x in re.findall(r'\d+(?:\.\d+)?|\.\d+', balance['division'])]
    smallest = min(Decimal(rule['nominal']) for rule in balance['rules'])
    return min(max(divisions) * Decimal('.002'), smallest * Decimal('.001')) if divisions else Decimal('0')


def expected_slots(balance):
    return {(i,j) for i,rule in enumerate(balance['rules']) for j in range(1,rule.get('repeats',3)+1)}

def range_operation_confirmed(record):
    if not record['balance'].get('dual'):
        return True
    if record.get('range_frame') or record.get('range_evidence', {}).get('status') == 'verified':
        return True
    if record.get('status') != 'reviewed':
        return False
    # 已锁定的历史记录沿用复核时的确认依据。
    if record.get('range_confirmation'):
        return True
    if 'range_evidence' in record:
        return record['range_evidence'].get('status') == 'verified'
    if 'range_confirmed' in record:
        return bool(record['range_confirmed'])
    rows = record.get('readings', [])
    return bool(rows) and all(row.get('range_confirmed') for row in rows)

def assess(record):
    if record.get('identity_status') == 'mismatch':
        return '身份不一致'
    if record.get('identity_status') != 'verified' or not record.get('balance_verified'):
        return '过程无效'
    if len(record['balance'].get('rules',[]))!=3 or not record['balance'].get('weight_group'):return '过程无效'
    # 一次有效、已确认的超限即可确定不合格；其他缺失项仍由 assessment_issues 提示。
    slots=expected_slots(record['balance'])
    rows=record.get('readings',[])
    for row in rows:
        slot=(row['rule_index'],row['repeat'])
        if slot not in slots or sum((x['rule_index'],x['repeat'])==slot for x in rows)!=1:
            continue
        if not row.get('confirmed') or not row.get('evidence_confirmed'):
            continue
        if row.get('speech_evidence',{}).get('status')=='conflict' and not row.get('speech_reviewed'):
            continue
        if record.get('stability_policy') in ('circle_absent_v1','unit_visible_v1') and row.get('stability_evidence',{}).get('status') not in ('verified','manual_frame'):
            continue
        rule=record['balance']['rules'][row['rule_index']]
        value=grams(row['value'],row['unit'])
        if value!=0 and not Decimal(rule['lower'])<=value<=Decimal(rule['upper']):
            return '天平异常'
    checks=record.get('checks',{})
    if not checks.get('clean') or not checks.get('level') or checks.get('internal') not in ('是','NA'):
        return '过程无效'
    if not range_operation_confirmed(record):
        return '过程无效'
    rows = record['readings']
    expected = expected_slots(record['balance'])
    if {(x['rule_index'], x['repeat']) for x in rows} != expected or len(rows) != len(expected):
        return '过程无效'
    abnormal = False
    for row in rows:
        rule = record['balance']['rules'][row['rule_index']]
        if row.get('speech_evidence',{}).get('status')=='conflict' and not row.get('speech_reviewed'):return '过程无效'
        if record.get('stability_policy') in ('circle_absent_v1','unit_visible_v1') and row.get('stability_evidence',{}).get('status') not in ('verified','manual_frame'):
            return '过程无效'
        if not row.get('confirmed') or not row.get('evidence_confirmed'):
            return '过程无效'
        val = grams(row['value'], row['unit'])
        if val == 0:
            return '过程无效'
        abnormal |= not (Decimal(rule['lower']) <= val <= Decimal(rule['upper']))
    return '天平异常' if abnormal else '校验有效'

def assessment_issues(record):
    """解释证据完整性，不修改读数或结论。"""
    issues=[]
    if record.get('identity_status')!='verified':issues.append('人员编号尚未匹配' if record.get('identity_status')!='mismatch' else '视频人员与登录人员不一致')
    if not record.get('balance_verified'):issues.append('天平编号尚未匹配')
    checks=record.get('checks',{})
    if not checks.get('clean'):issues.append('尚未确认天平清洁')
    if not checks.get('level'):issues.append('尚未确认水平调节')
    if checks.get('internal') not in ('是','NA'):issues.append('内部校正未通过或未确认')
    if len(record['balance'].get('rules',[]))!=3:
        issues.append('该天平尚未关联校验方案，请先在基础资料中配置')
        return issues
    if not range_operation_confirmed(record):
        issues.append('检验人员需提供按下量程切换键的视频帧')
    rows=record.get('readings',[])
    for i in range(3):
        for j in range(1,record['balance']['rules'][i].get('repeats',3)+1):
            matches=[x for x in rows if x['rule_index']==i and x['repeat']==j]
            label=f'{record["balance"]["rules"][i]["nominal"]}g 第{j}次'
            if len(matches)!=1:issues.append(label+'缺失或重复');continue
            x=matches[0]
            if x.get('speech_evidence',{}).get('status')=='conflict' and not x.get('speech_reviewed'):issues.append(label+'与语音报次或砝码质量不一致，请回听并按原视频核对')
            if record.get('stability_policy') in ('circle_absent_v1','unit_visible_v1') and x.get('stability_evidence',{}).get('status') not in ('verified','manual_frame'):issues.append(label+'缺少有效稳定窗口')
            if not x.get('confirmed') or not x.get('evidence_confirmed'):issues.append(label+'待核验（缺少自动采纳条件或需处理冲突）')
            value=grams(x['value'],x['unit']);rule=record['balance']['rules'][i]
            if value==0:issues.append(label+'为空载零值')
            elif value<Decimal(rule['lower']):issues.append(f"{label}：{value}g 低于下限 {rule['lower']}g（允许 {rule['lower']}～{rule['upper']}g），视频 {x['timestamp']:.1f} 秒")
            elif value>Decimal(rule['upper']):issues.append(f"{label}：{value}g 超出上限 {rule['upper']}g（允许 {rule['lower']}～{rule['upper']}g），视频 {x['timestamp']:.1f} 秒")
    if len(rows)>len(expected_slots(record['balance'])):issues.append('称量记录多于规则要求，需核对分配')
    return issues

def reading_status(record,rule_index,repeat):
    """Presentation status; keep confirmation distinct from an in-range reading."""
    rule=record['balance']['rules'][rule_index]
    row=next((x for x in record.get('readings',[]) if x['rule_index']==rule_index and x['repeat']==repeat),None)
    reasons=[]
    if row is None:
        return dict(rule_index=rule_index,repeat=repeat,state='attention',label='缺少称量',reasons=['缺少本次称量证据'])
    value=grams(row['value'],row['unit'])
    out_of_range=not Decimal(rule['lower'])<=value<=Decimal(rule['upper'])
    if value<Decimal(rule['lower']):reasons.append(f"低于下限 {rule['lower']} g")
    elif value>Decimal(rule['upper']):reasons.append(f"超出上限 {rule['upper']} g")
    if not row.get('confirmed'):reasons.append('尚未确认，请核对原视频')
    if not row.get('evidence_confirmed'):reasons.append('称量证据尚未确认')
    if record.get('stability_policy') and row.get('stability_evidence',{}).get('status') not in ('verified','manual_frame'):reasons.append('稳定窗口尚未通过验证')
    if row.get('speech_evidence',{}).get('status')=='conflict' and not row.get('speech_reviewed'):reasons.append('语音报次或砝码质量不一致，需回听核对')
    label=('已确认 · 读数超限' if row.get('confirmed') else '读数超限 · 待确认') if out_of_range else ('待处理' if reasons else '已确认 · 范围内')
    return dict(rule_index=rule_index,repeat=repeat,state='attention' if reasons else 'confirmed',label=label,reasons=reasons)

class StableCollector:
    """连续稳定2秒；零值重新武装；读数缺失/暗屏打断稳定计时。"""
    def __init__(self, seconds=2, zero_tolerance='0'):
        self.seconds = seconds
        self.zero_tolerance=Decimal(str(zero_tolerance))
        self.key = None
        self.start = 0
        self.last = -1
        self.armed = True

    def feed(self, timestamp, parsed, confidence=0, readable=True, instrument_stable=True, unloaded=False):
        if unloaded:
            self.armed = True
            parsed = None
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
