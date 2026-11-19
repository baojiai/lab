"""Reusable calibration plans, separate from equipment registration."""
import json
import re
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from backend.domain import grams

class Rule(BaseModel):
    repeats:int=Field(default=3,ge=1,le=10)
    nominal:str
    lower:str
    upper:str
    range:str='单量程'

def validate_rules(rules):
    values=[]
    for rule in rules:
        n,lo,hi=[grams(v,'g') for v in (rule.nominal,rule.lower,rule.upper)]
        if not 0<lo<=n<=hi:raise ValueError('允许范围需满足 0 < 下限 ≤ 标称值 ≤ 上限')
        values.append(n)
    if len(set(values))!=3:raise ValueError('三个砝码标称值不能重复')

class CalibrationPlan(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    dual:bool=False
    weight_group:str=Field(min_length=1,max_length=80)
    stability_indicator:Literal['circle_absent','unit_visible']='circle_absent'
    rules:list[Rule]=Field(min_length=3,max_length=3)
    active:bool=True

    @model_validator(mode='after')
    def valid_rules(self):
        validate_rules(self.rules)
        for rule in self.rules:
            nominal,lower,upper=[grams(value,'g') for value in (rule.nominal,rule.lower,rule.upper)]
            band=nominal*Decimal('0.0005')
            if lower<nominal-band or upper>nominal+band:raise ValueError('允许范围不得超出标称质量的 ±0.05%')
        if self.dual and {grams(rule.nominal,'g') for rule in self.rules}=={100,20,2}:
            for rule in self.rules:
                expected='120' if grams(rule.nominal,'g')==100 else '41'
                if not re.fullmatch(expected+r'\s*(?:[gG]\s*)?(?:量程)?',rule.range.strip()):
                    raise ValueError('100 g 须使用 120 g 量程，20 g 和 2 g 须使用 41 g 量程')
        return self

def configured(balance):
    return len(balance.get('rules',[]))==3 and bool(balance.get('weight_group'))

def plans(con):
    saved={row['key'][5:]:dict(json.loads(row['body']),code=row['key'][5:]) for row in con.execute("SELECT key,body FROM settings WHERE key LIKE 'plan:%'")}
    # Existing devices keep their original rules and expose reusable legacy plans.
    for row in con.execute('SELECT body FROM balances ORDER BY code'):
        balance=json.loads(row['body']);code='existing-'+balance['code']
        if configured(balance) and code not in saved and not balance.get('plan_id'):
            saved[code]={'code':code,'name':balance['code']+' 现有校验方案','dual':balance['dual'],'weight_group':balance['weight_group'],'rules':balance['rules'],'stability_indicator':balance.get('stability_indicator','circle_absent'),'active':balance['active'],'version':1}
    return list(saved.values())

def load_plan(con,code,fail):
    plan=next((p for p in plans(con) if p['code']==code),None)
    if not plan:fail('校验方案不存在，请重新选择')
    if not plan['active']:fail('校验方案已停用，请选择启用方案')
    return plan

def freeze_plan(con,plan):
    # Materialize virtual legacy plans before a device starts referencing them.
    # The source device may subsequently be edited or linked to that same plan.
    snapshot={key:value for key,value in plan.items() if key!='code'}
    con.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',('plan:'+plan['code'],json.dumps(snapshot,ensure_ascii=False)))

def attach_plan(balance,plan,fail):
    if balance['dual']!=plan['dual']:fail('校验方案的单/双量程类型与天平不一致')
    return dict(balance,plan_id=plan['code'],plan_version=plan['version'],weight_group=plan['weight_group'],
                weight_group_version=plan.get('weight_group_version'),rules=plan['rules'],stability_indicator=plan['stability_indicator'])

def require_configured(balance,fail):
    if not configured(balance):fail('该天平尚未配置校验方案，请由管理员或复核人员在基础资料中关联方案后再开始校验')
