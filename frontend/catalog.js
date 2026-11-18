const columnNames={weighing:'砝码与次数',limits:'允许范围',value:'原单位示值',grams:'换算值 g',time:'读取时间',result:'判定'};
export async function renderCatalog(ui){
 const {$,on,api,formModal,field,panel,esc,navigate,modal,me}=ui;
 const [groups,templates]=await Promise.all([api('/weight-groups'),api('/templates')]);
 if(ui.isCurrent&&!ui.isCurrent())return;
 $('#content').insertAdjacentHTML('beforeend',panel('整盒砝码组',`<div class="panel-body"><button id="new-group">新增砝码组</button>${groups.map(g=>`<div class="audit"><strong>${esc(g.code)} · ${esc(g.name)}</strong>　${esc(g.masses.join(' / '))} g · ${g.active?'启用':'停用'} <button data-group="${esc(g.code)}">编辑</button></div>`).join('')}</div>`)+panel('报告模板',`<div class="panel-body"><button id="new-template">新增模板</button>${templates.map(t=>`<div class="audit template-list-row"><div><strong>${esc(t.name)}</strong><span>${esc({daily:'单日校验报告',range:'日期范围统计',inventory:'天平清单'}[t.kind])} · 版本 ${t.version} · ${t.active?'启用':'停用'}</span></div><button data-template="${esc(t.code)}">修改模板</button></div>`).join('')}</div>`));

 if(me.role==='admin'){
  const backup=await api('/backups');
  $('#content').insertAdjacentHTML('beforeend',panel('自动备份',`<form id="backup-settings" class="panel-body"><p>备份覆盖校验记录、原视频、签名、证据和已导出报告，并校验每个文件。服务运行期间按周期执行；备份目录为 backups，请按备份制度另存到独立介质。</p><p>最近成功：${esc(backup.last_success||'尚未执行')}<br>${esc(backup.error||'')}</p><label><input name="enabled" type="checkbox" ${backup.enabled?'checked':''}>启用定期备份</label>${field('备份间隔 小时，6～168',`<input name="interval_hours" type="number" min="6" max="168" value="${backup.interval_hours||24}" required>`)}<div class="actions"><button>保存备份设置</button><button type="button" id="backup-now">立即备份</button><button type="button" id="backup-refresh">刷新状态</button></div><p id="backup-message" role="status"></p></form>`));
  on('#backup-settings','submit',async e=>{e.preventDefault();const fd=new FormData(e.target);await api('/backups','PUT',{enabled:fd.has('enabled'),interval_hours:Number(fd.get('interval_hours'))});await navigate('settings')});
  on('#backup-now','click',async()=>{$('#backup-message').textContent=(await api('/backups','POST')).message});
  on('#backup-refresh','click',()=>navigate('settings'));
 }
 function groupDialog(g){formModal(g?'维护砝码组':'新增砝码组',field('整盒唯一编号',`<input name="code" required maxlength="80" value="${esc(g?.code||'')}" ${g?'readonly':''}>`)+field('名称',`<input name="name" required value="${esc(g?.name||'')}">`)+field('盒内标称质量 g，用逗号或空格分隔',`<input name="masses" required value="${esc(g?.masses.join(', ')||'')}">`)+field('备注',`<textarea name="notes">${esc(g?.notes||'')}</textarea>`)+`<label><input name="active" type="checkbox" ${g?.active===false?'':'checked'}>启用</label>`,async fd=>{if(!fd.has('active')&&!confirm('停用后该砝码组不能用于新校验，确认停用？'))return;await api('/weight-groups/'+encodeURIComponent(fd.get('code')),'PUT',{name:fd.get('name'),masses:fd.get('masses').split(/[，,\s]+/).filter(Boolean),notes:fd.get('notes'),active:fd.has('active')});await navigate('settings')})}
 on('#new-group','click',()=>groupDialog());document.querySelectorAll('[data-group]').forEach(b=>b.onclick=()=>groupDialog(groups.find(g=>g.code===b.dataset.group)));
 on('#new-template','click',()=>navigate('template-editor'));document.querySelectorAll('[data-template]').forEach(button=>button.onclick=()=>navigate('template-editor',button.dataset.template));
}
