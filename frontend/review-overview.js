export function reviewOverview(r,edit,esc){
 const checks=r.checks||{},total=r.balance.rules.reduce((n,rule)=>n+(rule.repeats||3),0);
 const confirmed=r.readings.filter(x=>x.confirmed).length;
 const instrument=!!checks.clean&&!!checks.level&&['是','NA'].includes(checks.internal);
 const values=r.reading_statuses?.length===total&&total>0&&r.reading_statuses.every(x=>x.state==='confirmed');
 const sections=[
  ['人员编号',r.identity_status==='verified',r.identity_status==='verified'?'已匹配':'需核对','detail-identity'],
  ['天平编号',r.balance_verified,r.balance_verified?'已匹配':'需核对','detail-identity'],
  ['拍摄时间',r.date_confirmed&&!!r.captured_at,r.date_confirmed&&r.captured_at?'已填写':'需核对','detail-date'],
  ['仪器状态',instrument,instrument?'已确认':'清洁 / 水平 / 校正待核对','detail-instrument'],
  ['称量数据',values,`${confirmed} / ${total} 已确认${confirmed===total&&!values?' · 仍有异常项':''}`,'detail-readings']
 ];
 const issues=r.assessment_issues||[];
 return `<section class="review-overview" aria-label="整条校验状态"><div class="review-overview-head"><div><h2>${r.status==='reviewed'?'本次校验已复核':issues.length?'本次校验还有待核对事项':'本次校验信息已完整'}</h2><p>初步判定：<strong>${esc(r.conclusion)}</strong>。称量卡片只表示单次读数状态，整条校验还包含人员、天平、时间和仪器状态。</p></div>${edit&&!instrument?'<button class="primary" data-complete-instrument>先核对仪器状态</button>':''}</div><div class="review-checklist">${sections.map(([name,ready,text,target])=>`<button type="button" class="review-check ${ready?'ready':'needs-attention'}" data-scroll-section="${target}"><strong>${ready?'✓':'!'} ${name}</strong><span>${esc(text)}</span></button>`).join('')}</div>${issues.length?`<div class="review-open-items"><strong>当前需关注：</strong><ul>${issues.map(issue=>`<li>${esc(issue)}</li>`).join('')}</ul>${edit?'<p>核对并保存后，系统会重新判定；仍可将不完整记录提交复核，结论保留为“过程无效”。</p>':''}</div>`:''}</section>`;
}

export function bindReviewOverview(){
 document.querySelectorAll('[data-scroll-section]').forEach(button=>button.onclick=()=>{
  const target=document.getElementById(button.dataset.scrollSection);
  const details=target?.querySelector('details');if(details)details.open=true;
  target?.scrollIntoView({behavior:'smooth',block:'start'});
 });
 document.querySelector('[data-complete-instrument]')?.addEventListener('click',()=>document.querySelector('[data-action="notes"]')?.click());
}
