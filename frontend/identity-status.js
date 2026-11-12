// 编号核验与仪器状态各自保存、各自展示，避免把“已保存”误读为身份已核验。
export function identityAndChecksPanels(r,edit,ui){
 const {panel,esc,tag,btn,date}=ui;
 const confirmation=r.identity_confirmation;
 const identityLabels={unknown:'待核对人员编号',verified:'已核对一致',mismatch:'身份不一致'};
 const scan=r.identity_ocr||{};
 const identity=panel('人员与天平编号识别',`<div class="panel-body"><p>登录人员：${esc(r.operator_name)} / ${esc(r.operator_current_code||r.operator)}</p>${r.operator_current_code&&r.operator_current_code!==r.operator?`<p class="section-note">上传时账号编号：${esc(r.operator)}（历史原编号保留）</p>`:''}<p>所选天平：${esc(r.balance.code)} / ${esc(r.balance.unique)}</p><p>视频人员编号：<strong>${esc(r.detected_operator||'尚未取得唯一结果')}</strong></p><p>视频天平编号：<strong>${esc(r.detected_balance||'尚未取得唯一结果')}</strong></p><p>人员匹配：${tag(identityLabels[r.identity_status]||'待核对人员编号')}</p><p>天平匹配：${tag(r.balance_verified?'已匹配':'未匹配 / 待核对')}</p>${scan.status==='running'?`<div class="notice">${esc(scan.message)}<progress value="${scan.progress||0}" max="100"></progress>${scan.progress||0}%</div>`:''}${scan.status==='failed'?`<div class="notice warn">${esc(scan.message)}</div>`:''}${(r.identity_warnings||[]).map(x=>`<div class="notice warn">${esc(x)}</div>`).join('')}${edit?`<div class="actions">${btn(scan.status==='running'?'正在识别编号…':'从视频自动识别编号','identity-ocr','primary')}${btn('人工校正识别编号','identity')}</div>`:''}<p class="section-note">自动OCR扫描视频前半段卡片，保留识别编号及证据时间，再与账号和天平资料匹配。不使用语音验证身份；未登记编号仍会显示。</p>${(scan.candidates||[]).map(c=>`<div class="audit"><strong>${esc(c.code)}</strong> <small>${esc({person:'人员卡片',balance:'天平卡片',unclassified:'待分类编号'}[c.kind]||'编号')} · ${c.frames}帧 · ${c.confirmed_by_frames?'多帧一致':'需核对'}</small> <button data-identity-time="${c.timestamp}" style="padding:5px 8px">查看 ${c.timestamp.toFixed(1)} 秒卡片</button></div>`).join('')}${confirmation?`<details style="margin-top:16px"><summary>查看之前人工填写的编号</summary><p>人员：${esc(confirmation.person)} / 天平：${esc(confirmation.balance)}</p><p class="section-note">证据：${Number(confirmation.timestamp).toFixed(1)} 秒 · ${esc(confirmation.reason)}</p></details>`:''}</div>`);
 const checks=r.checks||{},saved=r.checks_confirmation||checks.clean||checks.level||(checks.internal&&checks.internal!=='未确认');
 const complete=checks.clean&&checks.level&&['是','NA'].includes(checks.internal);
 const status=checks.internal==='否'?'内部校正未通过':complete?'仪器状态已确认':saved?'已保存，仍有未确认项':'仪器状态待确认';
 const instrument=panel('仪器状态与备注',`<div class="panel-body"><p>清洁：<strong>${checks.clean?'已确认清洁':'尚未确认'}</strong></p><p>水平调节：<strong>${checks.level?'已确认水平调节':'尚未确认'}</strong></p><p>内部校正是否通过：<strong>${esc(checks.internal==='是'?'已通过':checks.internal==='否'?'未通过':checks.internal==='NA'?'不适用（NA）':'尚未确认')}</strong></p><p>备注：${esc(r.notes||'无')}</p>${r.checks_confirmation?`<p class="section-note">保存人：${esc(r.checks_confirmation.name)} · ${date(r.checks_confirmation.at)}</p>`:''}${edit?btn('保存仪器状态与备注','notes'):''}<p class="section-note">只保存清洁、水平、内部校正和备注；人员与天平编号请在上方单独核验。</p></div>`,tag(status));
 return identity+instrument;
}

export function bindIdentityOcr(r,ui){
 const {$,on,api,navigate}=ui;
 on('[data-action="identity-ocr"]','click',async()=>{await api(`/records/${r.id}/identity-ocr`,'POST');await navigate('detail',r.id)});
 document.querySelectorAll('[data-identity-time]').forEach(b=>b.onclick=()=>{$('#video').currentTime=+b.dataset.identityTime;$('#video').scrollIntoView({behavior:'smooth',block:'center'})});
}
