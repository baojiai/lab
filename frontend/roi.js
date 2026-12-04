// 图像与画布等宽等高，按实际图像尺寸换算坐标，避免竖屏留白造成偏移。
export function openRoiDialog(r,ui,useLatestBalance=false){
 const {$,modal,api,on,esc}=ui;
 const canAnalyze=!r.readings.length;
 const canRefreshBalance=canAnalyze&&r.analyzed_at&&!r.readings.length;
 const playerTime=$('#video')?.currentTime;
 const lastFrameTime=Math.max(0,Math.floor((r.duration-.1)*1000)/1000);
 const initialTime=Math.min(lastFrameTime,Math.max(0,Number.isFinite(playerTime)?Number(playerTime.toFixed(3)):0));
 modal.innerHTML=`<h2>框选天平显示区域</h2><div class="toolbar"><div><label for="roi-time">画面时间</label><input id="roi-time" type="number" min="0" max="${lastFrameTime}" step="any" value="${initialTime}"></div><button id="roi-load">切换画面</button></div><div class="roi-wrap" style="max-width:100%;margin:auto"><img id="roi-img" style="width:100%;height:auto;max-height:none;display:block" src="/api/records/${r.id}/frame?t=${initialTime}"><canvas id="roi-canvas" style="touch-action:none"></canvas></div><div id="roi-status" class="section-note">尚未框选</div><div class="actions"><button id="roi-preview">单帧试读</button></div><div id="roi-preview-result"></div><div class="dialog-footer"><button id="roi-cancel">稍后分析</button><button id="roi-auto">自动定位显示区域</button><button id="roi-start" class="primary">使用框选区域开始分析</button></div>`;
 modal.showModal();
 if(canRefreshBalance){
  const refresh=document.createElement('label');
  refresh.innerHTML='<input id="roi-refresh-balance" type="checkbox"> 使用天平清单中最新的砝码与稳定判定规则';
  refresh.querySelector('input').checked=useLatestBalance;
  $('.dialog-footer').before(refresh);
 }
 if(!canAnalyze){
  $('#roi-start').disabled=true;$('#roi-start').textContent='已有称量记录';
  $('#roi-auto').disabled=true;
 }
 let roi=r.roi?Array.from(r.roi):null,start=null,previewed=false;
 let loadedTime=initialTime,revision=0,trial=null;
 const addPanel=document.createElement('div');
 addPanel.hidden=true;
 addPanel.innerHTML=`<label for="roi-value">确认示值</label> <input id="roi-value" type="text" inputmode="decimal" autocomplete="off" size="12"> <label for="roi-unit">单位</label> <select id="roi-unit"><option>g</option><option>mg</option></select> <label for="roi-rule">加入砝码组</label> <select id="roi-rule"><option value="">请选择</option>${(r.balance.rules||[]).map((rule,i)=>`<option value="${i}">${esc(rule.nominal)} g</option>`).join('')}</select> <button id="roi-add" type="button">加入称量记录</button><p id="roi-placement" role="status"></p>`;
 $('#roi-preview-result').after(addPanel);
 function resetPreview(){
  revision++;trial=null;previewed=false;addPanel.hidden=true;
  $('#roi-preview-result').textContent='';
 }
 function placement(){
  const chosen=$('#roi-rule').value;
  const group=r.readings.filter(x=>String(x.rule_index)===chosen);
  const full=chosen!=='' && group.length>=(r.balance.rules[Number(chosen)].repeats||3);
  const duplicate=trial && r.readings.some(x=>Math.abs(x.timestamp-trial.timestamp)<2);
  const raw=$('#roi-value').value.trim();
  const valid=/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw) && Number.isFinite(Number(raw)) && Number(raw)!==0;
  $('#roi-add').disabled=!valid || !trial || chosen==='' || full || duplicate;
  $('#roi-placement').textContent=!valid?'请按当前画面填写非零示值。':duplicate?'所选时间已有称量或距已有记录不足2秒。':full?'该砝码组已满。':chosen===''?'请选择该次使用的砝码。':
   `按视频时间将排为第 ${group.filter(x=>x.timestamp<trial.timestamp).length+1} 次，同组记录按时间重新编号。`;
 }
 function suggestGroup(){
  const grams=Number($('#roi-value').value)/($('#roi-unit').value==='mg'?1000:1);
  const distances=r.balance.rules.map(rule=>Math.abs(grams-Number(rule.nominal))/Number(rule.nominal));
  const nearest=Math.min(...distances);
  $('#roi-rule').value=nearest<=.1 && distances.filter(x=>x===nearest).length===1?String(distances.indexOf(nearest)):'';
  placement();
 }
 on('#roi-value','input',suggestGroup);
 on('#roi-unit','change',suggestGroup);
 on('#roi-rule','change',placement);
 on('#roi-add','click',async()=>{
  if(!trial)return;
  const button=$('#roi-add');button.disabled=true;
  $('#roi-placement').textContent='正在保存人工确认的示值…';
  try{
   const result=await api(`/records/${r.id}/roi-reading`,'POST',{...trial,value:$('#roi-value').value.trim(),unit:$('#roi-unit').value,rule_index:Number($('#roi-rule').value),review_token:r.review_token});
   modal.close();await ui.updateRecord();
   ui.toast(`已加入 ${result.nominal} g 第 ${result.repeat} 次（${result.timestamp} 秒）`);
  }catch(error){
   if(String(error.message).includes('卸载回零')&&confirm('未自动找到清晰的卸载回零画面（可能被手或砝码遮挡）。\n\n请确认你已回看视频：本次称量与相邻称量之间，确实取下砝码并回零。\n\n确认后按人工确认记录，写入审计。')){
    try{
     const result=await api(`/records/${r.id}/roi-reading`,'POST',{...trial,value:$('#roi-value').value.trim(),unit:$('#roi-unit').value,rule_index:Number($('#roi-rule').value),review_token:r.review_token,confirm_unload:true});
     modal.close();await ui.updateRecord();
     ui.toast(`已加入 ${result.nominal} g 第 ${result.repeat} 次（${result.timestamp} 秒，人工确认回零）`);
     return;
    }catch(retryError){button.disabled=false;$('#roi-placement').textContent=retryError.message;return}
   }
   button.disabled=false;$('#roi-placement').textContent=error.message}
 });
 on('#roi-time','input',resetPreview);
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
  resetPreview();render();
 }
 canvas.onpointerdown=e=>{start=pt(e);canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=draw;
 canvas.onpointerup=e=>{draw(e);start=null};
 on('#roi-load','click',()=>{const t=+$('#roi-time').value;if(!(t>=0&&t<r.duration))throw Error('请选择视频范围内的时间');resetPreview();loadedTime=t;img.src=`/api/records/${r.id}/frame?t=${t}`;$('#roi-preview-result').innerHTML=''});
 const refreshBalance=()=>!!$('#roi-refresh-balance')?.checked;
 if(canRefreshBalance)on('#roi-refresh-balance','change',resetPreview);
 async function preview(automatic=false){
  if(!automatic&&(!roi||roi[2]-roi[0]<.01||roi[3]-roi[1]<.01))throw Error('请先框选完整数字和单位');
  if($('#roi-time').value==='' || +$('#roi-time').value!==loadedTime || !img.complete || !img.naturalWidth)throw Error('请先切换并加载所选时间的画面');
  resetPreview();
  const requestRevision=revision;
  const b=$('#roi-preview');b.disabled=true;$('#roi-preview-result').textContent='正在试读当前帧…';
  try{
   const result=await api(`/records/${r.id}/ocr-preview`,'POST',{roi:automatic?null:roi,timestamp:+$('#roi-time').value,refresh_balance:refreshBalance()});
   if(requestRevision!==revision || !modal.open || !b.isConnected)return false;
   if(automatic){roi=result.roi;render()}
   previewed=!!result.reading&&result.confidence>=.8&&result.readable&&result.indicator?.status!=='unknown';

   $('#roi-preview-result').innerHTML=`<div class="notice ${result.eligible_for_stability_window?'':'warn'}" style="margin-top:15px"><strong>${result.reading?'画面数字：'+esc(result.reading.value)+' '+esc(result.reading.unit):'未读到完整示值与单位'}</strong><img alt="实际送入识别的裁剪画面" src="${result.image}" style="display:block;max-width:100%;max-height:160px"><p class="section-note">识别文字：${result.lines.map(x=>esc(x.text)).join(' / ')||'未识别到文字'}${result.unit_recovered?' · 单位已通过复读确认':''}</p>${result.warnings.filter(x=>!x.includes('连续稳定2秒')).map(x=>`<p>${esc(x)}</p>`).join('')}</div>`;
   if(!refreshBalance() && r.balance.rules?.length){
    trial={timestamp:loadedTime,roi:[...roi]};
    $('#roi-value').value=result.reading?.value??'';
    $('#roi-unit').value=result.reading?.unit??'g';
    addPanel.hidden=false;suggestGroup();
   }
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
 async function launch(box){await api(`/records/${r.id}/analyze`,'POST',{roi:box,refresh_balance:refreshBalance()});modal.close();await ui.updateRecord()}
 on('#roi-start','click',async()=>{if(!previewed&&!await preview())throw Error('当前框选未通过试读，请调整到数字和单位都完整后再分析');await launch(roi)});
 $('#roi-auto').textContent='整段自动定位并分析';
 on('#roi-auto','click',async()=>{const h=await api('/health');if(!h.yolo)throw Error('自动定位暂不可用，请手动框选并单帧试读');await launch(null)});
}
