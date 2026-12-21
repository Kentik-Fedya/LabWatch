// Lightweight UI regression without a browser download. Exercises actual JS with
// a minimal DOM stub (not a visual or accessibility browser test).
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();
const get=sel=>{if(!nodes.has(sel))nodes.set(sel,{innerHTML:'',textContent:'',value:'',open:false,classList:{add(){},remove(){}},addEventListener(){},showModal(){this.open=true},close(){this.open=false}});return nodes.get(sel)};
const ctx=vm.createContext({console,location:{origin:'https://test.invalid'},document:{querySelector:get,addEventListener(){},activeElement:null},sessionStorage:{removeItem(){}},setInterval(){},setTimeout(){},clearTimeout(){},URL,FormData:class{constructor(form){this.form=form}*[Symbol.iterator](){yield* Object.entries(this.form.fields)} }});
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
