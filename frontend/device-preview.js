// Local video frames are sent only to this system's authenticated local OCR.
export async function suggestDevice(file,{api,balances,currentFile,status}){
 const video=document.createElement('video'),canvas=document.createElement('canvas');
 const url=URL.createObjectURL(file);video.preload='auto';video.muted=true;
 function event(name){return new Promise((resolve,reject)=>{const timer=setTimeout(()=>done(new Error('视频读取超时，请手动确认天平')),10000);function done(error){clearTimeout(timer);video.removeEventListener(name,ok);video.removeEventListener('error',bad);error?reject(error):resolve()}const ok=()=>done(),bad=()=>done(new Error('浏览器无法解码视频，请手动确认天平'));video.addEventListener(name,ok,{once:true});video.addEventListener('error',bad,{once:true})})}
 try{
  const ready=event('loadeddata');video.src=url;await ready;
  const end=Math.min(video.duration/2,30),hits=new Map();
  for(let time=.1;time<end;time+=2){
   if(currentFile()!==file)return null;
   status(`正在读取视频开头的天平卡片 ${Math.round(time)} / ${Math.round(end)} 秒…`);
   const seeked=event('seeked');video.currentTime=time;await seeked;
   const scale=Math.min(1,1280/video.videoWidth);canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);
   canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.9));
   const form=new FormData();form.set('file',blob,'frame.jpg');form.set('timestamp',time);
   const result=await api('/device-preview','POST',form);
   for(const code of new Set(result.codes)){if(!hits.has(code))hits.set(code,[]);hits.get(code).push(time)}
  }
  const candidates=[...hits].filter(([,times])=>times.length>=2);
  if(candidates.length!==1){status(candidates.length?'检测到多个天平编号，请结合原视频选择。':'未得到多帧一致的天平编号，请手动选择；正式分析仍会核验。');return null}
  const [code,times]=candidates[0];
  if(!balances.some(b=>b.code===code&&b.active)){status(`视频编号 ${code} 尚未登记或已停用，请联系管理员核对。`);return null}
  status(`已从 ${times.length} 帧识别到 ${code}，请核对后开始分析。`);return code;
 }finally{video.removeAttribute('src');video.load();URL.revokeObjectURL(url)}
}
