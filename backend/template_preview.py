import base64
import io
import threading

_render_lock=threading.Lock()


def sample_record(balance,template):
    rows=[dict(rule_index=i,repeat=j,value=rule['nominal'],unit='g',timestamp=10+j*5) for i,rule in enumerate(balance['rules']) for j in range(1,rule.get('repeats',3)+1)]
    return dict(id='PREVIEW-SAMPLE',record_no='JL-预览',balance=balance,template=template,captured_at='2026-01-01T09:00',imported_at='2026-01-01T10:00',readings=rows,checks={'clean':True,'level':True,'internal':'是'},conclusion='校验有效',notes='模板预览样本，不是正式校验记录',operator_name='示例检验人员',sha256='预览样本',review={'name':'示例复核人员','signature':None,'opinion':'仅供版式预览','at':'2026-01-01T10:00'})


def render_pages(path):
    import pypdfium2 as pdfium
    result=[]
    with _render_lock:
        with pdfium.PdfDocument(str(path)) as document:
            for index in range(len(document)):
                page=document[index]
                bitmap=page.render(scale=1.35)
                image=bitmap.to_pil();buffer=io.BytesIO();image.save(buffer,format='PNG')
                result.append('data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode())
                image.close();bitmap.close();page.close()
    return result
