import test from 'node:test';
import assert from 'node:assert/strict';
import {captureTime} from '../frontend/video-metadata.js';

function atom(kind,payload){
 const result=new Uint8Array(8+payload.length),view=new DataView(result.buffer);
 view.setUint32(0,result.length);result.set(new TextEncoder().encode(kind),4);result.set(payload,8);return result;
}
for(const version of [0,1])test(`MP4 creation time version ${version}`,async()=>{
 const payload=new Uint8Array(20),view=new DataView(payload.buffer);
 payload[0]=version;
 const date=new Date(2026,10,1,12,30),seconds=date.getTime()/1000+2082844800;
 if(version)view.setBigUint64(4,BigInt(seconds));else view.setUint32(4,seconds);
 assert.equal(await captureTime(new Blob([atom('moov',atom('mvhd',payload))])),'2026-11-01T12:30');
});
test('missing and malformed metadata requires manual confirmation',async()=>{
 assert.equal(await captureTime(new Blob([new Uint8Array(20)])),null);
 const invalid=atom('moov',new Uint8Array(12));new DataView(invalid.buffer).setUint32(0,99999);
 assert.equal(await captureTime(new Blob([invalid])),null);
 assert.equal(await captureTime(new Blob([atom('moov',atom('mvhd',new Uint8Array(20)))])),null);
});
