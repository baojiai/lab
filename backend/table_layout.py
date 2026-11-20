"""Validated editable report grids and record-bound PDF rendering."""
import re
from xml.sax.saxutils import escape
from typing import Literal
from pydantic import BaseModel, Field, model_validator

FIELDS={'title','footer','report_no','record_no','department','balance_code','balance_unique','maximum','division','correction','calibration_time','upload_time','clean','level','internal','weight_group','conclusion','notes','operator','reviewer','review_time','opinion','signature','sha256','readings','records','balances'}
TOKEN=re.compile(r'\{\{([a-z_0-9]+)\}\}')
READING=re.compile(r'reading_([0-2])_([1-9]|10)_(nominal|lower|upper|value|grams|time|result)$')

class GridCell(BaseModel):
    row:int=Field(ge=0,le=79)
    col:int=Field(ge=0,le=11)
    rowspan:int=Field(default=1,ge=1,le=80)
    colspan:int=Field(default=1,ge=1,le=12)
    text:str=Field(default='',max_length=4000)
    align:Literal['left','center','right']='left'
    bold:bool=False
    font_size:int=Field(default=9,ge=6,le=24)
    background:str=Field(default='#ffffff',pattern=r'^#[0-9a-fA-F]{6}$')

class TableLayout(BaseModel):
    rows:int=Field(ge=1,le=80)
    cols:int=Field(ge=1,le=12)
    widths:list[float]=Field(min_length=1,max_length=12)
    heights:list[float]=Field(min_length=1,max_length=80)
    cells:list[GridCell]=Field(min_length=1,max_length=960)

    @model_validator(mode='after')
    def check_grid(self):
        if len(self.widths)!=self.cols or len(self.heights)!=self.rows:raise ValueError('行高或列宽数量与表格不一致')
        if any(not 10<=v<=1000 for v in self.widths) or any(not 10<=v<=160 for v in self.heights):raise ValueError('列宽须为10至1000，行高须为10至160')
        occupied=set()
        for cell in self.cells:
            if cell.row+cell.rowspan>self.rows or cell.col+cell.colspan>self.cols:raise ValueError('合并单元格超出表格范围')
            for row in range(cell.row,cell.row+cell.rowspan):
                for col in range(cell.col,cell.col+cell.colspan):
                    if (row,col) in occupied:raise ValueError('表格单元格重叠')
                    occupied.add((row,col))
            tokens=TOKEN.findall(cell.text)
            if any(t not in FIELDS and not READING.fullmatch(t) for t in tokens):raise ValueError('包含不支持的数据字段')
            if any(t in {'readings','records','balances','signature'} for t in tokens) and cell.text.strip() not in {f'{{{{{t}}}}}' for t in ('readings','records','balances','signature')}:
                raise ValueError('称量明细、汇总表和签名须独占一个单元格')
        if len(occupied)!=self.rows*self.cols:raise ValueError('表格存在缺少的单元格')
        return self


def grid_story(layout,kind,rows,balances,template,report_no,available,style):
    from reportlab.platypus import Table,TableStyle,Paragraph,Image
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib import colors
    from backend.store import DATA
    from backend.record_time import calibration_time
    from backend.domain import grams
    r=rows[0] if rows else {};b=r.get('balance') or (balances[0] if balances else {});review=r.get('review') or {};checks=r.get('checks') or {}
    value=calibration_time(r.get('captured_at'),r.get('speech',{}).get('candidates'),r.get('date_evidence'))
    values=dict(title=template.get('title',''),footer=template.get('footer',''),report_no=report_no or '',record_no=r.get('record_no',''),department=b.get('department',''),balance_code=b.get('code',''),balance_unique=b.get('unique',''),maximum=b.get('maximum',''),division=b.get('division',''),correction=b.get('correction',''),calibration_time=(value or '待核对').replace('T',' '),upload_time=r.get('imported_at','')[:16].replace('T',' '),clean='是' if checks.get('clean') else '未确认',level='是' if checks.get('level') else '未确认',internal=checks.get('internal',''),weight_group=b.get('weight_group',''),conclusion=r.get('conclusion',''),notes=r.get('notes',''),operator=r.get('operator_name',''),reviewer=review.get('name',''),review_time=review.get('at','')[:16].replace('T',' '),opinion=review.get('opinion',''),sha256=r.get('sha256',''))
    def para(text,ps):return Paragraph(escape(str(text)).replace('\n','<br/>'),ps)
    def detail_table(key,width,ps):
        if key=='readings':
            names=['weighing','limits','value','grams','result'];headings=['砝码 / 次数','限度 g','测量示值','换算 g','判定'];columns=template.get('columns',names)
            data=[[template.get('column_titles',{}).get(n,headings[names.index(n)]) for n in columns]]
            for i,rule in enumerate(b.get('rules',[])):
                for j in range(1,rule.get('repeats',3)+1):
                    x=next((x for x in r.get('readings',[]) if x['rule_index']==i and x['repeat']==j),None)
                    g=grams(x['value'],x['unit']) if x else None
                    item=dict(weighing=f"{rule['nominal']}g / {j}",limits=rule['lower']+' ~ '+rule['upper'],value=x['value']+x['unit'] if x else '缺失',grams=str(g) if x else '—',result=('符合' if grams(rule['lower'],'g')<=g<=grams(rule['upper'],'g') else '超限') if x else '无效')
                    data.append([item[n] for n in columns])
        elif key=='records':
            from backend.shooting_date import shooting_date
            data=[['记录编号','拍摄日期','天平','标称质量 / 各次示值','结论','校验人 / 复核人']]
            for item in rows:
                date=shooting_date(item)
                readings = []
                for index, rule in enumerate(item['balance']['rules']):
                    measurements = sorted((x for x in item['readings'] if x['rule_index'] == index), key=lambda x: x['repeat'])
                    values = '、'.join(f"{x['repeat']}: {x['value']}{x['unit']}" for x in measurements)
                    readings.append(f"{rule['nominal']}g：{values or '缺失'}")
                data.append([item.get('record_no',''),(date or '待核对').replace('T',' '),item['balance']['code'],'\n'.join(readings),item['conclusion'],item['operator_name']+' / '+item['review']['name']])
        else:
            data=[['天平编号 / 唯一号','科室','量程 g / 分度值 mg','砝码组 / 标称质量 g','状态']]
            data.extend([[x['code']+' / '+x['unique'],x['department'],x['maximum']+' / '+x['division'],x['weight_group']+' / '+', '.join(rule['nominal'] for rule in x['rules']),'启用' if x['active'] else '停用'] for x in balances])
        fractions = (.16, .15, .12, .33, .10, .14) if key == 'records' else [1/len(data[0])] * len(data[0])
        table=Table([[para(x,ps) for x in row] for row in data],colWidths=[width*f for f in fractions],repeatRows=1,splitInRow=1)
        table.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bac8d0')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e9eff3')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
        return table
    widths=[v*available/sum(layout['widths']) for v in layout['widths']]
    data=[['']*layout['cols'] for _ in range(layout['rows'])];commands=[('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bac8d0')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]
    for cell in layout['cells']:
        row,col=cell['row'],cell['col'];rs,cs=cell.get('rowspan',1),cell.get('colspan',1);size=cell.get('font_size',9)
        ps=ParagraphStyle('grid',parent=style,fontSize=size,leading=size*1.4,alignment={'left':0,'center':1,'right':2}[cell.get('align','left')])
        text=cell.get('text','');special=text.strip()[2:-2] if text.strip().startswith('{{') else ''
        if special in {'readings','records','balances'}:content=detail_table(special,max(20,sum(widths[col:col+cs])-12),ps)
        elif special=='signature':
            def signature(item):
                name=(item.get('review') or {}).get('signature')
                width=min(95,sum(widths[col:col+cs])-12)
                image=Image(str(DATA/'signatures'/name),width=width,height=36,kind='proportional') if name else para('签名预览示例' if item.get('id')=='PREVIEW-SAMPLE' else '—',ps)
                slot=Table([[image]],colWidths=[width],rowHeights=[36],hAlign='LEFT')
                slot.setStyle(TableStyle([('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
                return slot
            if kind == 'range' and len(rows) > 1:
                inner_width = sum(widths[col:col+cs]) - 12
                slots = max(1, min(len(rows), int(inner_width // 112)))
                cards = [[para(item['review']['name'], ps), signature(item)] for item in rows]
                lines = [cards[i:i+slots] for i in range(0, len(cards), slots)]
                content = Table(lines, colWidths=[inner_width/slots]*slots, splitInRow=1)
            else:
                content = signature(r)
        else:
            def resolve(match):
                key=match.group(1);binding=READING.fullmatch(key)
                if not binding:return str(values.get(key,''))
                i,j,field=binding.groups();i=int(i);j=int(j);rules=b.get('rules',[])
                if field=='time':return ''
                if i>=len(rules) or j>rules[i].get('repeats',3):return '—'
                rule=rules[i];x=next((x for x in r.get('readings',[]) if x['rule_index']==i and x['repeat']==j),None)
                if field in ('nominal','lower','upper'):return rule[field]
                if not x:return '缺失'
                g=grams(x['value'],x['unit'])
                return {'value':x['value']+' '+x['unit'],'grams':str(g),'result':'符合' if grams(rule['lower'],'g')<=g<=grams(rule['upper'],'g') else '超限'}[field]
            text=TOKEN.sub(resolve,text)
            content=para(text,ps)
            if cell.get('bold'):content=Paragraph('<b>'+escape(text).replace('\n','<br/>')+'</b>',ps)
        data[row][col]=content
        if rs>1 or cs>1:commands.append(('SPAN',(col,row),(col+cs-1,row+rs-1)))
        commands.append(('BACKGROUND',(col,row),(col+cs-1,row+rs-1),colors.HexColor(cell.get('background','#ffffff'))))
    table=Table(data,colWidths=widths,minRowHeights=layout['heights'],splitInRow=1,hAlign='LEFT')
    table.setStyle(TableStyle(commands))
    story=[table]
    # ReportLab cannot split a vertical span across pages. Continue its cells in page-sized grids.
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.platypus import PageBreak
    page_height=(landscape(A4) if template.get('orientation')=='landscape' else A4)[1]-87
    table.wrap(available,page_height)
    heights=table._rowHeights
    if sum(heights)>page_height and any(c.get('rowspan',1)>1 for c in layout['cells']):
        breaks=[0];running=0
        for index,height in enumerate(heights):
            if running+height>page_height and index>breaks[-1]:breaks.append(index);running=0
            running+=height
        breaks.append(layout['rows']);story=[];remaining={}
        for begin,end in zip(breaks,breaks[1:]):
            part=[row.copy() for row in data[begin:end]]
            styles=commands[:4].copy()
            for c in layout['cells']:
                r0,r1=c['row'],c['row']+c.get('rowspan',1);col=c['col'];cs=c.get('colspan',1)
                if r0>=end or r1<=begin:continue
                top,bottom=max(r0,begin)-begin,min(r1,end)-begin-1
                if bottom>top or cs>1:styles.append(('SPAN',(col,top),(col+cs-1,bottom)))
                styles.append(('BACKGROUND',(col,top),(col+cs-1,bottom),colors.HexColor(c.get('background','#ffffff'))))
                value=remaining.get((r0,col),data[r0][col] if r0>=begin else '')
                if r1>end and isinstance(value,Paragraph):
                    room=sum(heights[max(r0,begin):end])-8
                    if value.wrap(sum(widths[col:col+cs])-12,room)[1]>room:
                        parts=value.split(sum(widths[col:col+cs])-12,room)
                        if parts:value=parts[0];remaining[(r0,col)]=parts[1] if len(parts)>1 else ''
                        else:remaining[(r0,col)]=value;value=''
                    else:remaining[(r0,col)]=''
                part[top][col]=value
            piece=Table(part,colWidths=widths,minRowHeights=heights[begin:end],splitInRow=1,hAlign='LEFT')
            piece.setStyle(TableStyle(styles))
            if story:story.append(PageBreak())
            story.append(piece)
    # A saved grid may precede a device's larger repeat count; never silently omit those readings.
    bound={tuple(map(int,m.groups()[:2])) for c in layout['cells'] for token in TOKEN.findall(c.get('text','')) if (m:=READING.fullmatch(token))}
    extra=[x for x in r.get('readings',[]) if (x['rule_index'],x['repeat']) not in bound]
    if kind=='daily' and bound and extra and not any('{{readings}}' in c.get('text','') for c in layout['cells']):
        from reportlab.platypus import Spacer
        data=[['砝码 / 次数','测量示值']]+[[f"{b['rules'][x['rule_index']]['nominal']}g / {x['repeat']}",x['value']+' '+x['unit']] for x in extra]
        more=Table([[para(v,style) for v in row] for row in data],colWidths=[available/2]*2,repeatRows=1,splitInRow=1)
        more.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bac8d0')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e9eff3'))]))
        story.extend([Spacer(1,12),more])
    return story
