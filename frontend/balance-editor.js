export const hasPlan=b=>b.rules?.length===3&&!!b.weight_group;

function pptLimits(text){
 const parts=/^(\d+)(?:\.(\d+))?$/.exec(text.trim());
 if(!parts)return null;
 const fraction=parts[2]||'',value=BigInt(parts[1]+fraction),scale=fraction.length+4;
 if(value===0n)return null;
 const decimal=n=>{const digits=n.toString().padStart(scale+1,'0');return (digits.slice(0,-scale)+'.'+digits.slice(-scale)).replace(/\.?0+$/,'');};
 return [decimal(value*9995n),decimal(value*10005n)];
}

export async function openBalanceBasics(b,options,ui){
 const {code='',onSaved}=options||{}, {api,formModal,field,esc,navigate}=ui;
 const base=b||{code,unique:'',brand:'',model:'',department:'',location:'',maximum:'',division:'',correction:'手动触发',dual:false,active:true,notes:'',rules:[],weight_group:'',plan_id:'',plan_version:0};
 const plans=await api('/calibration-plans');
 formModal(b?'编辑天平基本资料':'录入新天平',`<div class="grid2">${Object.entries({code:'天平编号',unique:'出厂序列号 / 资产唯一号',brand:'品牌',model:'型号',department:'所属科室 / 使用位置',maximum:'最大量程 g',division:'分度值 mg',correction:'内部校正方式'}).map(([key,label])=>field(label,`<input name="${key}" value="${esc(base[key]||'')}" ${key==='code'?(b?'readonly':'pattern="[A-Za-z0-9_-]{2,30}" maxlength="30"'):''} required>`)).join('')}</div><label><input type="checkbox" name="dual" ${base.dual?'checked':''}>双量程天平</label>${field('详细使用位置',`<input name="location" value="${esc(base.location||'')}">`)}${field('备注',`<textarea name="notes">${esc(base.notes||'')}</textarea>`)}<label><input type="checkbox" name="active" ${base.active?'checked':''}>启用天平</label>${!b?field('校验方案',`<select name="plan_id"><option value="">暂不关联，仅保存基本资料</option>${plans.filter(p=>p.active).map(p=>`<option value="${esc(p.code)}">${esc(p.name)} · ${p.dual?'双量程':'单量程'}</option>`).join('')}</select>`):``}`,async fd=>{
  const out={...base};
  for(const key of ['code','unique','brand','model','department','location','maximum','division','correction','notes'])out[key]=fd.get(key);
  out.code=out.code.trim().toUpperCase();out.dual=fd.has('dual');out.active=fd.has('active');
  if(!b)out.plan_id=fd.get('plan_id');
  if(!out.active&&!confirm('确认停用天平？历史记录仍保留。'))return;
  const saved=await api(b?'/balances/'+encodeURIComponent(out.code):'/balances',b?'PUT':'POST',out);
  if(onSaved)await onSaved(saved);else await navigate('settings');
 },'保存基本资料');
}

export async function assignPlan(balance,ui){
 const {api,formModal,field,esc,navigate}=ui;
 const plans=(await api('/calibration-plans')).filter(p=>p.active&&p.dual===balance.dual);
 formModal('关联校验方案',`<p>天平 ${esc(balance.code)} · ${balance.dual?'双量程':'单量程'}</p>${plans.length?field('选择方案',`<select name="plan_id" required>${plans.map(p=>`<option value="${esc(p.code)}">${esc(p.name)} · 砝码组 ${esc(p.weight_group)} · 第${p.version}版</option>`).join('')}</select>`):'<div class="notice warn">没有匹配的启用方案，请先在下方“校验方案”中新增。</div>'}`,async fd=>{
  if(!fd.get('plan_id'))throw Error('请先新增匹配的校验方案');
  await api('/balances/'+encodeURIComponent(balance.code)+'/plan','PUT',{plan_id:fd.get('plan_id')});await navigate('settings');
 },'关联方案');
}

export async function renderPlans(ui){
 const {$,api,panel,esc,on,formModal,field,navigate}=ui;
 const [plans,groups]=await Promise.all([api('/calibration-plans'),api('/weight-groups')]);
 if(ui.isCurrent&&!ui.isCurrent())return;
 $('#content').insertAdjacentHTML('beforeend',panel('校验方案',`<div class="panel-body"><button id="new-calibration-plan">新增校验方案</button>${plans.map(p=>`<div class="audit"><strong>${esc(p.name)}</strong> · ${p.dual?'双量程':'单量程'} · ${p.rules.map(r=>`${esc(r.nominal)}g × ${r.repeats||3}`).join(' / ')} · ${p.active?'启用':'停用'} <button data-edit-plan="${esc(p.code)}">编辑方案</button></div>`).join('')}</div>`));
 function edit(plan){
  const base=plan||{code:'',name:'',dual:false,weight_group:'',stability_indicator:'circle_absent',active:true,rules:Array.from({length:3},()=>({nominal:'',lower:'',upper:'',range:'单量程',repeats:3}))};
  formModal(plan?'编辑校验方案':'新增校验方案',field('方案编号',`<input name="code" required pattern="[A-Za-z0-9_-]{2,40}" value="${esc(base.code)}" ${plan?'readonly':''}>`)+field('方案名称',`<input name="name" required value="${esc(base.name)}">`)+`<label><input name="dual" type="checkbox" ${base.dual?'checked':''}>适用于双量程</label>`+field('整盒砝码组',`<select name="weight_group" required><option value="">请选择已维护的砝码组</option>${groups.filter(g=>g.active).map(g=>`<option value="${esc(g.code)}" ${g.code===base.weight_group?'selected':''}>${esc(g.name)} / ${esc(g.code)}</option>`).join('')}</select>`)+field('稳定判定',`<select name="stability_indicator"><option value="circle_absent">左上角圆圈消失</option><option value="unit_visible" ${base.stability_indicator==='unit_visible'?'selected':''}>稳定后显示重量单位</option></select>`)+base.rules.map((rule,i)=>`<h3>第${i+1}种标准砝码</h3><div class="grid2">${Object.entries({nominal:'标称质量 g',lower:'允许下限(g)',upper:'允许上限(g)',range:'量程操作要求',repeats:'重复次数 1～10'}).map(([key,label])=>field(label,`<input name="${i}-${key}" value="${esc(rule[key]??3)}" ${key==='repeats'?'type="number" min="1" max="10"':''} required>`)).join('')}</div>`).join('')+`<label><input type="checkbox" name="active" ${base.active?'checked':''}>启用方案</label>`,async fd=>{
   if(!confirm('发布校验方案？已关联设备及历史记录保留原版本；需要使用新版本时请重新关联。'))return;
   const out={name:fd.get('name'),dual:fd.has('dual'),weight_group:fd.get('weight_group'),stability_indicator:fd.get('stability_indicator'),active:fd.has('active'),rules:[0,1,2].map(i=>Object.fromEntries(['nominal','lower','upper','range','repeats'].map(k=>[k,k==='repeats'?Number(fd.get(i+'-'+k)):fd.get(i+'-'+k)])))};
   await api('/calibration-plans/'+encodeURIComponent(fd.get('code')),'PUT',out);await navigate('settings');
  },'发布方案');
  const form=document.querySelector('#modal-form');
  for(let index=0;index<3;index++){
   const nominal=form.elements.namedItem(`${index}-nominal`);
   const calculate=document.createElement('button');calculate.type='button';calculate.textContent='按 ±0.05% 计算上下限';
   nominal.after(calculate);
   calculate.onclick=()=>{
    const limits=pptLimits(nominal.value);
    if(!limits){nominal.setCustomValidity('请输入大于零的十进制标称质量');nominal.reportValidity();return;}
    nominal.setCustomValidity('');
    form.elements.namedItem(`${index}-lower`).value=limits[0];
    form.elements.namedItem(`${index}-upper`).value=limits[1];
    if(form.elements.namedItem('dual').checked){
     const required={100:'120g量程',20:'41g量程',2:'41g量程'}[Number(nominal.value)];
     if(required)form.elements.namedItem(`${index}-range`).value=required;
    }
   };
   nominal.addEventListener('input',()=>nominal.setCustomValidity(''));
  }
 }
 on('#new-calibration-plan','click',()=>edit());document.querySelectorAll('[data-edit-plan]').forEach(b=>b.onclick=()=>edit(plans.find(p=>p.code===b.dataset.editPlan)));
}
