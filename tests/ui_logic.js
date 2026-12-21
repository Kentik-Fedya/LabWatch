// Lightweight UI regression without a browser download. Exercises actual JS with
// a minimal DOM stub (not a visual or accessibility browser test).
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map(), listeners=new Map();
const get=sel=>{if(!nodes.has(sel))nodes.set(sel,{innerHTML:'',textContent:'',value:'',open:false,classList:{add(){},remove(){}},addEventListener(){},showModal(){this.open=true},close(){this.open=false}});return nodes.get(sel)};
const ctx=vm.createContext({console,location:{origin:'https://test.invalid'},document:{querySelector:get,addEventListener(type,fn,capture){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push({fn,capture})},activeElement:null},sessionStorage:{removeItem(){}},setInterval(){},setTimeout(){},clearTimeout(){},URL,FormData:class{constructor(form){this.form=form}*[Symbol.iterator](){yield* Object.entries(this.form.fields)} }});
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../labwatch/web/app.js'),'utf8'),ctx);
const run=x=>vm.runInContext(x,ctx);
assert.equal(run("normalizeDevice(' labwatch: qa-01 ')"),'QA-01');
run("snap={staff:{role:'admin',id:'qa'},demo:false,ai_model:null,devices:[{id:'QA-01',label:'Test',room:'QA',state:'ready',issued:false},{id:'QA-02',label:'Unknown',room:'QA',state:'offline',issued:true,readiness_reason:'Нет связи'}],loans:[{device_id:'QA-02',borrower:'U-01',opened:1,returned:null}],incidents:[],audit:[],counts:{total:2,ready:1,issued:1,incidents:0}}");
let html=run('checkout()');assert.match(html,/id="issue-options"><option value="QA-01"/);assert.match(html,/id="return-options"><option value="QA-02"/);assert.match(html,/name="manual_confirmed"/);assert.match(html,/data-action="quick-return" data-id="QA-02"/);
assert.match(run('deviceBadge(snap.devices[1])'),/Нет связи.*Выдан/);
assert.match(run('tableDevices(snap.devices)'),/Нет связи/);
assert.equal(run("formObj({id:'checkout-form',fields:{device:'QA-01',borrower:'U-01'},elements:{manual_confirmed:{checked:false}}}).manual_confirmed"),false);
assert.equal(run("formObj({id:'checkout-form',fields:{device:'QA-01',borrower:'U-01'},elements:{manual_confirmed:{checked:true}}}).manual_confirmed"),true);
run("tokenDialog('QA-01','temporary-device-token')");assert.match(get('#dialog-content').innerHTML,/https:\/\/test.invalid/);
run('snap.devices=[]');assert.match(run('readiness()'),/Сначала зарегистрируйте/);
console.log('PASS: UI checkout/return suggestions, manual confirmation, power+loan badges, device instructions, empty readiness');

// Reproduce a device creation click and Enter without native form navigation.
(async()=>{
 const requests=[];
 ctx.fetch=async(path,opts)=>{
  requests.push({path,method:opts.method,body:opts.body&&JSON.parse(opts.body),auth:opts.headers.Authorization});
  if(path==='/api/devices')return {ok:true,status:200,json:async()=>({id:'QA-03',token:'fake-device-token'})};
  if(path==='/api/state')return {ok:true,status:200,json:async()=>run('snap')};
  throw Error('Unexpected request');
 };
 run("hideDialog();token='staff-key';page='devices';refreshed=true");
 assert.match(run('devices()'),/type="button" data-action="submit-form" class="primary">Создать токен/);
 assert.equal(run("lastPointer=0;document.activeElement={closest:()=>true};canRefreshView()"),false);
 assert.equal(run("document.activeElement=null;lastPointer=Date.now();canRefreshView()"),false);
 assert.equal(run("lastPointer=0;canRefreshView()"),true);
 const form={id:'register-form',fields:{id:'qa-03',label:'Test',room:'QA'},reportValidity:()=>true};
 const button={dataset:{action:'submit-form'},closest:()=>form};
 let prevented=false;
 const click={target:{closest:()=>button},preventDefault:()=>{prevented=true}};
 const handleClick=listeners.get('click')[0].fn;
 const first=handleClick(click), duplicate=handleClick(click);
 await Promise.all([first,duplicate]);
 assert.equal(prevented,true);
 assert.deepEqual(requests[0],{path:'/api/devices',method:'POST',body:{id:'QA-03',label:'Test',room:'QA'},auth:'Bearer staff-key'});
 assert.equal(requests.filter(x=>x.path==='/api/devices').length,1);
 assert.equal(run('token'),'staff-key');
 assert.equal(get('#dialog').open,true);
 assert.match(get('#dialog-content').innerHTML,/fake-device-token/);
 run('hideDialog()');
 prevented=false;
 await listeners.get('submit').find(l=>l.capture===true).fn({target:form,preventDefault:()=>{prevented=true}});
 assert.equal(prevented,true);
 assert.equal(requests.filter(x=>x.path==='/api/devices').length,2);
 run('hideDialog()');
 const enter={key:'Enter',target:{matches:()=>true,closest:()=>form},preventDefault:()=>{prevented=true}};
 prevented=false;
 await listeners.get('keydown').find(l=>l.capture===true).fn(enter);
 assert.equal(prevented,true);
 assert.equal(requests.filter(x=>x.path==='/api/devices').length,3);
 run('hideDialog()');
 form.reportValidity=()=>false;
 await handleClick(click);
 assert.equal(requests.filter(x=>x.path==='/api/devices').length,3);
 ctx.fetch=async()=>({status:401,ok:false});
 form.reportValidity=()=>true;
 await handleClick(click);
 assert.equal(run('token'),'');
 assert.match(get('#login-error').textContent,/Войдите с действующим ключом/);
 console.log('PASS: device form click / Enter / captured submit, duplicate protection, staff session, token dialog, refresh guard, invalid form and 401');
})().catch(err=>{console.error(err);process.exitCode=1});
