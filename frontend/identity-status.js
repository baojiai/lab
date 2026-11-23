// 编号核验与仪器状态各自保存、各自展示，避免把“已保存”误读为身份已核验。
export function identityPanel(r,edit,ui){
 const {panel,esc,tag,btn,date}=ui;
 const confirmation=r.identity_confirmation;
 const identityLabels={unknown:'待核对人员编号',verified:'已核对一致',mismatch:'身份不一致'};
 const scan=r.identity_ocr||{};
 const identity=panel('人员与天平编号识别',`<div class="panel-body"><p>登录人员：${esc(r.operator_name)} / ${esc(r.operator_current_code||r.operator)}</p>${r.operator_current_code&&r.operator_current_code!==r.operator?`<p class="section-note">上传时账号编号：${esc(r.operator)}</p>`:''}<p>所选天平：${esc(r.balance.code)} / ${esc(r.balance.unique)}</p><p>视频人员编号：<strong>${esc(r.detected_operator||'尚未取得唯一结果')}</strong></p><p>视频天平编号：<strong>${esc(r.detected_balance||'尚未取得唯一结果')}</strong></p><p>人员匹配：<span class="tag ${r.identity_status==='verified'?'':'red'}">${esc(identityLabels[r.identity_status]||'待核对人员编号')}</span></p><p>天平匹配：<span class="tag ${r.balance_verified?'':'red'}">${r.balance_verified?'已匹配':'未匹配 / 待核对'}</span></p>${scan.status==='running'?`<div class="notice">${esc(scan.message)}<progress value="${scan.progress||0}" max="100"></progress>${scan.progress||0}%</div>`:''}${scan.status==='failed'?`<div class="notice warn">${esc(scan.message)}</div>`:''}${(r.identity_warnings||[]).map(x=>`<div class="notice warn">${esc(x)}</div>`).join('')}${edit?`<div class="actions">${btn(scan.status==='running'?'正在识别编号…':'从视频自动识别编号','identity-ocr','primary')}${btn('人工校正识别编号','identity')}</div>`:''}${(scan.candidates||[]).map(c=>`<div class="audit"><strong>${esc(c.code)}</strong> <small>${esc({person:'人员卡片',balance:'天平卡片',unclassified:'待分类编号'}[c.kind]||'编号')} · ${c.frames}帧 · ${c.confirmed_by_frames?'多帧一致':'需核对'}</small> <button data-identity-time="${c.timestamp}" style="padding:5px 8px">查看 ${c.timestamp.toFixed(1)} 秒卡片</button></div>`).join('')}${confirmation?`<details style="margin-top:16px"><summary>查看之前人工填写的编号</summary><p>人员：${esc(confirmation.person)} / 天平：${esc(confirmation.balance)}</p><p class="section-note">证据：${Number(confirmation.timestamp).toFixed(1)} 秒 · ${esc(confirmation.reason)}</p></details>`:''}</div>`);
 return identity;
}

export function instrumentChecksPanel(r,edit,{panel,esc,btn,date}){
 const checks=r.checks||{};
 const items=[['天平清洁',!!checks.clean,checks.clean?'已确认清洁':'尚未确认'],['水平调节',!!checks.level,checks.level?'已确认水平':'尚未确认'],['内部校正',['是','NA'].includes(checks.internal),checks.internal==='是'?'已通过':checks.internal==='NA'?'不适用 NA':checks.internal==='否'?'未通过':'尚未确认']];
 const range=r.range_evidence;
 const confirmation=r.range_confirmation;
 const rangeLabels={verified:'视频已识别 120 g → 41 g',not_found:'视频未识别到切换证据',unsupported:'当前天平未配置视频识别'};
 if(r.balance.dual)items.push(['双量程切换',r.range_confirmed,confirmation?'已人工补核':rangeLabels[range?.status]||(r.range_confirmed?'历史确认':'尚无视频识别结果')]);
 const complete=items.every(x=>x[1]);
 const action=edit?btn(r.status==='pending'?'修改仪器状态与备注':'核对仪器状态','notes','instrument-shortcut'):'';
 const evidenceTime=confirmation?.timestamp??(range?.status==='verified'?range.timestamp:null);
 const rangeVideo=Number.isFinite(evidenceTime)
  ? `<button class="evidence-link" data-identity-time="${evidenceTime}">查看切换证据 ${evidenceTime.toFixed(1)} 秒</button>` : '';
 const rangeReview=r.can_review_range?btn('补核量程切换','range-review'):'';
 const retry=edit&&r.can_retry_video_analysis?btn('重新识别视频','retry-video'):'';
 return panel('仪器状态确认',`<div class="panel-body"><div class="instrument-checks${r.balance.dual ? ' has-range-check' : ''}">${items.map(([name,ready,label])=>`<div class="instrument-check ${ready?'ready':'needs-attention'}"><strong>${ready?'✓':'!'} ${name}</strong><span>${esc(label)}</span></div>`).join('')}</div>${rangeVideo||rangeReview||retry?`<div class="actions">${rangeVideo}${rangeReview}${retry}</div>`:''}${confirmation?`<p class="section-note">量程补核：${esc(confirmation.name)} · ${date(confirmation.at)} · ${esc(confirmation.reason)}</p>`:''}<p class="section-note">备注：${esc(r.notes||'无')}</p>${r.checks_confirmation?`<p class="section-note">确认人：${esc(r.checks_confirmation.name)} · ${date(r.checks_confirmation.at)}</p>`:''}</div>`,`${action}<span class="tag ${complete?'':'red'}">${complete?'已完整确认':'尚未完整确认'}</span>`);
}

export function bindIdentityOcr(r,ui){
 const {$,on,api,navigate}=ui;
 on('[data-action="identity-ocr"]','click',async()=>{await api(`/records/${r.id}/identity-ocr`,'POST');await navigate('detail',r.id)});
 document.querySelectorAll('[data-identity-time]').forEach(b=>b.onclick=()=>{$('#video').currentTime=+b.dataset.identityTime;$('#video').scrollIntoView({behavior:'smooth',block:'center'})});
}
