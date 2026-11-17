export function minuteTime(value){
 if(!value)return '待核对';
 const text=String(value).replace('T',' ');
 if(text.length>=16)return text.slice(0,16);
 if(text.length>=13)return text.slice(0,13)+':--';
 return text.slice(0,10)+' --:--';
}
