const key=(scope,kind)=>`report-template:${scope}:${kind}`;
export function rememberTemplateChoice(scope,kind,code){try{sessionStorage.setItem(key(scope,kind),code)}catch{}}
export function preferredTemplate(scope,kind,templates){
 let saved=null;try{saved=sessionStorage.getItem(key(scope,kind))}catch{}
 if(saved===''||templates.some(t=>t.code===saved&&t.kind===kind&&t.active))return saved;
 return kind==='daily'&&templates.some(t=>t.code==='default-daily'&&t.active)?'default-daily':'';
}
