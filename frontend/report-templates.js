import {mountGrid} from './table-grid.js';
const headings={weighing:'砝码 / 次数',limits:'限度 g',value:'测量示值',grams:'换算 g',result:'判定'};
const kinds={daily:'单日校验报告',range:'日期范围统计',inventory:'天平清单'};
export async function templateEditor(code,ui){
 const {$,api,head,esc,back,toast}=ui;
 const content=$('#content');content.innerHTML=head('报告模板','')+'<div class="panel panel-body" role="status">正在读取模板…</div>';
 const templates=await api('/templates');if($('#content')!==content)return;
 const existing=templates.find(t=>t.code===code);
 let draft=existing?structuredClone(existing):{code:'TPL-'+crypto.randomUUID().slice(0,8),name:'新建日常校验模板',kind:'daily',title:'电子天平日常校验记录表',orientation:'portrait',columns:Object.keys(headings),column_titles:{},signature_label:'签名：',footer:'',active:true};
 let grid=null,sample=null,sequence=0,timer,controller,closed=false;
 const leave=()=>{closed=true;clearTimeout(timer);controller?.abort();back()};
 content.addEventListener('template-dispose',()=>{closed=true;clearTimeout(timer);controller?.abort()},{once:true});
 content.innerHTML=`<div class="page-head"><h1>${existing?'修改报告模板':'新增报告模板'}</h1><div class="actions template-actions"><button id="cancel-template-edit" type="button">取消本次编辑</button><button class="primary" type="submit" form="template-editor-form">保存模板</button><button class="editor-close" id="close-template-editor" type="button" aria-label="关闭模板编辑">×</button></div></div><form id="template-editor-form"><div class="panel template-properties"><div class="field"><label for="template-code">模板编号</label><input id="template-code" name="code" pattern="[A-Za-z0-9_-]{2,40}" required ${existing?'readonly':''} value="${esc(draft.code)}"></div><div class="field"><label for="template-name">模板名称</label><input id="template-name" name="name" required maxlength="80" value="${esc(draft.name)}"></div><div class="field"><label for="template-kind">报告类型</label><select id="template-kind" name="kind" ${code==='default-daily'?'disabled':''}>${Object.entries(kinds).map(([value,label])=>`<option value="${value}" ${draft.kind===value?'selected':''}>${label}</option>`).join('')}</select></div><div class="field"><label for="template-orientation">纸张方向</label><select id="template-orientation" name="orientation"><option value="portrait" ${draft.orientation==='portrait'?'selected':''}>纵向</option><option value="landscape" ${draft.orientation==='landscape'?'selected':''}>横向</option></select></div><label class="template-active"><input name="active" type="checkbox" ${draft.active?'checked':''} ${code==='default-daily'?'disabled':''}>启用模板</label></div><div id="template-editor-error" role="alert"></div><div class="template-workspace"><section class="panel"><div class="panel-head"><h2>表格设计</h2></div><div id="template-column-options" class="template-column-options"></div><div class="template-paper" id="template-design"></div></section><section class="panel template-real-preview"><div class="panel-head"><h2>实际报告预览</h2><button id="refresh-template-preview" type="button">刷新预览</button></div><div id="template-preview-status" role="status"></div><div id="template-preview-pages"></div></section></div></form>`;
 function collect(){const form=$('#template-editor-form');if(!form)return draft;const get=name=>form.elements.namedItem(name);return {...draft,layout:grid?.value()??draft.layout,code:get('code').value.trim(),name:get('name').value,kind:get('kind').value,orientation:get('orientation').value,active:get('active').checked,title:get('title')?.value||draft.title,footer:get('footer')?.value??draft.footer,signature_label:get('signature_label')?.value||draft.signature_label,columns:draft.columns?.length?draft.columns:Object.keys(headings),column_titles:{...draft.column_titles,...Object.fromEntries([...form.querySelectorAll('[data-column-heading]')].map(el=>[el.dataset.columnHeading,el.value]))}}}
 function design(){
  $('#template-column-options').innerHTML='';
  $('#template-design').innerHTML=`<div class="grid-document-properties"><label for="design-title">报告标题</label><input id="design-title" name="title" required maxlength="80" value="${esc(draft.title)}"><label for="design-footer">表尾备注</label><textarea id="design-footer" name="footer" maxlength="500">${esc(draft.footer||'')}</textarea><input type="hidden" name="signature_label" value="${esc(draft.signature_label||'签名：')}"></div><div id="free-table-editor"></div>`;
  const save=document.querySelector('[form=template-editor-form]');save.disabled=!draft.layout;if(!draft.layout){grid=null;$('#free-table-editor').innerHTML='<p role="status">正在读取表格版式…</p>';return}grid=mountGrid($('#free-table-editor'),draft.layout,{esc,toast,changed:()=>schedulePreview()});
 }
 async function preview(){
  clearTimeout(timer);draft=collect();const version=++sequence;controller?.abort();controller=new AbortController();$('#template-preview-status').textContent='正在生成实际报告…';
  try{const response=await fetch('/api/template-preview?format=images',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(draft),signal:controller.signal});if(!response.ok){const error=await response.json();throw Error(typeof error.detail==='string'?error.detail:'请检查模板名称、标题及表头是否填写完整')}
   const result=await response.json();if(closed||version!==sequence||$('#content')!==content)return;sample=result.sample;if(!grid){draft={...collect(),layout:structuredClone(sample.template.layout)};design()}$('#template-preview-pages').removeAttribute('aria-busy');
   $('#template-preview-pages').innerHTML=result.pages.map((src,index)=>`<figure><img src="${src}" alt="实际报告预览第${index+1}页"><figcaption>第 ${index+1} 页</figcaption></figure>`).join('');$('#template-preview-status').textContent=`共 ${result.pages.length} 页`;
  }catch(error){if(error.name==='AbortError'||closed||$('#content')!==content)return;$('#template-preview-status').textContent=error.message;$('#template-preview-pages').replaceChildren();$('#template-preview-pages').removeAttribute('aria-busy')}
 }
 function schedulePreview(delay=650){clearTimeout(timer);sequence++;controller?.abort();$('#template-preview-pages').setAttribute('aria-busy','true');$('#template-preview-status').textContent='正在更新预览…';timer=setTimeout(preview,delay)}
 design();preview();
 $('#template-editor-form').addEventListener('input',()=>schedulePreview());
 $('#template-editor-form').addEventListener('change',event=>{if(event.target.matches('[name=kind],[data-template-column]')){draft=collect();draft.layout=null;grid=null;draft.columns=Object.keys(headings);design()}schedulePreview(100)});
 $('#refresh-template-preview').onclick=preview;$('#cancel-template-edit').onclick=leave;$('#close-template-editor').onclick=leave;
 $('#template-editor-form').onsubmit=async event=>{
  event.preventDefault();const button=event.submitter,notice=$('#template-editor-error');button.disabled=true;notice.textContent='';draft=collect();
  try{await api('/templates/'+encodeURIComponent(draft.code),'PUT',{...draft,base_version:existing?.version??0});toast('模板已保存');leave()}
  catch(error){
   notice.textContent=error.message;
   if(error.status===409){
    const link=document.createElement('a');link.href='#/template-editor/'+encodeURIComponent(draft.code);link.target='_blank';link.rel='noopener';link.textContent='在新窗口打开已发布版本';notice.append(' ',link);
   }
  }finally{button.disabled=false}
 };
}
