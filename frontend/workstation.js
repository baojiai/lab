export function bindWorkbench(r,{on,navigate},keepVideo=false){
 const video=document.getElementById('video');
 on('[data-back-records]','click',()=>navigate('records'));
 on('[data-open-instrument]','click',()=>document.querySelector('[data-action="notes"]')?.click());
 if(!keepVideo){
  document.querySelectorAll('[data-video-offset]').forEach(button=>button.onclick=()=>video.currentTime=Math.max(0,Math.min(r.duration,video.currentTime+Number(button.dataset.videoOffset))));
  on('#video-speed','change',event=>video.playbackRate=Number(event.target.value));
  const updatePosition=()=>{const seconds=Math.floor(video.currentTime);document.getElementById('video-position').textContent=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')} / ${Math.round(r.duration)} 秒`};
  video.addEventListener('timeupdate',updatePosition);
  video.addEventListener('seeking',updatePosition);
 }
 document.querySelectorAll('[data-seek]').forEach(button=>button.onclick=()=>{
  video.currentTime=Number(button.dataset.seek);
  const [i,j]=button.dataset.selectSlot.split('-').map(Number);
  selectReading(r,r.readings.find(x=>x.rule_index===i&&x.repeat===j));
  if(matchMedia('(max-width: 1000px)').matches)video.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});
 });
}

export function selectReading(record,reading){
 const slot=reading ? `${reading.rule_index}-${reading.repeat}` : '';
 document.querySelectorAll('[data-slot]').forEach(row=>row.classList.toggle('is-selected',row.dataset.slot===slot));
 document.getElementById('selected-evidence').textContent=reading
  ? `${record.balance.rules[reading.rule_index].nominal}g · 第${reading.repeat}次 · ${reading.value} ${reading.unit} · 视频 ${reading.timestamp.toFixed(1)} 秒`
  : '';
}
