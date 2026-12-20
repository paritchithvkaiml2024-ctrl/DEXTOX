// Deterministic capture-permission/race checks, not a physical camera quality test.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const nodes=new Map(),pending=[];let allowed=true,calls=0;
const byId=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,disabled:false,textContent:'',value:'',srcObject:null,reset(){},replaceChildren(){},removeAttribute(){}});return nodes.get(id);};
const getStream=()=>{calls++;return new Promise(resolve=>pending.push(resolve));};
const context=vm.createContext({byId,epoch:1,SpeechInput:null,window:{confirm:()=>allowed,addEventListener(){}},
  navigator:{mediaDevices:{getUserMedia:getStream,getDisplayMedia:getStream}},console,URL:{revokeObjectURL(){}}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/payments.js'),'utf8'),context);
function stream(){const track={stopped:false,stop(){this.stopped=true;},addEventListener(){}};return {track,getTracks:()=>[track],getVideoTracks:()=>[track]};}
(async()=>{
  allowed=false;await byId('payment-camera').onclick({currentTarget:byId('payment-camera')});assert.equal(calls,0,'App consent must precede platform capture');
  allowed=true;
  const first=byId('payment-camera').onclick({currentTarget:byId('payment-camera')});
  const second=byId('payment-screen').onclick({currentTarget:byId('payment-screen')});
  const a=stream(),b=stream();pending.shift()(a);await first;assert.equal(a.track.stopped,true,'Superseded permission result must stop its tracks');
  pending.shift()(b);await second;assert.equal(byId('payment-video').srcObject,b);
  byId('payment-stop-camera').onclick();assert.equal(b.track.stopped,true);assert.equal(byId('payment-video').srcObject,null);
  const third=byId('payment-camera').onclick({currentTarget:byId('payment-camera')});byId('payment-stop-camera').onclick();const c=stream();pending.shift()(c);await third;assert.equal(c.track.stopped,true,'Cancelled pending capture must never resume');
  console.log('Payment capture checks passed: explicit consent, competing permission results, cancellation, track cleanup.');
})().catch(error=>{console.error(error);process.exitCode=1;});
