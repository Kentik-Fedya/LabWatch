'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');
const {origin,admin,device,code}=JSON.parse(fs.readFileSync(0,'utf8'));
assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
const request=async(path,key,body)=>{
 const response=await fetch(origin+path,{headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});
 assert.equal(response.status,200,path);
 return response.json();
};
const load=async(key)=>{
 const nodes=new Map(),events={};
 const el=sel=>{
  if(!nodes.has(sel))nodes.set(sel,{classList:{add(){},remove(){},toggle(){}},append(){},setAttribute(name,value){this[name]=value},replaceChildren(){},dataset:{},style:{},value:'',open:false,innerHTML:'',textContent:'',focus(){},closest(){return null},showModal(){this.open=true},close(){this.open=false},addEventListener(){}});
  return nodes.get(sel)
 };
 const ctx=vm.createContext({window:{scrollTo(){},addEventListener(){}},navigator:{},AbortController,URL,location:{origin},
  document:{createElement:el,querySelector:el,querySelectorAll:()=>[],addEventListener(k,f){(events[k]??=[]).push(f)}},
  setInterval(){},setTimeout,clearTimeout,sessionStorage:{removeItem(){}},confirm:()=>true,
  fetch:(p,opts)=>{assert.match(p,/^\/api\//);return fetch(origin+p,opts)},testKey:key});
 const run=s=>vm.runInContext(s,ctx);
 const html=await (await fetch(origin)).text();
 for(const [,src] of html.matchAll(/<script defer src="([^"]+)"/g)){
  assert.match(src,/^\/static\//);
  const r=await fetch(origin+src);assert.ok(r.ok);
  vm.runInContext(await r.text(),ctx,{filename:src});
 }
 await run("token=testKey;refresh(true)");
 const idle=async()=>{for(let n=0;n<200&&run('busy');n++)await new Promise(r=>setTimeout(r,10));assert.ok(!run('busy'))};
 return {run,el,events,idle,html:()=>el('#view').innerHTML};
};
(async()=>{
 const {key}=await request('/api/accounts',admin,{role:'student',username:'S08'});
 const sample=cache_ok=>request('/api/agent/QA-08/telemetry',device,{sample_id:randomUUID().replaceAll('-',''),measured_at:Date.now()/1000,cpu:10,ram:30,disk:25,battery:92,cache_ok,agent_version:'0.8.5',remediation_enabled:true});
 await sample(true);
 const c=await load(admin),s=await load(key);
 assert.equal(c.run("nav.filter(x=>x[0]!=='sim').length"),9);
 for(const name of [...c.run("nav.map(x=>x[0]).filter(x=>x!=='sim')"),"profile"]){
  c.run("page='"+name+"';render()");assert.ok(c.html().length>40,name);
  if(name==='assistant')assert.doesNotMatch(c.html(),/reasoning-mode|data-action="ai-settings"/);
  if(name==='profile'){
   assert.match(c.html(),/profile-form/);assert.doesNotMatch(c.html(),/member-form|ai-settings/);
  }
  if(name==='settings')assert.doesNotMatch(c.html(),/profile-form/);
  if(name==='settings')assert.match(c.html(),/data-action="ai-settings"/);
 }
 assert.doesNotMatch(c.el('#nav').innerHTML,/data-page="(checkout|profile)"/);
 assert.doesNotMatch(s.el('#nav').innerHTML,/agents|software|devices"/);
 await s.run("readSticker(location.origin+'/#take="+code+"')");
 assert.match(s.html(),/QA-08/);
 s.run("lendingAction('take',scanned.code)");await s.idle();
 assert.match(s.html(),/Сдать/);
 await c.run("page='overview';refresh(true)");assert.match(c.html(),/S08/);
 const id=s.run('snap.loans[0].id');
 const f={id:'problem-form',dataset:{id},querySelector:()=>({value:'Экран <b>погас</b>'}),getAttribute:()=> 'problem-form'};
 for(const handler of s.events.submit) handler({target:f,preventDefault(){}});
 await s.idle();
 s.run("lendingAction('give-back',"+id+")");await s.idle();
 assert.match(s.html(),/Взять ноутбук/);
 await c.run("refresh(true)");assert.match(c.html(),/Экран &lt;b&gt;/);
 c.run("lendingAction('resolved',snap.reports[0].id)");await c.idle();
 assert.equal(c.run('snap.reports.length'),0);
 assert.ok(c.run('snap.loans[0].returned'));
 await c.run("page='assistant';newChat('QA-08');sendChat('Проверь QA-08')");
 const check=await request('/api/agent/QA-08/control',device,{});
 assert.ok(check.diagnostic_id);
 await request('/api/agent/QA-08/telemetry',device,{sample_id:randomUUID().replaceAll('-',''),measured_at:Date.now()/1000,cpu:10,ram:30,disk:25,battery:9,cache_ok:true,agent_version:'0.8.5',diagnostic_id:check.diagnostic_id,system_events:{crashes:null,restarts:0,disk:0},remediation_enabled:true});
 await c.run("refresh(false)");
 assert.match(c.run('diagnosisCards(desk.history[0])'),/Подключите зарядку/);
 assert.doesNotMatch(c.run('diagnosisCards(desk.history[0])'),/data-action="approve"/);
 await sample(false);
 await c.run("page='assistant';newChat('QA-08');refresh(true)");
 await c.run("sendChat('Исправь ошибки на QA-08')");
 assert.match(c.html(),/Согласовать восстановление/);
 assert.equal(c.run('snap.incidents.some(i=>i.job!=null)'),false);
 const incident=c.run('snap.incidents.find(i=>i.can_approve).id');
 await request('/api/incidents/'+incident+'/approve',admin,{});
 await c.run("refresh(false)");
 assert.match(c.run('diagnosisCards(desk.history[0])'),/согласовано/);
 assert.doesNotMatch(c.run('diagnosisCards(desk.history[0])'),/data-action="approve"/);
 console.log('PASS HTTP server + JS, 10 curator views, separate learner, QR, loan, report, return, repair proposal');
})().catch(err=>{console.error(err.message.slice(0,200),err.stack.split('\n').filter(x=>x.startsWith('    at')).join('\n'));process.exitCode=1});
