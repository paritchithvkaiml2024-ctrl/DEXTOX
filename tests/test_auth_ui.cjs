// Authentication controller regressions; real-browser verification supplements this fixture.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
function fixture(){
  const nodes=new Map(), storage=new Map();
  const node=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,value:'',textContent:'',
    classList:{add(){},remove(){}},reset(){},replaceChildren(){},focus(){},querySelector(){return node('submit');}});return nodes.get(id);};
  const c=vm.createContext({document:{getElementById:node},navigator:{},
    window:{addEventListener(){}},sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
    setInterval:()=>1,clearInterval(){},fetch:async()=>({status:200,ok:true,json:async()=>({role:'patient',vision:false})})});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8'),c);
  vm.runInContext('refreshAssistance=async()=>{};refreshGuidance=async()=>{};',c);
  return {c,node,storage,run:code=>vm.runInContext(code,c)};
}
(async()=>{
  const a=fixture(),b=fixture();
  a.run("savedToken('fictional-a')");assert.equal(a.run('savedToken()'),'fictional-a');assert.equal(b.run('savedToken()'),'');
  a.c.refreshPayments=async()=>{throw Error('module unavailable');};
  await a.run("login('fictional-a')");assert.equal(a.node('login').hidden,true);assert.equal(a.run('token'),'fictional-a');
  assert.match(a.node('status').textContent,/module is unavailable/);
  a.c.fetch=async()=>({status:401,ok:false,json:async()=>({detail:'Access token has expired.'})});
  await assert.rejects(a.run("api('activities')"));assert.equal(a.run('token'),'');assert.equal(a.run('savedToken()'),'');assert.equal(a.node('login').hidden,false);
  const d=fixture();await d.run("login('fictional-d')");d.c.fetch=async()=>{throw Error('offline');};
  await d.node('logout').onclick();assert.equal(d.run('token'),'');assert.equal(d.node('patient').hidden,true);assert.match(d.node('status').textContent,/could not be verified/);
  const e=fixture();e.c.fetch=async()=>({status:401,ok:false,json:async()=>({detail:'invalid'})});
  await assert.rejects(e.run("login('invalid')"));assert.equal(e.node('login').hidden,false);assert.equal(e.run('savedToken()'),'');
  assert.doesNotMatch(fs.readFileSync(path.join(__dirname,'../web/index.html'),'utf8'),/id="reset"/);
  console.log('Authentication UI regressions passed: isolated storage, module failure, expiry, failed login, offline logout, reset collision.');
})().catch(e=>{console.error(e);process.exitCode=1;});
