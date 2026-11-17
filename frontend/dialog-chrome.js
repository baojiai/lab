export function installDialogChrome(modal){
 const apply=()=>{if(!modal.firstElementChild)return;const previousClose=modal.querySelector('#cancel,#roi-cancel,#register-cancel');modal.querySelectorAll('#cancel,#roi-cancel,#register-cancel').forEach(button=>button.remove());if(modal.querySelector(':scope > .dialog-close'))return;const button=document.createElement('button');button.type='button';button.className='dialog-close';button.setAttribute('aria-label','关闭弹窗');button.textContent='×';button.onclick=()=>previousClose?previousClose.click():modal.close();modal.prepend(button);const heading=modal.querySelector('h2');if(heading)modal.setAttribute('aria-label',heading.textContent)};
 new MutationObserver(apply).observe(modal,{childList:true});
}
