export function logObjects(row,esc){
 const records=(row.record_links||[]).map(record=>`<a href="#record=${encodeURIComponent(record.id)}" data-record-link="${esc(record.id)}">${esc(record.number)}</a>`);
 const report=row.report_no?`<a href="/api/report-files/${encodeURIComponent(row.report_file)}" ${row.report_file?'':'aria-disabled="true"'}>${esc(row.report_no)}</a> · ${esc(row.report_kind)}`:'';
 return `<div class="log-object-links">${report}${records.length>5?`<details><summary>关联记录 ${records.length} 条</summary>${records.join(' ')}</details>`:records.join(' ')}${!report&&!records.length?'—':''}</div>`;
}
