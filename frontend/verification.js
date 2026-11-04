export function verificationPanel(r,edit,{panel,esc,btn}){
 const automatic=r.readings.filter(x=>x.confirmed&&x.confirmation_source==='automatic').length;
 const manual=r.readings.filter(x=>x.confirmed&&x.confirmation_source!=='automatic').length;
 const issues=r.assessment_issues||[];
 const performance=r.ocr_diagnostics?.performance;
 return panel('自动核验与待处理项',`<div class="panel-body"><p>系统自动采纳 <strong>${automatic}</strong> / 9 · 人工核验 ${manual} / 9</p><p class="section-note">圆圈消失、示值连续稳定2秒、数字与单位清晰、九次称量分配无冲突时自动采纳，无需逐个点击。超限读数仍保留并判为天平异常。</p>${issues.length?`<div class="notice warn"><strong>当前待处理：</strong><ul>${issues.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`:'<div class="notice">称量证据与仪器状态已完整，可提交复核。</div>'}${edit&&r.readings.some(x=>!x.confirmed)?btn('自动核验已有稳定示值','auto-verify','primary'):''}${r.automatic_verification?.ambiguous_candidates?'<p class="section-note">候选缺失、多余或分配冲突，需要核对原视频后处理。</p>':''}${performance?`<p class="section-note">本次识别耗时 ${Number(performance.elapsed_seconds).toFixed(2)} 秒${performance.cache==='video'?' · 复用本地相同视频与选框的视觉结果':' · 本地并行识别'}</p>`:''}${r.status==='reviewed'?'<p class="section-note">此记录已复核锁定，保留当时的判定与确认历史；自动采纳规则只应用于新分析或尚可编辑的记录。</p>':''}</div>`);
}
