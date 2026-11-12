function statusOf(r,i,j){return r.reading_statuses?.find(s=>s.rule_index===i&&s.repeat===j)||{state:'attention',label:'待核对',reasons:[]}}
function slots(rule){return Array.from({length:rule.repeats||3},(_,i)=>i+1)}

export function workbench(r,edit,ui){
 const {panel,esc,tag,btn,date,identityPanel,instrumentChecksPanel,speechPanel,verificationPanel}=ui;
 const count=r.balance.rules.reduce((n,rule)=>n+(rule.repeats||3),0),confirmed=r.readings.filter(x=>x.confirmed).length;
 const issues=r.assessment_issues||[];
 const rows=r.balance.rules.map((rule,i)=>slots(rule).map(j=>{
  const x=r.readings.find(x=>x.rule_index===i&&x.repeat===j),s=statusOf(r,i,j),ok=s.state==='confirmed';
  return `<tr class="weighing-row ${ok?'within-range':'needs-review'}" data-slot="${i}-${j}"><td><strong>${esc(rule.nominal)} g</strong><small>${esc(rule.lower)}～${esc(rule.upper)}</small></td><td>第${j}次</td><td><span class="num">${x?esc(x.value):'—'}</span> ${x?esc(x.unit):''}</td><td><span class="tag ${ok?'':'red'}">${esc(s.label)}</span>${x?`<small>${x.confirmation_source==='automatic'?'自动采纳':x.confirmed?'人工核验':'尚未确认'}</small>`:''}${s.reasons.length?`<details class="row-reasons"><summary>查看原因</summary>${s.reasons.map(reason=>`<p>${esc(reason)}</p>`).join('')}</details>`:''}</td><td>${x?`<button type="button" class="evidence-link" data-seek="${x.timestamp}" data-select-slot="${i}-${j}">${x.timestamp.toFixed(1)} 秒</button>`:'缺少证据'}</td><td>${edit?`<button type="button" data-ri="${i}" data-repeat="${j}">${x?'核对':'定位后填写'}</button>`:''}</td></tr>`;
 }).join('')).join('');
 const running=r.stability_review?.status==='running';
 return `<div class="work-notice ${issues.length?'incomplete':''}" role="status"><div><strong>${r.status==='reviewed'?'已复核':`称量 ${confirmed} / ${count} 已确认`}</strong><span>当前判定：${esc(r.conclusion)}</span>${issues.length?`<p>${esc(issues.slice(0,3).join('；'))}${issues.length>3?`，另有 ${issues.length-3} 项需核对`:''}</p>`:'<p>人员、设备与校验信息已完整。</p>'}</div><div class="actions">${edit?'<button type="button" data-open-instrument>核对仪器状态</button>':''}<button type="button" data-back-records>返回记录</button></div></div>
 <div class="workstation"><div class="evidence-column">
 ${panel('原始视频',`<div class="video-stage"><video id="video" src="/api/records/${r.id}/video" controls preload="metadata">${r.speech?.status==='completed'?`<track kind="subtitles" src="/api/records/${r.id}/subtitles?format=vtt" srclang="zh" label="语音字幕">`:''}</video></div><div class="evidence-controls"><button type="button" data-video-offset="-5">后退 5 秒</button><span id="video-position" aria-live="off">00:00 / ${Math.round(r.duration)} 秒</span><button type="button" data-video-offset="5">前进 5 秒</button><label for="video-speed">速度</label><select id="video-speed"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></div><div class="evidence-caption"><p id="selected-evidence" aria-live="polite">点击右侧证据时间，定位称量画面。</p>${edit?`<div class="actions">${btn('定位称量证据','evidence')}${btn(r.readings.length?'显示区域试读':'框选并开始分析','roi')}</div>`:''}<details><summary>视频文件信息</summary><p>${esc(r.filename)} · ${Math.round(r.size/1024/1024)} MB</p><p class="mono">SHA256 ${esc(r.sha256)}</p></details></div>`)}
 <details class="supporting-evidence"><summary>人员与天平编号 ${r.identity_status==='verified'&&r.balance_verified?'· 已匹配':'· 需核对'}</summary>${identityPanel(r,edit,{panel,esc,tag,btn,date})}</details>
 <details class="supporting-evidence" ${['conflict','ambiguous'].includes(r.speech?.date_match?.status)?'open':''}><summary>拍摄时间与语音字幕</summary>${speechPanel(r,edit,{panel,date,esc,btn})}</details>
 ${r.review?panel('复核结论',`<div class="panel-body">${tag(r.review.conclusion)}<p>${esc(r.review.opinion)}</p><small>${esc(r.review.name)} · ${date(r.review.at)}</small></div>`):''}
 </div><div class="weighing-column">${r.status==='failed'?`<div class="notice warn">${esc(r.stage)}</div>`:''}${running?`<div class="notice">${esc(r.stability_review.message)}<progress max="100" value="${r.stability_review.progress||0}"></progress></div>`:''}
 <section class="panel weighing-panel"><div class="panel-head"><h2>称量示值</h2><span>${confirmed} / ${count} 已确认</span></div><div class="table-wrap"><table class="weighing-table"><thead><tr><th>砝码 / 允许范围(g)</th><th>次数</th><th>确认示值</th><th>核对状态</th><th>视频证据</th><th>${edit?'操作':''}</th></tr></thead><tbody>${rows||'<tr><td colspan="6">尚未配置校验方案，请先关联方案后分析。</td></tr>'}</tbody></table></div>
 <div id="detail-instrument">${instrumentChecksPanel(r,edit,{panel,esc,btn,date})}</div><div class="work-submit"><span>初步结论：<strong>${esc(r.conclusion)}</strong></span><div class="actions">${edit?btn('提交复核','submit','primary'):''}${r.status==='reviewed'&&ui.role!=='operator'?btn('下载本次 PDF','pdf'):''}${ui.role==='reviewer'&&r.status==='pending'?btn('确认复核并锁定','review','primary')+btn('退回修改','return'):''}${edit&&r.readings.length?btn('复查稳定取点','stability-review'):''}${btn('查看趋势','trend')}</div></div></section>
 <details class="supporting-evidence"><summary>识别候选与异常说明</summary>${verificationPanel(r,edit,{panel,esc,btn})}${(r.ocr_warnings||[]).map(w=>`<p class="panel-body">${esc(w)}</p>`).join('')}</details>
 <details class="supporting-evidence"><summary>修改与处理记录（${r.audit.length}条）</summary><div class="panel-body">${r.audit.map(x=>`<div class="audit"><strong>${esc(x.action.replace('本地语音','语音'))}</strong> ${esc(x.actor)} <small>${date(x.at)}</small><details><summary>查看内容</summary><pre>${esc(x.detail)}</pre></details></div>`).join('')||'尚无操作记录'}</div></details>
 ${r.audit.some(x=>x.action==='导出记录报告')?`<details class="supporting-evidence"><summary>已生成报告</summary><div class="panel-body">${r.audit.filter(x=>x.action==='导出记录报告'&&(ui.role!=='operator'||JSON.parse(x.detail).kind==='daily'&&JSON.parse(x.detail).file.endsWith('.pdf'))).map(x=>`<p><a href="/api/report-files/${encodeURIComponent(JSON.parse(x.detail).file)}">${date(x.at)} 下载报告</a></p>`).join('')}</div></details>`:''}
 </div></div>`;
}

export function bindWorkbench(r,{on,navigate}){
 const video=document.getElementById('video');
 on('[data-back-records]','click',()=>navigate('records'));
 on('[data-open-instrument]','click',()=>document.querySelector('[data-action="notes"]')?.click());
 document.querySelectorAll('[data-video-offset]').forEach(button=>button.onclick=()=>video.currentTime=Math.max(0,Math.min(r.duration,video.currentTime+Number(button.dataset.videoOffset))));
 on('#video-speed','change',event=>video.playbackRate=Number(event.target.value));
 const updatePosition=()=>{const seconds=Math.floor(video.currentTime);document.getElementById('video-position').textContent=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')} / ${Math.round(r.duration)} 秒`};
 video.addEventListener('timeupdate',updatePosition);
 video.addEventListener('seeking',updatePosition);
 document.querySelectorAll('[data-seek]').forEach(button=>button.onclick=()=>{
  video.currentTime=Number(button.dataset.seek);
  document.querySelectorAll('[data-slot]').forEach(row=>row.classList.toggle('is-selected',row.dataset.slot===button.dataset.selectSlot));
  const [i,j]=button.dataset.selectSlot.split('-').map(Number),reading=r.readings.find(x=>x.rule_index===i&&x.repeat===j);
  document.getElementById('selected-evidence').textContent=`${r.balance.rules[i].nominal}g · 第${j}次 · ${reading.value} ${reading.unit} · 视频 ${reading.timestamp.toFixed(1)} 秒`;
  if(matchMedia('(max-width: 1000px)').matches)video.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});
 });
}
