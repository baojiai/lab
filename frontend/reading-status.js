export const readingLegend='<div class="reading-legend"><span class="reading-key confirmed">✓ 绿色：已确认且在允许范围内</span><span class="reading-key attention">! 红色：待处理、缺失或超限</span></div>';

export function readingCard(record,index,repeat,esc){
 const row=record.readings.find(x=>x.rule_index===index&&x.repeat===repeat);
 const status=record.reading_statuses?.find(x=>x.rule_index===index&&x.repeat===repeat)||{state:'attention',label:row?'待核对':'缺少称量',reasons:['请刷新页面查看核验状态']};
 const confirmed=status.state==='confirmed';
 const source=row?.confirmed?(row.confirmation_source==='automatic'?'自动采纳':'人工核验'):'';
 const stable=row?.stability_evidence;
 const stabilityLabel=stable?.method==='guided_frame'?'语音定位，单帧稳定标志与示值通过':stable?.mode==='unit_visible'?'单位可见且连续稳定2秒':'圆圈消失且连续稳定2秒';
 return `<div class="reading reading-${confirmed?'confirmed':'attention'} ${row?'':'missing'}" data-ri="${index}" data-repeat="${repeat}">
  <div class="reading-heading"><small>第 ${repeat} 次${source?' · '+source:''}</small><span class="reading-status">${confirmed?'✓':'!'} ${esc(status.label)}</span></div>
  <div class="value">${row?esc(row.value)+' <small>'+esc(row.unit)+'</small>':'缺少示值'}</div>
  <small>${row?'证据 '+row.timestamp.toFixed(1)+' 秒':'缺少本次称量证据'}</small>
  ${status.reasons.length?`<ul class="reading-reasons">${status.reasons.map(reason=>`<li>${esc(reason)}</li>`).join('')}</ul>`:''}
  ${row?`<div class="section-note">${stable?.status==='manual_frame'?'已按所选画面人工确认':stable?.status==='verified'?stabilityLabel:'待核对稳定证据'}</div><div class="section-note">原始：${esc(row.original?.value||'OCR 未读出')} ${esc(row.original?.unit||'')}</div>`:''}
 </div>`;
}
