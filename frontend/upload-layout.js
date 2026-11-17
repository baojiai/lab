export function arrangeUploadLayout(){
 const form=document.getElementById('upload-form'),entry=form.closest('.panel'),layout=entry.parentElement;
 const guide=layout.lastElementChild.querySelector('.panel');
 layout.className='upload-layout';guide.classList.add('upload-guide');entry.classList.add('upload-entry');
 layout.replaceChildren(guide,entry);
 const body=guide.querySelector('.panel-body'),list=document.createElement('ol');list.className='shooting-requirements';
 for(const heading of [...body.querySelectorAll('h3')]){const text=heading.nextElementSibling,item=document.createElement('li');heading.removeAttribute('style');heading.textContent=heading.textContent.replace(/^\d+\s*/,'');item.append(heading,text);list.append(item)}
 body.replaceChildren(list);
 const fields=document.createElement('div');fields.className='upload-fields';
 const controls=[...form.children].filter(el=>el.classList.contains('field')||el.classList.contains('grid2'));
 form.insertBefore(fields,controls[0]);
 for(const control of controls){if(control.classList.contains('grid2'))fields.append(...control.children);else fields.append(control)}
}
