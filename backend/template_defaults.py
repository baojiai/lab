"""One canonical editable layout for current templates; no client-side substitute."""
from backend.table_layout import TableLayout
import copy

STANDARD_NOTE='出现异常时应在备注栏准确记录，必要时及时报修。'

def without_standard_note(template):
    result=copy.deepcopy(template)
    def clean(text):return text.replace('注：'+STANDARD_NOTE,'').replace(STANDARD_NOTE,'').strip() if STANDARD_NOTE in text else text
    result['footer']=clean(result.get('footer',''))
    for cell in (result.get('layout') or {}).get('cells',[]):
        cell['text']=clean(cell.get('text',''))
    return result

NAMES=['weighing','limits','value','grams','time','result']
HEADINGS=['砝码 / 次数','允许范围 g','测量示值','换算 g','测量时间','判定']

def default_layout(template):
    columns=template.get('columns') or NAMES;count=len(columns);cells=[];row=0
    def cell(r,c,text,span=1,**style):return dict(row=r,col=c,text=text,colspan=span,**style)
    def full(text,**style):
        nonlocal row
        cells.append(cell(row,0,text,count,**style));row+=1
    full('{{title}}',align='center',bold=True,font_size=18)
    full('报告编号：{{report_no}}')
    if template.get('kind','daily')=='daily':
        label_span=max(1,count//3)
        for label,key in [('记录编号','record_no'),('科室','department'),('天平编号','balance_code'),('天平唯一号','balance_unique'),('最大量程 g','maximum'),('分度值 mg','division'),('内部校正方式','correction'),('校验时间','calibration_time'),('砝码组编号','weight_group')]:
            cells.extend([cell(row,0,label,label_span,background='#e9eff3'),cell(row,label_span,'{{'+key+'}}',count-label_span)]);row+=1
        full('清洁：{{clean}}　水平：{{level}}　内部校正：{{internal}}')
        for col,key in enumerate(columns):cells.append(cell(row,col,template.get('column_titles',{}).get(key,HEADINGS[NAMES.index(key)]),background='#e9eff3',bold=True))
        row+=1
        for i in range(3):
            for j in range(1,4):
                token=lambda key:f'{{{{reading_{i}_{j}_{key}}}}}'
                values=dict(weighing=token('nominal')+f' g / {j}',limits=token('lower')+' ~ '+token('upper'),value=token('value'),grams=token('grams'),time=token('time'),result=token('result'))
                cells.extend(cell(row,col,values[key]) for col,key in enumerate(columns));row+=1
        for label,key in [('校验结论','conclusion'),('备注','notes'),('检验人员','operator'),('复核意见','opinion'),('复核人员','reviewer')]:full(label+'：{{'+key+'}}')
        full(template.get('signature_label','签名：'));full('{{signature}}')
    else:
        full('{{records}}' if template['kind']=='range' else '{{balances}}')
        if template['kind']=='range':full('复核人员：{{reviewer}}');full(template.get('signature_label','签名：'));full('{{signature}}')
    full('{{footer}}')
    widths=dict(zip(NAMES,[95,120,90,75,120,65]))
    return TableLayout(rows=row,cols=count,widths=[widths[key] for key in columns],heights=[20]*row,cells=cells).model_dump()

def with_layout(template):
    template=without_standard_note(template)
    return template if template.get('layout') else dict(template,layout=default_layout(template))

def migrate_current_templates(con,audit):
    import json
    for key,body in con.execute("SELECT key,body FROM settings WHERE key LIKE 'template:%'").fetchall():
        old=json.loads(body)
        if old.get('layout') and old==without_standard_note(old):continue
        new=dict(with_layout(old),version=old.get('version',0)+1)
        con.execute('UPDATE settings SET body=? WHERE key=?',(json.dumps(new,ensure_ascii=False),key))
        audit(con,None,'升级报告模板版式',key[9:],{'before':old,'after':new})
