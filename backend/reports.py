import secrets
import zipfile
from datetime import datetime, timedelta
from xml.sax.saxutils import escape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether
from reportlab.lib.pagesizes import A4, landscape
from backend.store import DATA, ROOT
from backend.domain import grams
from backend.shooting_date import shooting_date

def font():
    import os
    from pathlib import Path
    candidates=[Path(os.getenv('PDF_FONT','')),ROOT/'models'/'chinese.ttf',Path('C:/Windows/Fonts/msyh.ttc')]
    for p in candidates:
        if p.is_file():
            pdfmetrics.registerFont(TTFont('Chinese',str(p),subfontIndex=0))
            bold=p.with_name('msyhbd.ttc')
            if bold.is_file():pdfmetrics.registerFont(TTFont('ChineseBold',str(bold),subfontIndex=0))
            pdfmetrics.registerFontFamily('Chinese',normal='Chinese',bold='ChineseBold' if bold.is_file() else 'Chinese',italic='Chinese',boldItalic='ChineseBold' if bold.is_file() else 'Chinese')
            return
    raise ValueError('缺少中文字体，请设置PDF_FONT指向中文TrueType字体')

def measurement_time(record, reading):
    captured=record['captured_at']
    evidence=record.get('date_evidence',{})
    if len(captured)<16 or evidence.get('reference') in ('spoken','reported'):
        return f"视频 {reading['timestamp']:.1f} 秒"
    timestamp=datetime.fromisoformat(captured)+timedelta(seconds=reading['timestamp'])
    return timestamp.strftime('%Y-%m-%d %H:%M')

def generate_report(kind, rows, balances, template=None,report_no=None):
    font()
    template=template or (rows[0].get('template',{}) if kind=='daily' and rows else {})
    from backend.template_defaults import without_standard_note,without_reading_times
    template=without_reading_times(without_standard_note(template))
    if kind == 'range' and not template.get('layout'):
        from backend.template_defaults import with_layout
        template = with_layout({'title': '电子天平日期范围校验统计记录', **template, 'kind': 'range'})
    if kind=='daily' and len(rows)>1:
        target=DATA/'reports'/f'daily-{secrets.token_hex(6)}.zip'
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as out:
            for index,r in enumerate(rows,1):
                p=generate_report(kind,[r],balances,template,report_no=f'{report_no}-{index:02d}' if report_no else None)
                out.write(p,f'{report_no}-{index:02d}_{r.get("record_no",r["id"])}.pdf' if report_no else p.name)
        return target
    target=DATA/'reports'/f'{kind}-{secrets.token_hex(6)}.pdf'
    style=ParagraphStyle('cn',fontName='Chinese',fontSize=9,leading=12 if kind=='daily' else 15,wordWrap='CJK')
    title=ParagraphStyle('title',parent=style,fontSize=19,leading=28,spaceAfter=15)
    available=(landscape(A4) if template.get('orientation')=='landscape' else A4)[0]-70
    def p(text): return Paragraph(escape(str(text)),style)
    def table(data,widths=None):
        if widths:widths=[value*available/sum(widths) for value in widths]
        t=Table([[p(x) if not isinstance(x,(Image,Paragraph)) else x for x in row] for row in data],colWidths=widths,repeatRows=1,hAlign='LEFT')
        padding=4 if kind=='daily' else 7
        t.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),'Chinese'),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e9eff3')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bac8d0')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),padding),('BOTTOMPADDING',(0,0),(-1,-1),padding)]))
        return t
    story=[]
    signature=lambda r:KeepTogether([p(template.get('signature_label','签名：')),Image(str(DATA/'signatures'/r['review']['signature']),width=95,height=36,kind='proportional') if r['review'].get('signature') else p('签名预览示例')])
    if kind=='inventory':
        story=[Paragraph(escape(template.get('title','电子天平清单')),title),p('生成时间：'+datetime.now().strftime('%Y-%m-%d %H:%M')),Spacer(1,12)]
        data=[['天平编号 / 唯一号','科室','量程 g / d mg','砝码组 / 标称质量 g','状态']]
        for b in balances:
            data.append([b['code']+' / '+b['unique'],b['department'],b['maximum']+' / '+b['division'],b['weight_group']+' / '+', '.join(x['nominal'] for x in b['rules']),'启用' if b['active'] else '停用'])
        story.append(table(data,[125,65,90,150,50]))
    elif kind=='daily':
        r=rows[0]; b=r['balance']
        story=[Paragraph(escape(template.get('title','电子天平日常校验记录表')),title)]
        data=[['项目','记录内容'],['记录编号',r.get('record_no',r['id'])],['科室',b['department']],['天平编号 / 唯一号',b['code']+' / '+b['unique']],['Max g / d mg',b['maximum']+' / '+b['division']],['内部校正方式',b['correction']],['拍摄日期',shooting_date(r) or '待核对'],['清洁 / 水平调节 / 内部校正是否通过',('是' if r['checks']['clean'] else '未确认')+' / '+('是' if r['checks']['level'] else '未确认')+' / '+r['checks']['internal']],['砝码组编号',b['weight_group']]]
        story.extend([table(data,[180,300]),Spacer(1,12)])
        names=['weighing','limits','value','grams','result']
        headings=['砝码 / 次数','限度 g','测量示值','换算 g','判定']
        data=[[template.get('column_titles',{}).get(key,heading) for key,heading in zip(names,headings)]]
        for i,rule in enumerate(b['rules']):
            for j in range(1,rule.get('repeats',3)+1):
                x=next((x for x in r['readings'] if x['rule_index']==i and x['repeat']==j),None)
                if x:
                    g=grams(x['value'],x['unit']); ok=grams(rule['lower'],'g')<=g<=grams(rule['upper'],'g')
                    data.append([f"{rule['nominal']}g / {j}",rule['lower']+' ~ '+rule['upper'],x['value']+x['unit'],str(g),'符合' if ok else '超限'])
                else: data.append([f"{rule['nominal']}g / {j}",rule['lower']+' ~ '+rule['upper'],'缺失','—','无效'])
        columns=template.get('columns',names)
        indexes=[names.index(name) for name in columns]
        data=[[row[i] for i in indexes] for row in data]
        widths=[(60,115,75,65,55)[i] for i in indexes]
        widths=[w*available/sum(widths) for w in widths]
        story.extend([table(data,widths),Spacer(1,12),p('外部校正结果：'+({'天平异常':'不合格','过程无效':'过程不合格'}.get(r['conclusion'],r['conclusion']))),p('备注：'+r['notes']),p('校验人员：'+r['operator_name']),p('复核意见：'+r['review']['opinion']),p('复核确认人：'+r['review']['name']+' / '+r['review']['at']),signature(r),p('复核签名表示已完成审核，不代表本次校验一定合格。'),p('原视频 SHA256：'+r['sha256']),p(template.get('footer',''))])
    if kind == 'range' and template.get('layout'):
        from backend.table_layout import grid_story
        by_day = {}
        for record in rows:
            date = shooting_date(record)
            by_day.setdefault((date or '')[:10], []).append(record)
        days = sorted(by_day)
        story = []
        for start in range(0, len(days), 5):
            if start:
                story.append(PageBreak())
            batch = [record for day in days[start:start + 5] for record in by_day[day]]
            story.extend(grid_story(template['layout'], kind, batch, balances, template, report_no, available, style))
    elif template.get('layout'):
        from backend.table_layout import grid_story
        story=grid_story(template['layout'],kind,rows,balances,template,report_no,available,style)
        if kind == 'daily':
            story.extend([Spacer(1, 8), p('拍摄日期：' + (shooting_date(rows[0]) or '待核对'))])
    elif report_no:story.insert(1,p('报告编号：'+report_no))
    def footer(canvas,doc):
        canvas.setFont('Chinese',8); canvas.setFillColor(colors.HexColor('#667788'))
        canvas.drawString(40,22,'校验记录'); canvas.drawRightString(canvas._pagesize[0]-40,22,f'第 {doc.page} 页')
    if kind!='daily' and template.get('footer') and not template.get('layout'):story.append(p(template['footer']))
    SimpleDocTemplate(str(target),pagesize=landscape(A4) if template.get('orientation')=='landscape' else A4,rightMargin=35,leftMargin=35,topMargin=35,bottomMargin=40).build(story,onFirstPage=footer,onLaterPages=footer)
    return target
