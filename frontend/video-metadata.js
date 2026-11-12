// Read only MP4 atom headers and the movie header; never load the whole video.
export async function captureTime(file){
 const read=async(start,length)=>new DataView(await file.slice(start,start+length).arrayBuffer());
 async function boxes(start,end,depth=0){
  if(depth>2)return null;
  for(let pos=start;pos+8<=end;){
   const h=await read(pos,16);if(h.byteLength<8)return null;
   let size=h.getUint32(0),header=8;
   const kind=String.fromCharCode(...new Uint8Array(h.buffer,4,4));
   if(size===1){if(h.byteLength<16)return null;size=Number(h.getBigUint64(8));header=16}
   if(size===0)size=end-pos;
   if(!Number.isSafeInteger(size)||size<header||pos+size>end)return null;
   if(kind==='moov'){const value=await boxes(pos+header,pos+size,depth+1);if(value)return value}
   if(kind==='mvhd'){
    const data=await read(pos+header,20);if(data.byteLength<12)return null;
    const version=data.getUint8(0);
    const seconds=version===1?Number(data.getBigUint64(4)):version===0?data.getUint32(4):0;
    if(!seconds)return null;
    const date=new Date((seconds-2082844800)*1000);
    if(date.getUTCFullYear()<2000||date.getTime()>Date.now()+86400000)return null;
    const pad=n=>String(n).padStart(2,'0');
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
   }
   pos+=size;
  }
  return null;
 }
 return boxes(0,file.size);
}
