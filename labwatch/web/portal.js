'use strict';
const themes={blue:'Синяя',pink:'Розовая',green:'Зелёная'};
function applyTheme(v){
 const name=Object.hasOwn(themes,v)?v:'blue';
 if(document.documentElement)document.documentElement.dataset.theme=name;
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
  const result=await json(section==='settings'?'/api/accounts':'/api/software');
  if(current!==desk||page!==section||seq!==desk.seq)return;
  if(section==='settings'){
   desk.members=result.members;
   if($('#members'))$('#members').innerHTML=accountRows()
  }else{
   if(JSON.stringify(desk.jobs)!==JSON.stringify(result.jobs)||!desk.catalog.length){
    desk.jobs=result.jobs;desk.catalog=result.catalog;
    $('#view').innerHTML=software()
   }
  }
 }catch(err){if(current===desk&&page===section)notify(err.message,true)}
}
const roleLabel={student:'Ученик',curator:'Куратор',director:'Наблюдатель'};
const ownerId=id=>id==='railway-admin'||id==='bootstrap';
const ownerAccount=()=>ownerId(snap.staff.id);
function displayName(m){
 const name=m.display?.trim();
 return name&&!ownerId(name)?name:ownerId(m.id)?'Владелец':m.id
}
function actorLabel(actor){
 const id=String(actor||'').replace(/^(curator|staff|admin):/,'');
 if(id==='server-admin')return 'Система';
 if(ownerId(id))return id===snap.staff.id?displayName(snap.staff):'Владелец';
 return actor
}
function accountInfo(m){
 const title=m.title?.trim(),role=roleLabel[m.role];
 const labels=[];
 if(m.display&&!ownerId(m.id)&&m.id!==m.display&&m.id!==snap.staff.id)labels.push(m.id);
 labels.push(title||role);
 if(!ownerId(m.id)&&m.id!==snap.staff.id&&title&&title.toLowerCase()!==role.toLowerCase())labels.push('Права: '+role);
 if(!m.active)labels.push('Доступ отозван');
 return labels.join(' · ')
}
function accountRows(){
 if(!desk.members)return '<p class="muted">Получаю список…</p>';
 return desk.members.map(m=>{
  const root=ownerId(m.id);
  const own=m.id===snap.staff.id;
  const info='<div><strong>'+e(displayName(m))+'</strong><p class="muted small">'+e(accountInfo(m))+'</p></div>';
  if(own||root)return '<div class="account-row account-static">'+info+'</div>';
  const actions=m.role==='director'&&!ownerAccount()?'<span class="muted small">Только просмотр</span>':
   '<div>'+(m.active&&ownerAccount()?btn('edit-role','Роль',m.id,'flat btn-sm'):'')+btn('rotate-account','Сменить доступ',m.id,'flat btn-sm')+(m.active?btn('revoke-account','Отозвать',m.id,'link-button btn-sm'):'')+'</div>';
  return '<div class="account-row">'+info+actions+'</div>'
 }).join('')
}
function showKey(r){
 showDialog(dlgTop('Личный ключ · '+r.id)+'<p>'+(r.role==='student'?'Ученику будут видны только его выдачи.':r.role==='director'?'Доступна только сводка.':'Куратор может управлять техникой и аккаунтами.')+' Скопируйте ключ сейчас и передайте лично. Повторно он не отображается.</p><pre class="secret" id="staff-key">'+e(r.key)+'</pre>'+btn('copy','Скопировать','staff-key','primary')+modalMsg)
}
function profile(){
 const colors=Object.entries(themes).map(([v,title])=>'<button class="swatch swatch-'+v+'" type="button" data-action="theme" data-id="'+v+'" aria-pressed="'+(v===snap.theme)+'"><span></span>'+title+'</button>').join('');
 const style=panel('Оформление','<div class="panel-body"><p class="muted">Тема вашего кабинета</p><div class="swatches">'+colors+'</div></div>');
 if(!isAdmin())return style;
 const profile=panel('Мой профиль','<div class="panel-body"><form id="profile-form" class="stack"><label>Имя<input name="display" maxlength="60" required value="'+e(displayName(snap.staff))+'"></label><label>Роль<input name="title" maxlength="40" placeholder="Куратор" value="'+e(snap.staff.title)+'" aria-describedby="title-note"></label><small class="muted" id="title-note">Здесь меняется только подпись в профиле.</small><button class="secondary">Сохранить</button></form></div>');
 return '<div class="preferences personal">'+profile+style+'</div>'
}
function modelStatus(){
 if(snap.ai_origin==='locked')return 'Ключ недоступен. Добавьте его заново.';
 if(!snap.ai_model)return 'Внешняя модель отключена';
 if(snap.ai_failed_at)return 'Модель не ответила · '+dt(snap.ai_failed_at)+' МСК';
 if(snap.ai_checked_at)return 'Последний ответ · '+dt(snap.ai_checked_at)+' МСК';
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
 const people=panel('Аккаунты','<div class="panel-body"><form id="member-form" class="stack"><div class="form-row"><label>Права доступа<select name="role"><option value="student">Ученик</option><option value="curator">Куратор</option>'+(ownerAccount()?'<option value="director">Наблюдатель</option>':'')+'</select></label><label>Имя<input name="display" maxlength="60" required autocomplete="off"></label></div>'+
 '<div class="form-row"><label>Логин<input name="username" maxlength="32" required pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]*" placeholder="ivan08" autocomplete="off"></label><label>Пароль<input name="password" type="password" required minlength="10" maxlength="128" placeholder="От 10 символов" autocomplete="new-password"></label></div><button class="primary">Создать аккаунт</button></form><div id="members">'+accountRows()+'</div></div>');
 return '<div class="preferences management">'+people+ai+'</div>'
}
function software(){
 const status={waiting:'Ждёт на ПК',manual:'Вручную',running:'Устанавливается',finished:'WinGet завершён',verified:'Проверено',cancelled:'Отменено',expired:'Срок истёк',unconfirmed:'Нет результата',declined:'Отклонено',failed:'Ошибка установки'};
 const rows=(desk.jobs||[]).map(j=>'<div class="account-row"><div><strong>'+e(j.label)+'</strong> · '+e(j.device)+'<p class="small muted">'+dt(j.changed)+' · '+e(actorLabel(j.owner))+'</p></div><div><span class="job-state">'+e(status[j.state])+'</span>'+
 (['waiting','manual','failed','finished','unconfirmed'].includes(j.state)?btn('verify-app','Проверено',j.id,'flat btn-sm'):'')+(['manual','waiting','failed'].includes(j.state)?btn('cancel-app','Отменить',j.id,'link-button btn-sm'):'')+'</div></div>').join('');
 return panel('Программы для ПК','<div class="panel-body instructions"><p>Напишите помощнику, например «Установи VS Code на PC-01» или «Обнови Python на PC-01». Проверьте перечень устройств и подтвердите заявку.</p>'+
 '<p>На ноутбуке откройте установленный LabWatch.exe из папки Program Files / LabWatchHealth от имени администратора. Подтвердите выбранную программу. Для обновлений нужны агент 0.8.5 и WinGet.</p>'+
 '<p class="muted">Каталог · '+e(desk.catalog.join(' · ')||'Загружается…')+'. Прочие программы IT устанавливает вручную. Заявки действуют 24 часа.</p></div>',btn('start-app','Создать заявку','','primary'))+
 panel('Заявки','<div class="panel-body">'+(rows||'<p class="muted">'+(desk.jobs?'Пока нет заявок.':'Загружаю…')+'</p>')+'</div>',btn('refresh-apps','Обновить','','flat btn-sm'))
}
function newChat(device=''){
 desk.turn++;desk.chatError='';desk.thread=null;desk.history=[];desk.device=device;desk.question='';desk.pending='';desk.aiWait=false;
 if(!['local','main'].includes(desk.mode))desk.mode='main'
}
function privacyText(){return 'Не вводите персональные данные.'}
function assistant(){
 const selected=desk.device;
 const targets='<option value="">Все ПК</option>'+snap.devices.map(d=>'<option value="'+e(d.id)+'" '+(selected===d.id?'selected':'')+'>'+e(d.id)+' · '+e(d.room)+'</option>').join('');
 desk.mode=snap.ai_model?'main':'local';
 const empty=!desk.history.length&&!desk.aiWait;
 const examples=selected?['Проверь '+selected,'Покажи ошибки '+selected]:snap.devices.length?['Какие ноутбуки готовы к выдаче?','Проверь все ПК']:['Как подключить ноутбук?','Как выдать ноутбук ученику?'];
 const intro='<div class="chat-welcome"><span class="ray">'+rayFace+'</span><h2>'+(selected?'Что узнать о '+e(selected)+'?':'Чем помочь?')+'</h2></div>';
 const prompts='<div class="prompts">'+examples.map(q=>btn('suggest',e(q),q,'suggestion')).join('')+'</div>';
 const context=snap.devices.length||selected?'<header class="context-bar"><div>'+ico('devices')+'<select id="assistant-device" aria-label="Выбрать ноутбук" '+(desk.aiWait?'disabled':'')+'>'+targets+'</select></div>'+
 (selected?btn('device','Карточка ПК',selected,'link-button btn-sm'):'')+'</header>':'';
 const thread=desk.history.map(turnHtml).join('');
 return '<section class="conversation '+(empty?'is-empty':'')+'">'+context+
 '<div id="answers" role="log" aria-live="polite"><div class="chat-column">'+(empty?intro:thread)+
 (desk.aiWait?'<div class="user-said">'+e(desk.pending)+'</div><div class="waiting">'+rayFace+typingDots()+' Готовлю ответ</div>':'')+'</div></div>'+
 '<div class="composer-area"><form id="assistant-form" class="composer"><textarea aria-label="Сообщение" id="ask-text" name="question" maxlength="3500" rows="1" placeholder="Напишите Лучу…" required>'+e(desk.question)+'</textarea>'+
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
 return 'Замер '+dt(d.checked_at)+' · CPU '+Math.round(d.cpu)+'% · RAM '+Math.round(d.ram)+'% · Диск '+Math.round(d.disk)+'%\nЗа 24 часа · сбои питания '+(logs.restarts??'—')+', диска '+(logs.disk??'—')+', приложений '+(logs.crashes??'—')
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
 const parts=['Получено ответов · '+replies.length+' из '+batch.targets.length];
 if(newer.length)parts.push('Уже есть новая проверка · '+newer.join(', '));
 if(attention.length)parts.push('Есть события Windows · '+attention.join(', '));
 if(unavailable.length)parts.push('Не все журналы доступны · '+unavailable.join(', '));
 if(awaited.length)parts.push((snap.now>=batch.expires?'Нет подтверждения · ':'Ожидаем · ')+awaited.join(', '));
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
  return '<div class="work-plan"><strong>'+e(i.device_id)+' · '+e(i.title)+'</strong><p>'+e(pending||(i.can_approve?'Агент может пересоздать служебный кеш LabWatch. Личные файлы не затрагиваются.':steps[i.kind]||i.diagnosis))+'</p>'+(i.can_approve?btn('approve','Согласовать восстановление',i.id,'primary btn-sm'):'')+'</div>'
 }).join('');
}
function autoReview(){
 const job=desk.review;
 if(!job||desk.aiWait||!snap.ai_model||document.hidden)return;
 if(job.seq!==desk.turn||job.id!==desk.device||snap.now-job.requested>60){desk.review=null;return}
 const d=snap.devices.find(x=>x.id===job.id);
 if(!d?.fresh||d.checking||!d.checked_at||d.checked_at<job.requested)return;
 desk.review=null;
 sendChat('Разбери свежую диагностику. Кратко оцени готовность, риски и следующий безопасный шаг. Отделяй факты от предположений.',d.checked_at)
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
function turnHtml(m,i){
 const opinions=(m.opinions||[]).map(o=>'<details class="opinion"><summary>'+e(modelName(o.model))+(o.ok?'':' · нет ответа')+'</summary><div>'+answerText(o.text)+'</div></details>').join('');
 const p=m.plan;
 const plan=p?'<div class="work-plan"><strong>'+e(p.app)+' · '+p.targets.length+' ПК</strong><p>'+e(p.targets.join(', '))+'</p>'+
 (p.excluded.length?'<p class="muted small">Исключены · '+e(p.excluded.join(', '))+'</p>':'')+
 '<div class="actions">'+(!m.confirmed&&p.expires>snap.now?btn('approve-app','Подтвердить заявку',p.id,'primary btn-sm'):'<span class="muted small">'+(m.confirmed?'Заявка создана':'Срок плана истёк или он уже отправлен')+'</span>')+btn('open-jobs','К установкам','','link-button btn-sm')+'</div></div>':'';
 const d=m.device||m.check;
 const help=m.check||m.incidents?.length?'<div data-diagnosis="'+i+'">'+diagnosisCards(m)+'</div>':'';
 return '<article class="turn"><div class="user-said">'+e(m.q)+'</div><div class="bot-title">'+rayFace+'<strong>'+e(m.ai?modelName(m.source.split(' / ').pop()):m.source)+'</strong></div>'+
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
 const current=desk,seq=++current.turn;
 const req={device_id:desk.device||null,text:q,external:!!snap.ai_model&&desk.mode!=='local',
  advisers:desk.mode==='local'?'main':desk.mode,thread_id:desk.thread,remember:!!snap.ai_editable};
 if(checkedAt!==null)req.checked_at=checkedAt;
 if(req.external&&snap.operators?.length&&/^второе мнение\s*[:.,]?\s+/iu.test(q))req.advisers='all';
 if(!req.remember)req.history=desk.history.slice(-4).filter(m=>m.ai).map(m=>m.q);
 desk.question='';desk.pending=q;desk.aiWait=true;desk.chatError='';clearError();if(page==='assistant')render();else window.syncMini?.();
 try{
  const result=await json('/api/assistant',req);
  if(current!==desk||seq!==desk.turn)return;
  desk.thread=result.thread_id||null;desk.history.push({...result,q});desk.history=desk.history.slice(-30);
  if(result.check&&result.check===desk.device&&req.external&&result.requested){
   desk.review={id:result.check,requested:result.requested,seq}
  }
  if(result.check||result.batch||result.incidents?.length||req.external)await refresh(false)
 }catch(err){
  if(current===desk&&seq===desk.turn){desk.question=desk.question||q;desk.chatError=err.message;notify(err.message,true)}
 }finally{
  if(current===desk&&seq===desk.turn){
   desk.aiWait=false;desk.pending='';window.syncMini?.();autoReview();
   if(page==='assistant'){render();if(window.innerWidth>800)$('#ask-text')?.focus()}
  }
 }
}
async function dialogList(){
 const ctx=desk;
 const {dialogs}=await json('/api/dialogs');
 if(ctx!==desk||page!=='assistant')return;
 showDialog(dlgTop('История диалогов')+'<p class="muted small">Только для вашего аккаунта. До 20 диалогов за 7 дней, по 30 вопросов в каждом.</p>'+
 (dialogs.map(t=>'<div class="account-row"><div>'+btn('open-chat',e(t.title),t.id,'link-button')+'<p class="muted small">'+dt(t.updated)+' · '+e(t.device||'Все ПК')+'</p></div>'+btn('delete-chat',ico('trash')+' Удалить',t.id,'flat btn-sm')+'</div>').join('')||'<p class="empty">Сохранённых диалогов нет.</p>')+modalMsg)
}
function handlePortal(a,id,t){
 if(a==='edit-role'){
  const m=desk.members.find(x=>x.id===id);
  showDialog(dlgTop('Роль · '+id)+'<form id="role-form" class="stack" data-id="'+e(id)+'"><label>Роль<input name="title" maxlength="40" value="'+e(m.title)+'" placeholder="'+roleLabel[m.role]+'"></label><label>Права доступа<select name="role">'+Object.entries(roleLabel).map(([v,label])=>'<option value="'+v+'" '+(m.role===v?'selected':'')+'>'+label+'</option>').join('')+'</select></label><p class="muted small" id="role-info"></p><button class="primary">Сохранить роль</button></form>'+modalMsg);
  const sel=$('#role-form select');
  const field=$('#role-form input');
  field.oninput=sel.onchange=()=>{
   $('#role-info').textContent={curator:'Управление устройствами, аккаунтами и ИИ.',director:'Только сводка по кабинетам и проблемам.',student:'Выдача и возврат своего ноутбука.'}[sel.value];
   $('#role-form button').disabled=sel.value===m.role&&field.value===(m.title||"")
  };sel.onchange();return true
 }
 if(a==='new-chat'){newChat(desk.device);render();$('#ask-text').focus();return true}
 if(a==='suggest'){desk.question=$('#ask-text').value=id;growText($('#ask-text'));$('#ask-text').focus();return true}
 if(a==='open-jobs'){go('software');return true}
 if(a==='start-app'){newChat();desk.question='Установи ';go('assistant');$('#ask-text').focus();return true}
 if(a==='refresh-apps'){loadPane('software');return true}
 if(!['dialogs','open-chat','delete-chat','theme','revoke-account','rotate-account','approve-app','verify-app','cancel-app'].includes(a))return false;
 actionWork(async()=>{
  if(a==='theme'){
   const r=await json('/api/preferences',{theme:id});snap.theme=r.theme;applyTheme(r.theme);document.querySelectorAll('.swatch').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.id===r.theme)));notify('Тема сохранена');return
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
  if(a==='approve-app'){
   const result=await json('/api/software/'+id+'/confirm',{});
   const row=desk.history.find(m=>m.plan?.id===id);if(row)row.confirmed=true;
   notify('Заявка создана · '+result.count+' ПК');return
  }
  if(a==='verify-app'&&!confirm('Вы проверили установку приложения на этом ПК?'))return;
  await json('/api/software/'+id+'/decision',{decision:a==='verify-app'?'verified':'cancelled'});
  await loadPane('software');notify('Заявка обновлена')
 });
 return true
}
