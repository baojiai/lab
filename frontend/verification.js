export function verificationPanel(r,edit,{panel,esc,btn}){
 const total=r.balance.rules.reduce((n,rule)=>n+(rule.repeats||3),0);
 const automatic=r.readings.filter(x=>x.confirmed&&x.confirmation_source==='automatic').length;
 const manual=r.readings.filter(x=>x.confirmed&&x.confirmation_source!=='automatic').length;
 const issues=r.assessment_issues||[];
 const performance=r.ocr_diagnostics?.performance;
 const stability=r.balance.stability_indicator==='unit_visible'?'屏幕显示重量单位':'左上角圆圈消失';
 const candidates=(r.candidates||[]).filter(c=>c.value&&c.unit);
 const assigned=new Set(r.readings.map(x=>x.candidate_id));
 const unassigned=candidates.filter(c=>!assigned.has(c.id));
 const mismatch=r.detected_balance&&!r.balance_verified&&![r.balance.code,r.balance.unique].includes(r.detected_balance);
 return panel('自动核验与待处理项',`<div class="panel-body">
  <p>识别到 <strong>${candidates.length}</strong> 个候选 · 已填入 ${r.readings.length} / ${total} · 自动采纳 ${automatic} / ${total} · 人工核验 ${manual} / ${total}</p>
  <p class="section-note">${stability}且示值连续稳定2秒，各次称量分配无冲突时自动采纳。超限读数仍保留并判为天平异常。</p>
  ${mismatch?`<div class="notice warn">视频天平为 <strong>${esc(r.detected_balance)}</strong>，本条记录使用 <strong>${esc(r.balance.code)}</strong> 的砝码规则。请先核对天平资料，再用正确的天平创建记录。</div>`:''}
  ${unassigned.length?`<div class="notice warn"><strong>未填入的候选（${unassigned.length}）</strong><p>当前表格按 ${esc(r.balance.rules.map(rule=>rule.nominal).join('、'))} g 分组。与砝码不匹配或组内名额已满的候选保留在这里。</p>
   ${!r.readings.length&&edit?'<p>请在天平资料中核对三组砝码标称值。修正后可在原记录重新分析，并选用最新天平资料。</p>':''}
   <ul>${unassigned.map(c=>`<li>${esc(c.value)} ${esc(c.unit)} · <button type="button" data-identity-time="${Number(c.timestamp)}">查看 ${Number(c.timestamp).toFixed(1)} 秒</button></li>`).join('')}</ul></div>`:''}
  ${issues.length?`<div class="notice warn"><strong>当前待处理：</strong><ul>${issues.map(x=>{const time=x.match(/视频 ([\d.]+) 秒/);return `<li>${esc(x)}${time?` <button data-identity-time="${Number(time[1])}">查看证据</button>`:''}</li>`}).join('')}</ul></div>`:'<div class="notice">称量证据与仪器状态已完整，可提交复核。</div>'}
  ${edit&&r.readings.some(x=>!x.confirmed)?btn('自动核验已有稳定示值','auto-verify','primary'):''}
  ${r.automatic_verification?.ambiguous_candidates?'<p class="section-note">候选缺失、多余或分配冲突，需要核对原视频后处理。</p>':''}
  ${performance?`<p class="section-note">本次识别耗时 ${Number(performance.elapsed_seconds).toFixed(2)} 秒${performance.cache==='video'?' · 复用本地相同视频与选框的视觉结果':' · 本地并行识别'}</p>`:''}
  ${r.status==='reviewed'?'<p class="section-note">此记录已复核锁定，保留当时的判定与确认历史；自动采纳规则只应用于新分析或尚可编辑的记录。</p>':''}
 </div>`);
}
