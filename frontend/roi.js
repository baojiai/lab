// 图像与画布等宽等高，按实际图像尺寸换算坐标，避免竖屏留白造成偏移。
export function openRoiDialog(r,ui){
 const {$,modal,api,navigate,on,esc}=ui;
 const canAnalyze=!(r.readings.length&&r.analyzed_at);
 const canRefreshBalance=canAnalyze&&r.analyzed_at&&!r.readings.length;
 const unitMode=r.balance.stability_indicator==='unit_visible';
 const playerTime=$('#video')?.currentTime;
 const lastFrameTime=Math.max(0,Math.floor((r.duration-.1)*1000)/1000);
 const initialTime=Math.min(lastFrameTime,Math.max(0,Number.isFinite(playerTime)?Number(playerTime.toFixed(3)):0));
 modal.innerHTML=`<h2>框选天平显示区域</h2><div class="toolbar"><div><label for="roi-time">画面时间</label><input id="roi-time" type="number" min="0" max="${lastFrameTime}" step="any" value="${initialTime}"></div><button id="roi-load">切换画面</button></div><div class="roi-wrap" style="max-width:100%;margin:auto"><img id="roi-img" style="width:100%;height:auto;max-height:none;display:block" src="/api/records/${r.id}/frame?t=${initialTime}"><canvas id="roi-canvas" style="touch-action:none"></canvas></div><div id="roi-status" class="section-note">尚未框选</div><div class="actions"><button id="roi-preview">单帧试读</button></div><div id="roi-preview-result"></div><div class="dialog-footer"><button id="roi-cancel">稍后分析</button><button id="roi-auto">自动定位显示区域</button><button id="roi-start" class="primary">使用框选区域开始分析</button></div>`;
 modal.showModal();
 if(canRefreshBalance){
  const refresh=document.createElement('label');
  refresh.innerHTML='<input id="roi-refresh-balance" type="checkbox"> 使用天平清单中最新的砝码与稳定判定规则';
  $('.dialog-footer').before(refresh);
 }
 if(!canAnalyze){
  $('#roi-start').disabled=true;$('#roi-start').textContent='已有识别结果，仅支持试读';
  $('#roi-auto').disabled=true;
 }
 let roi=r.roi?Array.from(r.roi):null,start=null,previewed=false;
 const canvas=$('#roi-canvas'),img=$('#roi-img'),wrapper=img.parentElement;
 function render(){
  canvas.width=wrapper.clientWidth;canvas.height=img.clientHeight;
  if(!roi)return;
  const ctx=canvas.getContext('2d'),[x1,y1,x2,y2]=roi;
  ctx.strokeStyle='#3dffc1';ctx.lineWidth=2;ctx.fillStyle='#3dffc122';
  ctx.strokeRect(x1*canvas.width,y1*canvas.height,(x2-x1)*canvas.width,(y2-y1)*canvas.height);
  ctx.fillRect(x1*canvas.width,y1*canvas.height,(x2-x1)*canvas.width,(y2-y1)*canvas.height);
  $('#roi-status').textContent='选框：'+roi.map(x=>x.toFixed(3)).join(', ');
 }
 function loaded(){
  const ratio=img.naturalWidth/img.naturalHeight;
  wrapper.style.width=Math.min(modal.clientWidth-60,window.innerHeight*.48*ratio)+'px';
  render();
 }
 img.onload=loaded;if(img.complete&&img.naturalWidth)loaded();
 function pt(e){const b=img.getBoundingClientRect();return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height].map(x=>Math.max(0,Math.min(1,x)))}
 function draw(e){
  if(!start)return;const end=pt(e);
  roi=[Math.min(start[0],end[0]),Math.min(start[1],end[1]),Math.max(start[0],end[0]),Math.max(start[1],end[1])];
  previewed=false;$('#roi-preview-result').innerHTML='';render();
 }
 canvas.onpointerdown=e=>{start=pt(e);canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=draw;
 canvas.onpointerup=e=>{draw(e);start=null};
 on('#roi-load','click',()=>{const t=+$('#roi-time').value;if(!(t>=0&&t<r.duration))throw Error('请选择视频范围内的时间');previewed=false;img.src=`/api/records/${r.id}/frame?t=${t}`;$('#roi-preview-result').innerHTML=''});
 const refreshBalance=()=>!!$('#roi-refresh-balance')?.checked;
 if(canRefreshBalance)on('#roi-refresh-balance','change',()=>{previewed=false;$('#roi-preview-result').innerHTML=''});
 async function preview(automatic=false){
  if(!automatic&&(!roi||roi[2]-roi[0]<.01||roi[3]-roi[1]<.01))throw Error('请先框选完整数字和单位');
  const b=$('#roi-preview');b.disabled=true;$('#roi-preview-result').textContent='正在试读当前帧…';
  try{
   const result=await api(`/records/${r.id}/ocr-preview`,'POST',{roi:automatic?null:roi,timestamp:+$('#roi-time').value,refresh_balance:refreshBalance()});
   if(automatic){roi=result.roi;render()}
   previewed=!!result.reading&&result.confidence>=.8&&result.readable&&result.indicator?.status!=='unknown';
   const indicator=result.indicator;
   $('#roi-preview-result').innerHTML=`<div class="notice ${result.eligible_for_stability_window?'':'warn'}" style="margin-top:15px"><strong>${result.reading?'画面数字：'+esc(result.reading.value)+' '+esc(result.reading.unit):'未读到完整示值与单位'}</strong><p><strong>${esc(indicator?.message||'稳定状态无法确认')}</strong></p><img alt="实际送入识别的裁剪画面" src="${result.image}" style="display:block;max-width:100%;max-height:160px"><p class="section-note">识别文字：${result.lines.map(x=>esc(x.text)).join(' / ')||'未识别到文字'}${result.unit_recovered?' · 单位已通过复读确认':''}</p>${result.warnings.map(x=>`<p>${esc(x)}</p>`).join('')}</div>`;
   return previewed;
  }finally{b.disabled=false}
 }
 const autoPreview=document.createElement('button');
 autoPreview.type='button';autoPreview.id='roi-auto-preview';autoPreview.textContent='自动框选并试读当前帧';
 $('#roi-preview').after(autoPreview);
 on('#roi-preview','click',()=>preview());
 on('#roi-auto-preview','click',async()=>{
  autoPreview.disabled=true;
  try{await preview(true)}catch(error){$('#roi-preview-result').textContent=error.message}
  finally{autoPreview.disabled=false}
 });
 on('#roi-cancel','click',()=>modal.close());
 async function launch(box){await api(`/records/${r.id}/analyze`,'POST',{roi:box,refresh_balance:refreshBalance()});modal.close();await navigate('detail',r.id)}
 on('#roi-start','click',async()=>{if(!previewed&&!await preview())throw Error('当前框选未通过试读，请调整到数字和单位都完整后再分析');await launch(roi)});
 $('#roi-auto').textContent='整段自动定位并分析';
 on('#roi-auto','click',async()=>{const h=await api('/health');if(!h.yolo)throw Error('自动定位暂不可用，请手动框选并单帧试读');await launch(null)});
}
