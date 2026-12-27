'use strict';
const themes={light:'Светлая',dark:'Тёмная',sakura:'Сакура',mint:'Мята'};
function applyTheme(v){
 const name=Object.hasOwn(themes,v)?v:'light';
 const root=document.documentElement;
 if(!root)return;
 root.dataset.theme=name;
 const source=raySource(name);
 document.querySelectorAll('.ray-art').forEach(img=>{
  if(img.getAttribute('src')!==source)img.src=source
 });
 const quick=$('#quick-theme');
 quick.hidden=!Object.hasOwn(raySources,name);
 if(!quick.hidden&&!quick.childElementCount){
  quick.innerHTML=Object.keys(raySources).map(key=>'<button type="button" data-action="theme" class="tone tone-'+key+'" data-id="'+key+'" aria-label="'+themes[key]+'" title="'+themes[key]+'"></button>').join('')+'<span></span>'
 }
 if(!quick.hidden)quick.querySelector('span').textContent=themes[name];
 document.querySelectorAll('[data-action=theme]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.id===name)));
 const meta=$('meta[name="theme-color"]');
 if(meta)meta.content=getComputedStyle(root).getPropertyValue('--paper').trim()
}
function modelName(id){
 return ({'deepseek-v4-flash':'DeepSeek V4 Flash','deepseek-v4-pro':'DeepSeek V4 Pro','deepseek-v3.2':'DeepSeek V3.2'})[String(id).split('/').pop()]||id||'Сводка LabWatch'
}
function aiSettings(){
 return actionWork(async()=>{
  const {providers}=await json('/api/ai/providers');
  const current=snap.ai_provider||'SandBase';
  const options=providers.map(p=>'<option value="'+e(p.name)+'" data-model="'+e(p.suggested)+'" '+(p.name===current?'selected':'')+'>'+e(p.name)+'</option>').join('');
  const main=snap.ai_model||providers.find(x=>x.name===current)?.suggested||'';
  showDialog(dlgTop('Подключение ИИ')+'<form id="model-form" class="stack" autocomplete="off">'+
   '<label>Провайдер<select name="provider" id="provider">'+options+'</select></label>'+
   '<label>Основная модель<input name="model" required maxlength="200" value="'+e(main)+'" placeholder="ID из каталога"></label>'+
   '<label>Ключ API<input type="password" name="api_secret" autocomplete="new-password" minlength="8" maxlength="2048" placeholder="'+(snap.ai_model?'Оставить текущий ключ':'Вставьте новый ключ')+'" '+(snap.ai_model?'':'required')+'></label>'+
   '<p class="small muted">Проверка без данных ПК. Ключ сохранится после ответа модели.</p>'+
   '<button class="primary">Проверить и сохранить</button></form>'+
   (snap.ai_model?'<div class="actions">'+btn('ai-check','Проверить подключение')+btn('ai-off','Отключить ИИ','','danger')+'</div>':'')+modalMsg);
  $('#provider').onchange=ev=>{
   const f=ev.target.form;const name=ev.target.value;const same=name===snap.ai_provider;
   f.elements.model.value=same?snap.ai_model:ev.target.selectedOptions[0].dataset.model;
   f.elements.api_secret.required=!same;f.elements.api_secret.value='';
   f.elements.api_secret.placeholder=same?'Оставить текущий ключ':'Ключ выбранного провайдера'
  }
 })
}
async function loadPane(section){
 if(!isAdmin()||page!==section)return;
 const current=desk,seq=++current.seq;
 try{
  const result=await json('/api/accounts');
  if(current!==desk||page!==section||seq!==desk.seq)return;
  desk.members=result.members;
  if($('#members'))$('#members').innerHTML=accountRows()
 }catch(err){if(current===desk&&page===section)notify(err.message,true)}
}
const roleLabel={student:'Ученик',curator:'Куратор'};
const ownerId=id=>id==='railway-admin'||id==='bootstrap';
function displayName(m){
 const name=m.display?.trim();
 return name&&!ownerId(name)?name:ownerId(m.id)?'Куратор':m.id
}
function actorLabel(actor){
 const id=String(actor||'').replace(/^(curator|staff|admin):/,'');
 if(id==='server-admin')return 'Система';
 if(ownerId(id))return id===snap.staff.id?displayName(snap.staff):'Куратор';
 return actor
}
function accountInfo(m){
 const role=roleLabel[m.role];
 const labels=[];
 if(m.display&&!ownerId(m.id)&&m.id!==m.display&&m.id!==snap.staff.id)labels.push(m.id);
 if(displayName(m)!==role)labels.push(role);
 if(!m.active)labels.push('Доступ отозван');
 return labels.join(' ')
}
function accountRows(){
 if(!desk.members)return '<p class="muted">Получаю список…</p>';
 return desk.members.map(m=>{
  const root=ownerId(m.id);
  const own=m.id===snap.staff.id;
  const info='<div><strong>'+e(displayName(m))+'</strong><p class="muted small">'+e(accountInfo(m))+'</p></div>';
  if(own||root)return '<div class="account-row account-static">'+info+'</div>';
  const actions=
   '<div>'+(m.active?btn('edit-role','Роль',m.id,'flat btn-sm'):'')+btn('rotate-account','Сменить доступ',m.id,'flat btn-sm')+(m.active?btn('revoke-account','Отозвать',m.id,'link-button btn-sm'):'')+'</div>';
  return '<div class="account-row">'+info+actions+'</div>'
 }).join('')
}
function showKey(r){
 showDialog(dlgTop('Личный ключ '+r.id)+'<p>'+(r.role==='student'?'Ученику будут видны только его выдачи.':'Куратор может управлять техникой и аккаунтами.')+' Скопируйте ключ сейчас и передайте лично. Повторно он не отображается.</p><pre class="secret" id="staff-key">'+e(r.key)+'</pre>'+btn('copy','Скопировать','staff-key','primary')+modalMsg)
}
function profile(){
 const colors=Object.entries(themes).map(([v,title])=>'<button class="swatch swatch-'+v+'" type="button" data-action="theme" data-id="'+v+'" aria-pressed="'+(v===snap.theme)+'"><span></span>'+title+'<img alt="" class="theme-preview" src="'+raySource(v)+'"></button>').join('');
 const style=panel('Оформление','<div class="panel-body"><p class="muted">Тема вашего кабинета</p><div class="swatches">'+colors+'</div></div>');
 if(!isAdmin())return style;
 const profile=panel('Мой профиль','<div class="panel-body"><form id="profile-form" class="stack"><label>Имя<input name="display" maxlength="60" required value="'+e(displayName(snap.staff))+'"></label><button class="secondary">Сохранить</button></form></div>');
 return '<div class="preferences personal">'+profile+style+'</div>'
}
function modelStatus(){
 if(snap.ai_origin==='locked')return 'Ключ недоступен. Добавьте его заново.';
 if(!snap.ai_model)return 'Внешняя модель отключена';
 if(snap.ai_failed_at)return 'Модель не ответила '+dt(snap.ai_failed_at)+' МСК';
 if(snap.ai_checked_at)return 'Последний ответ '+dt(snap.ai_checked_at)+' МСК';
 return ''
}
function modelSummary(){
 const status=modelStatus();
 return '<div class="model-name"><strong>'+e(modelName(snap.ai_model))+'</strong>'+
  (snap.ai_provider?'<span class="small muted">'+e(snap.ai_provider)+'</span>':'')+'</div>'+
  (status?'<p class="small muted">'+e(status)+'</p>':'')
}
function settings(){
 if(!isAdmin())return profile();
 const ai=panel('Помощник','<div class="panel-body"><div id="model-summary">'+modelSummary()+'</div>'+
  (snap.ai_editable?'<div class="actions">'+btn('ai-settings','Настроить подключение')+'</div>':'')+'</div>');
 const people=panel('Аккаунты','<div class="panel-body"><form id="member-form" class="stack"><div class="form-row"><label>Права доступа<select name="role"><option value="student">Ученик</option><option value="curator">Куратор</option></select></label><label>Имя<input name="display" maxlength="60" required autocomplete="off"></label></div>'+
 '<div class="form-row"><label>Логин<input name="username" maxlength="32" required pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]*" placeholder="ivan08" autocomplete="off"></label><label>Пароль<input name="password" type="password" required minlength="10" maxlength="128" placeholder="От 10 символов" autocomplete="new-password"></label></div><button class="primary">Создать аккаунт</button></form><div id="members">'+accountRows()+'</div></div>');
 return '<div class="preferences management">'+people+ai+'</div>'
}
async function planDetails(id){
 const current=desk;
 const {jobs}=await json('/api/software/'+id+'/progress');
 if(current!==desk)return;
 const status={installed:'Установлено',network:'Ошибка загрузки',integrity:'Архив не прошёл проверку',storage:'Проверьте диск',waiting:'В очереди',manual:'Вручную',running:'Установка',finished:'WinGet завершён',verified:'Проверено',cancelled:'Отменено',expired:'Срок истёк',unconfirmed:'Нет отчёта',declined:'Отклонено',failed:'Ошибка установки'};
 const row=desk.history.find(m=>m.plan?.id===id);
 const items=jobs.map(j=>'<div class="account-row"><strong>'+e(j.device)+'</strong><span class="job-state">'+e(status[j.state]||j.state)+'</span>'+
  (['waiting','manual'].includes(j.state)?btn('cancel-app','Отменить',j.id,'link-button btn-sm'):'')+'</div>').join('');
 showDialog(dlgTop(row?.plan.app||'Программа')+'<div id="plan-results" data-id="'+e(id)+'">'+(items||'Результатов нет')+'</div>'+
  (jobs.some(j=>j.state==='installed')&&row?.plan.location?'<p class="note">'+e(row.plan.location)+'</p>':'')+modalMsg)
}
function newChat(device=''){
 desk.turn++;desk.chatError='';desk.thread=null;desk.history=[];desk.device=device;desk.question='';desk.pending='';desk.aiWait=false;
 if(!['local','main'].includes(desk.mode))desk.mode='main'
}
function privacyText(){return 'Не вводите персональные данные.'}
function assistant(){
 const selected=desk.device;
 const targets='<option value="">Все ПК</option>'+snap.devices.map(d=>'<option value="'+e(d.id)+'" '+(selected===d.id?'selected':'')+'>'+e(d.id)+' '+e(d.room)+'</option>').join('');
 desk.mode=snap.ai_model?'main':'local';
 const empty=!desk.history.length&&!desk.aiWait;
 const examples=selected?['Проверь '+selected,'Покажи ошибки '+selected]:snap.devices.length?['Какие ноутбуки готовы к выдаче?','Проверь все ПК']:['Как подключить ноутбук?','Как выдать ноутбук ученику?'];
 const intro='<div class="chat-welcome"><span class="ray">'+rayFace()+'</span><h2>'+(selected?'Что узнать о '+e(selected)+'?':'Чем помочь?')+'</h2></div>';
 const prompts='<div class="prompts">'+examples.map(q=>btn('suggest',e(q),q,'suggestion')).join('')+'</div>';
 const context=snap.devices.length||selected?'<header class="context-bar"><div class="pc-choice">'+ico('devices')+'<select id="assistant-device" aria-label="Выбрать ноутбук" '+(desk.aiWait?'disabled':'')+'>'+targets+'</select></div>'+
 (selected?btn('device','Карточка ПК',selected,'link-button btn-sm'):'')+'</header>':'';
 const thread=desk.history.map(turnHtml).join('');
 return '<section class="conversation '+(empty?'is-empty':'')+'">'+context+
 '<div id="answers" role="log" aria-live="polite"><div class="chat-column">'+(empty?intro:thread)+
 (desk.aiWait?'<div class="user-said">'+e(desk.pending)+'</div><div class="waiting">'+rayFace()+typingDots()+' Готовлю ответ</div>':'')+'</div></div>'+
 '<div class="composer-area"><form id="assistant-form" class="composer">'+attachLesson()+'<textarea aria-label="Сообщение" id="ask-text" name="question" maxlength="3500" rows="1" placeholder="Напишите Лучу…" required>'+e(desk.question)+'</textarea>'+
 '<button type="submit" class="primary send" aria-label="Отправить" '+(desk.aiWait?'disabled':'')+'>'+ico('send')+'</button></form>'+
 (empty?prompts:'')+'<p class="small muted" id="privacy-tip">'+e(privacyText())+'</p></div></section>'
}
function typingDots(){return '<span class="typing" aria-hidden="true"><i></i><i></i><i></i></span>'}
function inlineMd(s){
 return e(s).replace(/\*\*([^*\n]{1,250})\*\*/g,'<strong>$1</strong>').replace(/\x60([^\x60\n]{1,300})\x60/g,'<code>$1</code>')
}
function answerText(t){
 // Escape every chunk before any markup is inserted; fenced blocks become <pre>.
 const chunks=String(t??'').split('\x60\x60\x60');
 return chunks.map((c,i)=>{
  if(i%2===0)return inlineMd(c);
  const nl=c.indexOf('\n'),lang=nl>0?c.slice(0,nl).trim():'',code=nl>0?c.slice(nl+1):c;
  return '<pre class="code-block"'+(lang?' data-lang="'+e(lang)+'"':'')+'><code>'+e(code)+'</code></pre>'
 }).join('')
}
function checkStatus(id){
 const d=snap.devices.find(v=>v.id===id);
 if(!d)return '';
 if(d.checking)return 'Жду ответ от '+id+'…';
 if(d.check_timeout)return 'Нет ответа за минуту. Проверьте питание и сеть.';
 if(!d.fresh||!d.checked_at)return 'Свежие показатели пока недоступны.';
 const logs=d.system_events||{};
 return 'Замер '+dt(d.checked_at)+' CPU '+Math.round(d.cpu)+'% RAM '+Math.round(d.ram)+'% Диск '+Math.round(d.disk)+'%\nЗа 24 часа сбои питания '+(logs.restarts??'—')+', диска '+(logs.disk??'—')+', приложений '+(logs.crashes??'—')
}
function batchStatus(batch){
 const map=new Map(snap.devices.map(d=>[d.id,d]));
 if(snap.now>batch.expires+60)return 'Проверка завершена. Ответы агентов за '+dt(batch.requested)+' и следующую минуту можно сверить в журнале.';
 const replies=[],awaited=[],attention=[],unavailable=[],newer=[];
 for(const id of batch.targets){
  const d=map.get(id);
  if(d?.checked_at>batch.expires){newer.push(id);continue}
  if(d?.checked_at>=batch.requested){
   replies.push(id);
   const logs=Object.values(d.system_events||{});
   if(logs.some(v=>v>0))attention.push(id);
   if(!logs.length||logs.some(v=>v===null))unavailable.push(id)
  }else awaited.push(id)
 }
 const parts=['Получено ответов '+replies.length+' из '+batch.targets.length];
 if(newer.length)parts.push('Уже есть новая проверка '+newer.join(', '));
 if(attention.length)parts.push('Есть события Windows '+attention.join(', '));
 if(unavailable.length)parts.push('Не все журналы доступны '+unavailable.join(', '));
 if(awaited.length)parts.push((snap.now>=batch.expires?'Нет подтверждения ':'Ожидаем ')+awaited.join(', '));
 return parts.join('\n')
}
function diagnosisCards(m){
 if(!m)return '';
 let list=(m.incidents||[]).map(id=>snap.incidents.find(i=>i.id===id&&i.resolved==null)).filter(Boolean);
 if(m.check){
  const device=snap.devices.find(d=>d.id===m.check);
  if(!device?.fresh||!device.checked_at||device.checking||device.check_timeout)return '';
  list=snap.incidents.filter(i=>i.device_id===m.check&&i.resolved==null)
 }
 return list.map(i=>{
  const pending={queued:'Восстановление согласовано. Ждём агента.',running:'Агент восстанавливает кеш.',verify:'Ждём контрольный замер.'}[i.job?.status];
  const steps={battery:'Подключите зарядку и проверьте следующий замер.',disk:'Проверьте свободное место в параметрах хранилища Windows. Согласуйте очистку с владельцем файлов.',offline:'Проверьте питание, Wi-Fi и состояние службы LabWatch на ноутбуке.',cpu:'В диспетчере задач отсортируйте процессы по ЦП. Сохраните работу перед закрытием программы.',ram:'Сохраните работу и закройте ненужные вкладки. Проверьте новый замер.',windows:'Откройте журнал событий Windows и уточните источник и время сбоя.',cache:'Проверьте связь, разрешение на восстановление и статус выдачи.'};
  return '<div class="work-plan"><strong>'+e(i.device_id)+' '+e(i.title)+'</strong><p>'+e(pending||(i.can_approve?'Агент может пересоздать служебный кеш LabWatch. Личные файлы не затрагиваются.':steps[i.kind]||i.diagnosis))+'</p>'+(i.can_approve?btn('approve','Согласовать восстановление',i.id,'primary btn-sm'):'')+'</div>'
 }).join('');
}
function refreshChecks(){
 for(const el of document.querySelectorAll('[data-diagnosis]')){
  const html=diagnosisCards(desk.history[Number(el.dataset.diagnosis)]);
  if(el.innerHTML!==html)el.innerHTML=html
 }

 for(const el of document.querySelectorAll('[data-batch]')){
  const batch=desk.history[Number(el.dataset.batch)]?.batch;
  if(batch){const txt=batchStatus(batch);if(txt!==el.textContent)el.textContent=txt}
 }
 for(const el of document.querySelectorAll('[data-check]')){
  const txt=checkStatus(el.dataset.check);if(txt!==el.textContent)el.textContent=txt
 }
}
async function editionProgress(){
 if(!isAdmin()||desk.editionBusy||!desk.history?.length||document.hidden)return;
 const current=desk;
 const rows=current.history.filter(m=>m.confirmed&&m.plan&&!m.editionDone&&document.querySelector('[data-edition="'+m.plan.id+'"]'));
 if(!rows.length)return;
 current.editionBusy=true;
 try{
  for(const m of rows.slice(-4)){
   if(desk!==current)return;
   const {counts:c}=await json('/api/software/'+m.plan.id+'/progress');
   if(desk!==current)return;
   const total=Object.values(c).reduce((n,x)=>n+x,0);
   if(!total){m.editionDone=true;continue}
   const done=c.installed||0,active=(c.waiting||0)+(c.running||0);
   const labels={manual:'Вручную',finished:'WinGet завершён',declined:'Отклонено',verified:'Проверено',running:'Идёт установка',waiting:'В очереди',network:'Ошибка загрузки',integrity:'Ошибка проверки архива',storage:'Проверьте диск',failed:'Ошибка установки',unconfirmed:'Нет отчёта',cancelled:'Отменено',expired:'Срок истёк'};
   const info=Object.entries(labels).filter(([k])=>c[k]).map(([k,name])=>name+' '+c[k]);
   m.editionDone=!active;
   m.progress=[...(m.plan.automatic?['Установлено '+done+' из '+total]:[]),...info].join(', ');
   for(const el of document.querySelectorAll('[data-edition="'+m.plan.id+'"]'))el.textContent=m.progress
  }
 }catch{/* The next state refresh retries after a connection interruption. */}
 finally{current.editionBusy=false}
}
function planCard(m){
 const p=m.plan;if(!p)return '';
 const active=!m.closed&&!m.confirmed&&p.expires>snap.now;
 const status=m.confirmed?'Одобрено':m.closed?'План закрыт':'Время подтверждения истекло';
 return '<div class="work-plan"><strong>'+e(p.app)+'</strong><p>'+e(p.targets.join(', '))+'</p>'+
  (p.automatic?'<p class="small muted">'+e(p.publisher_host)+' ZIP Windows x64</p>':p.package?'<p class="small muted">WinGet / '+e(p.package)+'</p>':'')+
  (p.excluded.length?'<p class="muted small">Исключены '+e(p.excluded.join(', '))+'</p>':'')+
  '<div class="actions">'+(active?btn('approve-app',p.automatic?'Установить на '+p.targets.length+' ПК':p.manual?'Записать вручную':'Разрешить',p.id,'primary btn-sm')+btn('dismiss-app','Отмена',p.id,'flat btn-sm'):
  '<span class="muted small"'+(m.confirmed?' data-edition="'+e(p.id)+'"':'')+'>'+e(m.progress||status)+'</span>'+(m.confirmed?btn('plan-details','Подробнее',p.id,'link-button btn-sm'):''))+'</div></div>'
}
function turnHtml(m,i){
 const opinions=(m.opinions||[]).map(o=>'<details class="opinion"><summary>'+e(modelName(o.model))+(o.ok?'':' нет ответа')+'</summary><div>'+answerText(o.text)+'</div></details>').join('');
 const plan=planCard(m);
 const d=m.device||m.check;
 const help=m.check||m.incidents?.length?'<div data-diagnosis="'+i+'">'+diagnosisCards(m)+'</div>':'';
 return '<article class="turn"><div class="user-said">'+e(m.q)+'</div><div class="bot-title">'+rayFace()+'<strong>'+e(m.ai?modelName(m.source.split(' / ').pop()):m.source)+'</strong></div>'+
 '<div class="bot-text" id="answer-'+i+'">'+answerText(m.text)+'</div>'+opinions+plan+help+
 (m.batch?.targets?.length?'<p class="check-status" data-batch="'+i+'">'+e(batchStatus(m.batch))+'</p>':'')+
 (m.check?'<p class="check-status" data-check="'+e(m.check)+'">'+e(checkStatus(m.check))+'</p>':'')+
 (m.reason?'<p class="note">'+e(m.reason)+'</p>':'')+
 '<div class="answer-tools">'+btn('copy',ico('copy')+' Копировать','answer-'+i,'link-button btn-sm')+
 (d?btn('device','Открыть '+e(d),d,'link-button btn-sm'):'')+
 (m.incidents||[]).map(id=>btn('incident','Инцидент №'+id,id,'flat btn-sm')).join('')+'</div></article>'
}
function positionChat(){
 const log=$('#answers');if(!log)return;
 log.scrollTop=log.scrollHeight;
 growText($('#ask-text'))
}
function growText(el){
 if(!el)return;
 el.style.height='auto';el.style.height=Math.min(150,Math.max(40,el.scrollHeight))+'px'
}
async function sendChat(q,checkedAt=null){
 if(!q||desk.aiWait)return;
 const lesson=lessonCommand(q);
 if(lesson){desk.question='';if($('#ask-text'))$('#ask-text').value='';lessonForm(lesson);return}
 const current=desk,seq=++current.turn;
 const req={device_id:desk.device||null,text:q,external:!!snap.ai_model&&desk.mode!=='local',
  advisers:desk.mode==='local'?'main':desk.mode,thread_id:desk.thread,remember:!!snap.ai_editable};
 if(checkedAt!==null)req.checked_at=checkedAt;
 if(req.external&&snap.operators?.length&&/^(?:второе мнение|посоветуйся с агентами|спроси агентов)\s*[:.,]?\s+/iu.test(q))req.advisers='all';
 if(!req.remember)req.history=desk.history.slice(-4).filter(m=>m.ai).map(m=>m.q);
 desk.question='';desk.pending=q;desk.aiWait=true;desk.chatError='';clearError();if(page==='assistant')render();else window.syncMini?.();
 try{
  const result=await json('/api/assistant',req);
  if(current!==desk||seq!==desk.turn)return;
  desk.thread=result.thread_id||null;desk.history.push({...result,q});desk.history=desk.history.slice(-30);
  if(result.check||result.batch||result.incidents?.length||req.external)await refresh(false)
 }catch(err){
  if(current===desk&&seq===desk.turn){desk.question=desk.question||q;desk.chatError=err.message;notify(err.message,true)}
 }finally{
  if(current===desk&&seq===desk.turn){
   desk.aiWait=false;desk.pending='';window.syncMini?.();
   if(page==='assistant'){render();if(window.innerWidth>800)$('#ask-text')?.focus()}
  }
 }
}
async function dialogList(){
 const ctx=desk;
 const {dialogs}=await json('/api/dialogs');
 if(ctx!==desk||page!=='assistant')return;
 showDialog(dlgTop('История диалогов')+'<p class="muted small">Только для вашего аккаунта. До 20 диалогов за 7 дней, по 30 вопросов в каждом.</p>'+
 (dialogs.map(t=>'<div class="account-row"><div>'+btn('open-chat',e(t.title),t.id,'link-button')+'<p class="muted small">'+dt(t.updated)+' '+e(t.device||'Все ПК')+'</p></div>'+btn('delete-chat',ico('trash')+' Удалить',t.id,'flat btn-sm')+'</div>').join('')||'<p class="empty">Сохранённых диалогов нет.</p>')+modalMsg)
}
function handlePortal(a,id,t){
 if(a==='lesson'){lessonForm();return true}
 if(a==='recent-lessons'){showDialog(dlgTop('Материалы за сутки')+'<div id="lesson-status" data-id="all">Загружаю…</div>');lessonProgress();return true}
 if(a==='send-lesson'||a==='cancel-lesson'){
  actionWork(async()=>{
   const send=a==='send-lesson';
   await json('/api/materials/'+id+(send?'/confirm':'/cancel'),{});
   if(!t.isConnected||!$('#dialog').open)return;
   if(!send){hideDialog();notify('Отправка отменена');return}
   showDialog(dlgTop('Доставка материалов')+'<div id="lesson-status" data-id="'+e(id)+'">Жду ответ…</div><p class="note">Папка на ПК %ProgramFiles%\\LabWatch Materials<br>Статус доступен в окне раздачи в течение суток.</p>');
   await lessonProgress()
  });return true
 }
 if(a==='edit-role'){
  const m=desk.members.find(x=>x.id===id);
  showDialog(dlgTop('Роль '+id)+'<form id="role-form" class="stack" data-id="'+e(id)+'"><label>Права доступа<select name="role">'+Object.entries(roleLabel).map(([v,label])=>'<option value="'+v+'" '+(m.role===v?'selected':'')+'>'+label+'</option>').join('')+'</select></label><p class="muted small" id="role-info"></p><button class="primary">Сохранить роль</button></form>'+modalMsg);
  const sel=$('#role-form select');
  sel.onchange=()=>{
   $('#role-info').textContent={curator:'Управление устройствами, аккаунтами и ИИ.',student:'Выдача и возврат своего ноутбука.'}[sel.value];
   $('#role-form button').disabled=sel.value===m.role
  };sel.onchange();return true
 }
 if(a==='new-chat'){newChat(desk.device);render();$('#ask-text').focus();return true}
 if(a==='suggest'){desk.question=$('#ask-text').value=id;growText($('#ask-text'));$('#ask-text').focus();return true}
 if(a==='plan-details'){actionWork(()=>planDetails(id));return true}
 if(!['dialogs','open-chat','delete-chat','theme','revoke-account','rotate-account','approve-app','dismiss-app','cancel-app'].includes(a))return false;
 actionWork(async()=>{
  if(a==='theme'){
   const r=await json('/api/preferences',{theme:id});
   snap.theme=r.theme;applyTheme(r.theme);notify('Тема сохранена');return
  }
  if(a==='dialogs'){await dialogList();return}
  if(a==='open-chat'){
   const thread=await json('/api/dialogs/'+id);
   hideDialog();newChat(thread.device||'');desk.thread=thread.id;desk.history=thread.turns;
   if(page==='assistant')render();return
  }
  if(a==='delete-chat'){
   if(!confirm('Удалить этот диалог из вашей истории?'))return;
   await json('/api/dialogs/'+id+'/delete',{});
   if(desk.thread===id)newChat();
   await dialogList();return
  }
  if(a==='revoke-account'||a==='rotate-account'){
   const rotate=a==='rotate-account';
   if(!confirm((rotate?'Выдать новый ключ для ':'Отозвать доступ для ')+id+'? Прежние пароль, ключ и сессии перестанут действовать.'))return;
   const r=await json('/api/accounts/'+encodeURIComponent(id)+'/'+(rotate?'rotate':'revoke'),{});
   if(rotate)showKey(r);else notify('Доступ отозван');
   await loadPane('settings');return
  }
  if(a==='approve-app'||a==='dismiss-app'){
   const row=desk.history.find(m=>m.plan?.id===id);
   if(!row||row.closed||row.confirmed)return;
   const ok=a==='approve-app';
   const result=await json('/api/software/'+id+(ok?'/confirm':'/dismiss'),{});
   row.confirmed=ok;row.closed=!ok;window.syncMini?.();
   notify(ok?'Одобрено '+result.count+' ПК':'Отменено');return
  }

  await json('/api/software/'+id+'/decision',{decision:'cancelled'});
  const pid=$('#plan-results')?.dataset.id;if(pid){await planDetails(pid);await editionProgress()}notify('Действие отменено')
 });
 return true
}

function attachLesson(){
 return '<button type="button" data-action="lesson" class="attach-lesson" aria-label="Раздать материалы" title="Раздать материалы">'+
 '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="m20 11-8.5 8.5a6 6 0 1 1-8.4-8.4l9-9a4 4 0 0 1 5.6 5.6l-9 9a2 2 0 0 1-2.8-2.8L14 6"/></svg></button>'
}
function lessonStatus(rows){
 const states={saved:'Сохранено',waiting:'Ожидают',failed:'Ошибка',conflict:'Файл уже существует',detached:'Отключены'};
 const groups=new Map();
 for(const r of rows){
  if(!groups.has(r.id))groups.set(r.id,{folder:r.folder,items:[]});
  groups.get(r.id).items.push(r)
 }
 return Array.from(groups.values(),({folder,items})=>'<div class="lesson-report"><strong>'+e(folder)+' '+items.filter(x=>x.state==='saved').length+' из '+items.length+' ПК</strong>'+
 Object.entries(states).map(([state,title])=>{
  const pcs=items.filter(x=>x.state===state).map(x=>x.device);
  return pcs.length?'<p class="muted small">'+title+' '+e(pcs.join(', '))+'</p>':''
 }).join('')+'</div>').join('')
}
async function lessonProgress(){
 const box=$('#lesson-status');if(!box?.dataset?.id||box.dataset.busy)return;
 box.dataset.busy='true';
 try{
  const {items}=await json('/api/materials');
  if(box.isConnected)box.innerHTML=lessonStatus(box.dataset.id==='all'?items:items.filter(r=>r.id===box.dataset.id))||(box.dataset.id==='all'?'За последние сутки раздач нет.':'Срок доставки истёк.')
 }catch(err){if(box.isConnected)box.textContent=err.message}
 finally{delete box.dataset.busy}
}
function lessonCommand(text){
 const m=text.trim().match(/^(?:создай папку|создать папку|раздай (?:файлы|материалы|документы)|отправь (?:файлы|материалы|документы)|загрузи (?:файлы|материалы|документы))(?:\s+(.+?))?[.!?]?$/iu);
 if(!m)return null;
 const rest=' '+(m[1]||'');
 const where=rest.match(/\s+(?:на|в)\s+(.+)$/iu);
 const folder=rest.slice(0,where?where.index:undefined).trim().replace(/^[«"]|[»"]$/gu,'');
 return {folder:folder||'Материалы',target:where?.[1]||desk.device||''}
}
function lessonForm({folder='Материалы',target=desk.device}={}){
 if(!isAdmin())return;
 const options=[['все ПК','Все ПК'],...rooms().map(r=>['кабинет '+r,r]),...snap.devices.filter(d=>d.kind==='real').map(d=>[d.id,d.id])];
 if(/^все(?:х|х ПК| ПК| ноутбуки|х ноутбуках)?$/iu.test(target))target='все ПК';
 const opts=options.map(([v,title])=>'<option value="'+e(v)+'" '+(v.toLowerCase()===target.toLowerCase()?'selected':'')+'>'+e(title)+'</option>');
 const n=rooms().length;
 showDialog(dlgTop('Раздать материалы')+'<form id="lesson-form">'+
 '<label>Получатели<select name="target" required><option value="">Выберите ПК или кабинет</option>'+opts[0]+
 (n?'<optgroup label="Кабинеты">'+opts.slice(1,1+n).join('')+'</optgroup>':'')+
 '<optgroup label="Устройства">'+opts.slice(1+n).join('')+'</optgroup></select></label>'+
 '<label>Название папки<input maxlength="60" name="folder" required value="'+e(folder)+'"></label>'+
 '<label class="drop-files">'+ico('download')+'<span>Добавить файлы</span><small>PDF, TXT, JPG, PNG. До 10 файлов и 5 МБ.</small>'+
 '<input aria-label="Добавить файлы" type="file" multiple name="materials" accept=".pdf,.txt,.jpg,.jpeg,.png"></label>'+
 '<div class="file-list" aria-live="polite"></div><small class="muted">Папку увидят все пользователи выбранных ПК.</small>'+
 '<button type="submit" class="primary">Проверить отправку</button></form><div class="recent-lessons">'+btn('recent-lessons','Материалы за сутки','','link-button btn-sm')+'</div>'+modalMsg);
 const form=$('#lesson-form'),field=form.elements.materials,drop=form.querySelector('.drop-files'),list=form.querySelector('.file-list');
 const button=form.querySelector('[type=submit]');
 let files=[];
 function drawFiles(){
  list.innerHTML=files.map((f,i)=>'<div><span>'+e(f.name)+'</span><small>'+Math.ceil(f.size/1024)+' КБ</small><button type="button" data-index="'+i+'" aria-label="Убрать '+e(f.name)+'">'+ico('close')+'</button></div>').join('');
  button.textContent=files.length?'Проверить отправку':'Создать пустую папку'
 }
 function addFiles(incoming){
  if(button.disabled)return;
  const next=[...files,...incoming];
  const problem=next.length>10||next.reduce((s,x)=>s+x.size,0)>5242880?'До 10 файлов общим размером до 5 МБ.':
   next.some(x=>!x.size||!/[.](pdf|txt|png|jpe?g)$/i.test(x.name))?'Выберите непустые PDF, TXT, PNG или JPG.':
   new Set(next.map(x=>x.name.toLowerCase())).size!==next.length?'Файл с таким именем уже добавлен.':'';
  modalInfo(problem,!!problem);if(problem)return;
  files=next;drawFiles()
 }
 field.onchange=()=>{addFiles(Array.from(field.files));field.value=''};
 drop.ondragover=ev=>{ev.preventDefault();drop.classList.add('over')};
 drop.ondragleave=()=>drop.classList.remove('over');
 drop.ondrop=ev=>{ev.preventDefault();drop.classList.remove('over');addFiles(Array.from(ev.dataTransfer.files))};
 list.onclick=ev=>{const el=ev.target.closest('button');if(el&&!button.disabled){files.splice(Number(el.dataset.index),1);modalInfo('');drawFiles()}};
 drawFiles();
 form.onsubmit=async ev=>{
  ev.preventDefault();
  if(button.disabled)return;
  if(files.length>10||files.reduce((sum,x)=>sum+x.size,0)>5242880){modalInfo('До 10 файлов общим размером до 5 МБ.',true);return}
  button.disabled=true;modalInfo('Проверяю материалы и список ПК…');
  try{
   const encoded=await Promise.all(files.map(file=>new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name:file.name,data:String(reader.result).split(',')[1]});
    reader.onerror=()=>reject(Error('Не удалось прочитать файл.'));
    reader.readAsDataURL(file)
   })));
   if(!form.isConnected||!$('#dialog').open)return;
   const data=await json('/api/materials',{target:form.elements.target.value,folder:form.elements.folder.value.trim(),files:encoded});
   if(!form.isConnected||!$('#dialog').open)return;
   showDialog(dlgTop('Подтвердите отправку')+'<div class="stack lesson-report"><strong>'+e(data.folder)+'</strong><p>'+
    (data.files.length?data.files.map(x=>e(x.name)+' '+Math.ceil(x.size/1024)+' КБ').join('<br>'):'Пустая папка')+'</p>'+
    '<p>Получатели '+e(data.targets.join(', '))+'</p>'+
    (data.excluded.length?'<p class="muted">Пропущены '+e(data.excluded.join(', '))+' (версия агента, пауза или нет привязки)</p>':'')+
    '<p class="muted small">Срок доставки — 24 часа. Существующие файлы останутся на месте.</p><div class="actions">'+
    btn('send-lesson','Отправить на '+data.targets.length+' ПК',data.id,'primary')+btn('cancel-lesson','Отмена',data.id,'flat')+'</div></div>'+modalMsg)
  }catch(err){if(form.isConnected){modalInfo(err.message,true);button.disabled=false}}
 }
}
