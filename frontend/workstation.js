export function bindWorkbench(r,{on,navigate,back}){
 const video=document.getElementById('video');
 on('[data-back-records]','click',()=>back?back():navigate('records'));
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
