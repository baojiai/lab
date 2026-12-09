// 语音转写与校验日期确认界面；所有数据来自登录接口。
export function speechPanel(r,edit,ui){
 const {panel,date,esc,btn}=ui;
 const s=r.speech||{};
 const dateConflict=!r.captured_at&&(s.candidates||[]).length>1;
 return panel('语音字幕与校验日期',`<div class="panel-body"><p>拍摄日期：<strong>${esc(r.shooting_date_evidence?.date||'待核对')}</strong>　校验日期：<strong>${date(r.captured_at)}</strong> <small>${!r.captured_at?'待核对':r.date_evidence?.source==='speech_auto'?'语音自动提取':'已保存'}</small></p>${s.status==='running'?`<div class="notice">${esc(s.message?.replaceAll('本地',''))}<progress max="100" value="${s.progress||0}"></progress>${s.progress||0}%</div>`:s.status==='failed'?`<div class="notice warn">${esc(s.message?.replaceAll('本地',''))}</div>`:''}${s.date_match?`<div class="notice ${['conflict','ambiguous'].includes(s.date_match.status)?'warn':''}">${esc(s.date_match.message)}</div>`:''}<div class="actions">${edit?btn(s.status==='completed'?'重新识别语音':'识别语音并提取日期','speech','primary')+btn('核对校验时间','date')+btn('核对拍摄日期','shooting-date'):''}${s.status==='completed'?btn('下载 SRT 字幕','srt'):''}</div>${s.status==='completed'?`<h3 style="margin-top:22px">语音报次</h3>${(s.weighing_calls||[]).map(x=>`<div class="audit"><button data-speech-time="${x.timestamp}">回听 ${x.timestamp.toFixed(1)} 秒</button> ${x.mass_g?esc(x.mass_g)+'g · ':''}第${x.repeat}次 · ${esc(x.text)}</div>`).join('')||'<p>没有可靠报次，按视频稳定示值核对。</p>'}<h3 style="margin-top:22px">日期候选</h3>${dateConflict?'<p class="section-note">检测到多个不同的口述日期或时间，请回听后选用。</p>':''}${(s.candidates||[]).map(c=>`<div class="audit"><strong>${esc(c.datetime?.replace('T',' ')||c.date)}</strong> <button data-speech-time="${c.timestamp}" style="padding:5px 9px">回听 ${c.timestamp.toFixed(1)} 秒</button>${edit?` <button data-date-candidate="${c.id}" style="padding:5px 9px">采用这条口述</button>`:''}<p class="section-note">${esc(c.text)}</p></div>`).join('')||'<p class="muted">未识别到完整年月日，可回听字幕或补录日期。</p>'}<details style="margin-top:18px"><summary>查看全部字幕 ${(s.segments||[]).length}句</summary>${(s.segments||[]).map(x=>`<div class="audit"><button data-speech-time="${x.start}" style="padding:4px 8px">${x.start.toFixed(1)}s</button> ${esc(x.text)}</div>`).join('')||'<p class="muted">未检测到可转写语音，或视频没有音轨。</p>'}</details>`:''}</div>`)
}
let keyframeVersion=0;
function keyframePanel($){
 let figure=document.getElementById('speech-keyframe');
 if(figure)return figure;
 const stage=$('#video')?.closest('.video-stage');
 if(!stage)return null;
 figure=document.createElement('figure');
 figure.id='speech-keyframe';
 figure.className='speech-keyframe';
 figure.hidden=true;
 figure.innerHTML='<img id="speech-keyframe-image" alt="当前回听时段的关键帧"><figcaption><span id="speech-keyframe-caption" aria-live="polite"></span><a id="speech-keyframe-download" download>下载关键帧</a></figcaption>';
 stage.after(figure);
 return figure;
}
function showKeyframe($,record,time){
 const figure=keyframePanel($);
 if(!figure)return;
 const image=$('#speech-keyframe-image'),caption=$('#speech-keyframe-caption'),link=$('#speech-keyframe-download');
 const seconds=Number(time);
 if(!Number.isFinite(seconds))return;
 const version=++keyframeVersion,url=`/api/records/${encodeURIComponent(record.id)}/frame?t=${seconds}`;
 image.alt=`视频 ${seconds.toFixed(1)} 秒关键帧`;
 image.onload=()=>{if(version===keyframeVersion)figure.hidden=false};
 image.onerror=()=>{if(version!==keyframeVersion)return;caption.textContent=`无法获取视频 ${seconds.toFixed(1)} 秒关键帧`;link.hidden=true;figure.hidden=false};
 caption.textContent=`回听时段关键帧 · 视频 ${seconds.toFixed(1)} 秒`;
 link.hidden=false;
 link.href=url;
 link.download=`${record.record_no||record.id}-${seconds.toFixed(1)}秒关键帧.jpg`;
 figure.hidden=false;
 image.src=url;
}
export function bindSpeech(r,edit,ui){
 const {$,on,download,formModal,field,api,navigate,esc}=ui;
 document.querySelectorAll('[data-speech-time]').forEach(b=>b.onclick=()=>{const time=+b.dataset.speechTime;$('#video').currentTime=time;$('#video').play().catch(()=>{});showKeyframe($,r,time);$('#video').scrollIntoView({behavior:'smooth',block:'center'})});
 on('[data-action="speech"]','click',async()=>{if(r.speech?.status==='running')throw Error('语音正在识别，请等待完成');if(r.speech?.status==='completed'&&!confirm('重新识别语音？已保存的日期会保留。'))return;await api(`/records/${r.id}/speech`,'POST');await navigate('detail',r.id)});
 on('[data-action="srt"]','click',()=>download(`/records/${r.id}/subtitles?format=srt`));
 const showDate=(c)=>formModal('核对校验时间',
  (c?`<div class="notice">语音证据 ${c.timestamp.toFixed(1)} 秒 · ${esc(c.text)}</div>`:'')+
  field('日期',`<input type="date" name="day" required value="${esc(c?.date||r.calibration_time?.split('T')[0]||'')}">`)+
  field('时间',`<input type="time" name="clock" step="60" value="${esc((c?.datetime||r.calibration_time||'').length>=16?(c?.datetime||r.calibration_time).slice(11,16):'')}">`)+
  field('核对依据 / 修正原因',`<textarea name="reason" minlength="3" required>${c?'已核对视频口述：'+esc(c.text):''}</textarea>`),
  async fd=>{
   const day=fd.get('day');
   const clock=fd.get('clock');
   const body={captured_at:day+(clock?'T'+clock:''),reason:fd.get('reason')};
   const candidateId=c?.id;
   if(candidateId&&r.speech?.candidates?.some(x=>x.id===candidateId))body.candidate_id=candidateId;
   await api(`/records/${r.id}/date`,'PUT',body);
   await navigate('detail',r.id);
  },'保存');
 on('[data-action="shooting-date"]','click',()=>formModal('核对视频拍摄日期',
  field('拍摄日期',`<input type="date" name="day" required value="${esc(r.shooting_date_evidence?.date||'')}">`)+
  field('核对依据', '<textarea name="reason" minlength="3" maxlength="500" required placeholder="例如原始相机记录或视频画面中的日期"></textarea>'),
  async fd=>{
   await api(`/records/${r.id}/shooting-date`,'PUT',{day:fd.get('day'),reason:fd.get('reason')});
   await navigate('detail',r.id);
  },'保存'));
 on('[data-action="date"]','click',()=>showDate());
 document.querySelectorAll('[data-date-candidate]').forEach(b=>b.onclick=()=>showDate(r.speech.candidates.find(c=>c.id===b.dataset.dateCandidate)));
}
