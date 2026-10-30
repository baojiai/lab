export function openRegistration(ui){
 const {$,modal,api,on,esc,login,toast}=ui;
 modal.innerHTML=`<h2>新人注册</h2><p class="muted">注册检验人员账号，人员编号须与视频中展示的卡片一致。</p><form id="register-form"><div class="field"><label for="reg-code">人员编号 / 登录账号</label><input id="reg-code" name="code" placeholder="例如 JY001" pattern="[A-Za-z0-9][A-Za-z0-9_-]{1,29}" maxlength="30" autocomplete="username" required><p class="section-note">2～30位字母、数字、下划线或短横线；字母统一保存为大写。编号注册后用于卡片OCR匹配。</p></div><div class="field"><label for="reg-name">姓名</label><input id="reg-name" name="name" placeholder="请输入真实姓名" maxlength="40" autocomplete="name" required></div><div class="field"><label for="reg-password">密码</label><input id="reg-password" name="password" type="password" placeholder="至少10位" minlength="10" maxlength="128" autocomplete="new-password" required></div><div class="field"><label for="reg-confirm">确认密码</label><input id="reg-confirm" name="confirm_password" type="password" placeholder="再次输入密码" minlength="10" maxlength="128" autocomplete="new-password" required></div><p class="section-note">注册后可上传视频、核对示值和提交复核。复核人员及管理员权限由管理员分配。</p><div id="register-error" class="login-error" role="alert"></div><div class="dialog-footer"><button id="register-cancel" type="button">返回登录</button><button class="primary" id="register-submit">注册检验账号</button></div></form>`;
 modal.showModal();on('#register-cancel','click',()=>{history.replaceState(null,'',location.pathname+location.search);modal.close()});
 on('#register-form','submit',async e=>{
  e.preventDefault();const button=e.submitter;$('#register-error').textContent='';
  const body=Object.fromEntries(new FormData(e.target));body.code=body.code.trim().toUpperCase();body.name=body.name.trim();
  if(!body.name){$('#register-error').textContent='姓名不能为空';return}
  if(body.password!==body.confirm_password){$('#register-error').textContent='两次输入的密码不一致';return}
  button.disabled=true;
  try{
   const registered=await api('/register','POST',body);
   modal.innerHTML=`<h2>注册成功</h2><div class="notice">人员编号：<strong>${esc(registered.code)}</strong><br>姓名：${esc(registered.name)}<br>账号权限：检验人员</div><p>请使用该编号登录，并在拍摄时展示相同编号的人员卡片。</p><div class="dialog-footer"><button id="registration-login" class="primary">返回登录</button></div>`;
   on('#registration-login','click',()=>{history.replaceState(null,'',location.pathname+location.search);modal.close();login();$('input[name="code"]').value=registered.code;$('input[name="password"]').focus();toast('注册成功，请输入密码登录')});
  }catch(error){$('#register-error').textContent=error.message;button.disabled=false}
 });
}
