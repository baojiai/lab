const roleLabels={admin:'管理员',operator:'检验人员',reviewer:'复核人员'};

function logTable(rows,{esc,date}){
 return `<div class="table-wrap"><table class="admin-log-table"><thead><tr><th>时间</th><th>流程动态</th></tr></thead><tbody>${rows.map(row=>`<tr><td>${date(row.at)}</td><td>${esc(row.summary)}</td></tr>`).join('')||'<tr><td colspan="2" class="empty">暂无流程记录</td></tr>'}</tbody></table></div>`;
}

export async function adminDashboard(ui){
 const {$,api,head,panel,esc,navigate}=ui;
 $('#content').innerHTML=head('系统工作台','')+'<div class="panel panel-body" role="status">正在读取账号与流程记录…</div>';
 const [users,logs]=await Promise.all([api('/users'),api('/audit')]);
 if(!ui.isCurrent())return;
 const stats=[['系统用户总数',users.length],['检验人员',users.filter(u=>u.role==='operator').length],['复核人员',users.filter(u=>u.role==='reviewer').length],['启用账号',users.filter(u=>u.active).length]];
 $('#content').innerHTML=head('系统工作台','')+`<div class="cards admin-stats">${stats.map(([title,count])=>`<button class="stat" type="button" data-manage-people><span>${title}</span><strong class="num">${count}</strong></button>`).join('')}</div>`+panel('最近流程动态',logTable(logs.slice(0,8),ui),'<button type="button" id="all-admin-logs">全部日志</button>');
 document.querySelectorAll('[data-manage-people]').forEach(button=>button.onclick=()=>navigate('people'));
 $('#all-admin-logs').onclick=()=>navigate('audit');
}

function userEditor(user,ui){
 const {formModal,field,esc,api,navigate}=ui;
 formModal(user?'编辑人员':'新增人员',field('人员编号',`<input name="code" value="${esc(user?.code||'')}" ${user?'readonly':''} pattern="[A-Za-z0-9_-]{2,30}" required>`)+field('姓名',`<input name="name" value="${esc(user?.name||'')}" required>`)+field('角色',`<select name="role">${Object.entries(roleLabels).map(([value,label])=>`<option value="${value}" ${user?.role===value?'selected':''}>${label}</option>`).join('')}</select>`)+field(user?'设置密码（留空保留）':'初始密码（至少10位）',`<input name="password" type="password" minlength="10" ${user?'':'required'} autocomplete="new-password">`)+`<label><input name="active" type="checkbox" ${!user||user.active?'checked':''}>启用账号</label>`,async fd=>{
  const body=Object.fromEntries(fd);body.active=fd.has('active');if(!body.password)delete body.password;
  if(!body.active&&!confirm('确认停用该人员？'))throw Error('已取消停用');
  await api('/users/'+encodeURIComponent(body.code),'PUT',body);await navigate('people');
 });
}

export async function adminPeople(ui){
 const {$,api,head,panel,esc,formModal,field,navigate}=ui;
 $('#content').innerHTML=head('人员管理','')+'<div class="panel panel-body" role="status">正在读取人员…</div>';
 const users=await api('/users');
 if(!ui.isCurrent())return;
 $('#content').innerHTML=head('人员管理','','<button class="primary" id="admin-add-user">新增人员</button>')+panel('人员账号',`<div class="table-wrap"><table><thead><tr><th>人员编号</th><th>姓名</th><th>角色</th><th>状态</th><th>复核签名</th><th>操作</th></tr></thead><tbody>${users.map(u=>`<tr><td class="mono">${esc(u.code)}</td><td>${esc(u.name)}</td><td>${esc(roleLabels[u.role])}</td><td><span class="tag ${u.active?'':'gray'}">${u.active?'启用':'停用'}</span></td><td>${u.role==='reviewer'?u.has_signature?'已绑定':'未绑定':'—'}</td><td><div class="admin-row-actions"><button data-admin-user="${esc(u.code)}">编辑人员</button>${u.role==='reviewer'?`<button data-admin-sign="${esc(u.code)}">${u.has_signature?'更换签名':'导入签名'}</button>`:''}</div></td></tr>`).join('')||'<tr><td colspan="6" class="empty">暂无人员账号</td></tr>'}</tbody></table></div>`);
 $('#admin-add-user').onclick=()=>userEditor(null,ui);
 document.querySelectorAll('[data-admin-user]').forEach(button=>button.onclick=()=>userEditor(users.find(u=>u.code===button.dataset.adminUser),ui));
 document.querySelectorAll('[data-admin-sign]').forEach(button=>button.onclick=()=>formModal('导入复核人员电子签名',field('PNG / JPEG（不超过2MB）','<input type="file" name="file" accept="image/png,image/jpeg" required>'),async fd=>{await api('/users/'+encodeURIComponent(button.dataset.adminSign)+'/signature','POST',fd);await navigate('people')}));
}

export async function adminPermissions(ui){
 const {$,api,head,panel,esc,navigate}=ui;
 $('#content').innerHTML=head('角色与权限','')+'<div class="panel panel-body" role="status">正在读取角色分配…</div>';
 const users=await api('/users');
 if(!ui.isCurrent())return;
 const duties=[['admin','账号维护、角色分配、复核签名绑定、流程日志'],['operator','视频上传、示值核对、仪器确认、提交复核'],['reviewer','校验复核、退回修改、报告导出、基础资料维护']];
 $('#content').innerHTML=head('角色与权限','','<button class="primary" id="manage-role-assignments">调整人员角色</button>')+panel('内置角色',`<div class="table-wrap"><table><thead><tr><th>角色</th><th>账号数</th><th>工作职责</th></tr></thead><tbody>${duties.map(([role,duty])=>`<tr><td><strong>${esc(roleLabels[role])}</strong></td><td>${users.filter(u=>u.role===role).length}</td><td class="role-duties">${duty}</td></tr>`).join('')}</tbody></table></div>`)+panel('当前角色分配',`<div class="table-wrap"><table><thead><tr><th>人员编号</th><th>姓名</th><th>角色</th><th>状态</th></tr></thead><tbody>${users.map(u=>`<tr><td>${esc(u.code)}</td><td>${esc(u.name)}</td><td>${esc(roleLabels[u.role])}</td><td>${u.active?'启用':'停用'}</td></tr>`).join('')}</tbody></table></div>`);
 $('#manage-role-assignments').onclick=()=>navigate('people');
}

export async function adminLogs(ui){
 const {$,api,head,panel}=ui;
 $('#content').innerHTML=head('操作日志','')+'<div class="panel panel-body" role="status">正在读取流程日志…</div>';
 const logs=await api('/audit');if(!ui.isCurrent())return;$('#content').innerHTML=head('操作日志','')+panel('流程记录（最多500条）',logTable(logs,ui));
}
