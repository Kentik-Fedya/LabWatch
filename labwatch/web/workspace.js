'use strict';
// Staff workspaces. No model key or employee credential is kept in web storage.
const freshDesk=()=>({device:'',agentQuery:'',agentGroup:'all',history:[],question:'',external:false,team:null,draft:'',detail:null,setup:null,posting:false,aiWait:false,teamSeq:0});
let desk=freshDesk();
function resetDesk(){desk=freshDesk()}
function btn(action,title,id='',style='secondary'){
 return '<button type="button" class="'+style+'" data-action="'+action+'" data-id="'+e(id)+'">'+title+'</button>'
}
function go(section){
 hideDialog();selectedIncident=null;desk.detail=null;page=section;clearError();render();
 window.scrollTo(0,0);
 if(section==='team')fetchTeam();
}
function modalInfo(text,err=false){
 const el=$('#modal-message');
 if(!el)return notify(text,err);
 el.textContent=text;el.className=err?'form-error':'green';
}
const modalMsg='<div id="modal-message" role="status"></div>';
function deviceSetup(d){
 const command='.\\LabWatch.exe install';
 desk.detail=null;
 desk.setup={id:d.id,expires:d.expires};
 const help='<p>Запустите PowerShell от имени администратора в папке с файлом и выполните команду.</p>'+
  '<div class="code-row"><pre class="secret" id="install-command">'+command+'</pre>'+btn('copy','Копировать','install-command','flat')+'</div>';
 showDialog(dlgTop('Подключение '+d.id)+
  '<p>Windows 10/11 · x64. Файл привязан к этому ПК и подходит для одной установки до <strong>'+e(new Date(d.expires*1000).toLocaleTimeString('ru-RU'))+'</strong>.</p>'+
  '<p class="note">Служба LabWatch автоматически запустится вместе с Windows. Она передаёт технические показатели и число системных ошибок. Содержимое файлов, экран и ввод с клавиатуры не собираются.</p>'+
  '<div class="actions">'+btn('installer',ico('download')+' Скачать LabWatch.exe','','primary')+'</div>'+help+
  '<p class="small muted">Имя файла должно быть LabWatch.exe. Если уже установлен новый агент, сначала выполните .\\LabWatch.exe remove. Для старого агента v0.6 используйте .\\install-agent.ps1 -Mode Remove из его архива. При блокировке неподписанного файла обратитесь к IT.</p>'+
  '<p id="pair-status" class="note">Ожидаем первый замер</p>'+modalMsg);
 const download=$('[data-action="installer"]');
 download.onclick=async ev=>{
  ev.stopPropagation();if(download.disabled)return;
  download.disabled=true;const original=download.innerHTML;download.textContent='Подготовка файла…';
  try{
   const response=await api('/api/installer',{code:d.pair_code});
   const file=await response.blob();if(!token||!download.isConnected)return;
   if(file.size<1024||await file.slice(0,2).text()!=='MZ')throw Error('Сервер не вернул установщик. Повторите скачивание.');
   const link=document.createElement('a');const fileUrl=URL.createObjectURL(file);
   link.href=fileUrl;link.download='LabWatch.exe';document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(fileUrl),30000);
   modalInfo('Скачивание запущено. После установки удалите скачанный файл.');
  }catch(err){if(download.isConnected)modalInfo(err.message,true)}
  finally{download.disabled=false;download.innerHTML=original}
 };
}
function pairOptions(){
 return '<label class="check-line"><input type="checkbox" name="allow_repair">Разрешить восстановление только кеша LabWatch после подтверждения сотрудником</label>'
}
function newPair(id){
 showDialog(dlgTop('Подключить заново')+'<p>Для '+e(id)+' будет подготовлен новый установщик. Прошлый код загрузки станет недействительным. Действующий агент потеряет доступ после привязки нового.</p><form id="pair-form" data-id="'+e(id)+'">'+pairOptions()+'<button class="primary">Создать установщик</button></form>'+modalMsg)
}
function inspect(id,live=false){
 const d=snap.devices.find(x=>x.id===id);if(!d)return;
 desk.detail=id;desk.setup=null;selectedIncident=null;
 const real=d.kind==='real',managed=!!d.agent_version,admin=isAdmin();
 const logs=d.system_events;
 const count=v=>v==null?'Нет доступа':v===30?'30+':v;
 const evs=logs?'<h3>События Windows за 24 часа</h3><div class="detail-grid">'+
 [['Сбои питания',logs.restarts],['Ошибки диска',logs.disk],['Сбои приложений',logs.crashes]].map(([label,v])=>'<div>'+label+'<strong>'+count(v)+'</strong></div>').join('')+
 '</div><p class="small muted">Последняя проверка журнала · '+dt(d.events_at)+'</p>':'';
 let pending=d.checking?'Диагностика запрошена. Ждём агента…':d.check_timeout?'Агент не ответил за минуту. Проверьте связь.':d.checked_at?'Получен ответ на запрос · '+dt(d.checked_at):'';
 if(d.paused)pending=d.control_at?'Пауза подтверждена агентом · '+dt(d.control_at):'Пауза задана. Ждём подтверждения агента.';
 if(!d.paused&&managed&&!d.last_seen)pending='Сбор разрешён. Ждём новый замер.';
 const links=active().filter(x=>x.device_id===id).map(x=>btn('incident',e(x.title),x.id,'flat')).join('');
 const controls='<div class="actions">'+(managed&&!d.paused&&d.fresh&&!d.checking?btn('diagnose','Проверить сейчас',id,'primary'):'')+
 btn('ask-device',ico('assistant')+' Спросить помощника',id)+btn('qr','QR-метка',id)+
 (!d.issued?btn('issue-device','Выдать',id,'flat'):btn('quick-return','Вернуть',id,'flat'))+'</div>';
 const management=real&&admin?'<h3>Управление агентом</h3><div class="actions">'+
 (managed?btn(d.paused?'resume':'pause',d.paused?'Возобновить сбор':'Приостановить сбор',id):'')+
 (snap.installer?btn('pair-new','Подключить заново',id):'')+
 (!managed&&!snap.installer?btn('rotate-token','Перевыпустить токен',id,'flat'):'')+(d.connected||d.pair_pending?btn('detach','Отозвать доступ',id,'danger'):'')+
 '</div><p class="small muted">Пауза оставляет только проверку разрешения на сбор. Отзыв остановит связь. Для удаления службы выполните .\\LabWatch.exe remove на самом ПК.</p>':'';
 const html=dlgTop(d.label)+'<p class="muted">'+e(id)+' · '+e(d.room)+' · '+(real?(managed?'Агент '+e(d.agent_version):'Реальный ПК'):'Симуляция')+'</p>'+
 '<div class="detail-grid"><div>Состояние<strong>'+deviceBadge(d)+'</strong></div><div>CPU'+metric(d.cpu)+'</div><div>RAM'+metric(d.ram)+'</div><div>Диск'+metric(d.disk)+'</div><div>Заряд<strong>'+batteryMetric(d)+'</strong></div><div>Последний замер<strong>'+dt(d.last_seen)+'</strong></div></div>'+
 (d.fresh&&d.charging!=null?'<p>'+(d.charging?'Питание подключено':'Работает от батареи')+'</p>':'')+
 (d.readiness_reason?'<p class="note">'+e(d.readiness_reason)+'</p>':'')+
 (pending?'<p class="note">'+e(pending)+'</p>':'')+evs+
 (links?'<div class="actions">'+links+'</div>':'')+controls+management+modalMsg;
 if(live){
  const activeButton=document.activeElement?.dataset?.action;
  const scroll=$('#dialog').scrollTop;
  const prev=$('#modal-message')?.textContent;
  $('#dialog-content').innerHTML=html;$('#dialog').scrollTop=scroll;
  if(prev)modalInfo(prev,true);
  if(activeButton)$('#dialog-content [data-action="'+activeButton+'"]')?.focus?.({preventScroll:true})
 }else showDialog(html)
}
function aiSettings(){
 return actionWork(async()=>{
  const {providers}=await json('/api/ai/providers');
  const current=snap.ai_provider||'SandBase';
  const options=providers.map(p=>'<option value="'+e(p.name)+'" data-model="'+e(p.suggested)+'" '+(p.name===current?'selected':'')+'>'+e(p.name)+'</option>').join('');
  const model=snap.ai_model||providers.find(x=>x.name===current)?.suggested||'';
  showDialog(dlgTop('Настройки ИИ')+'<form id="model-form" class="stack" autocomplete="off">'+
   '<label>Провайдер<select name="provider" id="provider">'+options+'</select></label>'+
   '<label>ID модели<input name="model" required maxlength="200" value="'+e(model)+'" placeholder="Из каталога провайдера"></label>'+
   '<label>Новый ключ API<input type="password" name="api_secret" autocomplete="new-password" required minlength="8" maxlength="2048" placeholder="Вставьте ключ провайдера"></label>'+
   '<p class="small muted">Проверка отправит один короткий запрос без данных ПК. Провайдер может списать плату. Ключ хранится на сервере в зашифрованном виде.</p>'+
   '<button class="primary">Проверить и сохранить</button></form>'+
   (snap.ai_model?'<div class="actions">'+btn('ai-check','Проверить текущую модель')+btn('ai-off','Отключить ИИ','','danger')+'</div>':'')+modalMsg);
  $('#provider').onchange=ev=>{const f=ev.target.form;f.elements.model.value=ev.target.selectedOptions[0].dataset.model;f.elements.api_secret.value=''}
 })
}
function assistant(){
 const target=desk.device&&snap.devices.find(x=>x.id===desk.device);
 const model=snap.ai_model?e(snap.ai_provider)+' · '+e(snap.ai_model):'Внешняя модель не подключена';
 const explanation=snap.ai_origin==='locked'?'Ключ не удалось открыть. Добавьте его заново.':snap.ai_checked_at?'Успешная проверка · '+dt(snap.ai_checked_at):'';
 const list='<option value="">Все устройства</option>'+snap.devices.map(d=>'<option value="'+e(d.id)+'" '+(d.id===desk.device?'selected':'')+'>'+e(d.id)+' · '+e(d.room)+'</option>').join('');
 const answer=desk.history.map((m,i)=>'<div class="chat-row mine"><div>'+e(m.q)+'</div></div><div class="chat-row"><span>'+e(m.source)+'</span><div>'+e(m.text)+'</div>'+
 (m.reason?'<p class="note">'+e(m.reason)+'</p>':'')+'<div class="actions">'+(m.incidents||[]).map(id=>btn('incident','Инцидент №'+id,id,'flat')).join('')+
 btn('share','Поделиться с командой',i,'link-button')+'</div></div>').join('');
 const actions=isAdmin()&&snap.ai_editable?btn('ai-settings','Настройки ИИ'):'';
 return panel('Диагностика', '<div class="panel-body"><div class="form-row"><label>Контекст<select id="assistant-device">'+list+'</select></label><div><strong>'+model+'</strong><p class="small muted">'+e(explanation)+'</p></div></div>'+
 '<div class="actions">'+(target?btn('device','Открыть карточку',target.id,'flat'):'')+
 (target?.fresh&&target.agent_version?btn('diagnose','Проверить сейчас',target.id,'secondary'):'')+'</div>'+
 '<div class="thread" id="answers" aria-live="polite">'+(answer||'<div class="prompt-start">'+ico('assistant')+'<h3>Что проверить?</h3><div class="actions">'+
 ['Что с ноутбуком?','Какие ПК можно выдать?','Как проверить готовность?'].map(q=>btn('suggest',q,q,'flat')).join('')+'</div></div>')+(desk.aiWait?'<p>Получаю ответ…</p>':'')+'</div>'+
 '<form id="assistant-form" class="stack"><label>Вопрос<textarea name="question" maxlength="800" rows="2" placeholder="Например, почему ноутбук не готов к выдаче?" required>'+e(desk.question)+'</textarea></label>'+
 (snap.ai_model?'<label class="check-line"><input type="checkbox" name="external" '+(desk.external?'checked':'')+'>Спросить ИИ. Провайдер получит вопрос, до трёх предыдущих вопросов и техническую сводку. Не вводите имена и ключи. Возможна плата.</label>':'<p class="small muted">Доступна сводка LabWatch по локальным правилам.</p>')+
 '<div class="actions"><button class="primary" '+(desk.aiWait?'disabled':'')+'>'+(snap.ai_model&&desk.external?'Спросить ИИ':'Показать сводку')+'</button>'+btn('clear-thread','Очистить диалог','','flat')+'</div></form></div>',actions)
}
function messages(){
 return desk.team?.messages.map(m=>'<div class="chat-row '+(m.sender===snap.staff.id?'mine':'')+'"><span>'+e(m.sender)+' · '+dt(m.at)+'</span><div>'+e(m.body)+'</div></div>').join('')||'<p class="empty">В чате пока нет сообщений.</p>'
}
function memberList(){
 return (desk.team?.members||[]).map(m=>'<div class="member"><div><strong>'+e(m.id)+'</strong><p class="small muted">'+(!m.active?'Доступ отозван':m.role==='admin'?'Администратор':'Куратор')+'</p></div>'+
 (m.active&&m.role==='curator'?btn('revoke','Отозвать',m.id,'flat btn-sm'):'')+'</div>').join('')
}
function team(){
 return '<div class="team-grid '+(isAdmin()?'':'single')+'">'+panel('Чат сотрудников','<div class="panel-body"><div class="thread" id="messages" role="log">'+messages()+'</div><form id="team-form" class="stack"><label>Сообщение<textarea name="message" rows="2" maxlength="2400" required placeholder="Сообщение коллегам">'+e(desk.draft)+'</textarea></label><p class="small muted">Видно всем сотрудникам. Хранятся до 200 сообщений за 7 дней. Не отправляйте ключи и данные учеников.</p><button class="primary">Отправить</button></form></div>')+
 (isAdmin()?panel('Участники','<div class="panel-body"><div id="members">'+memberList()+'</div><form id="member-form" class="stack"><label>ID нового куратора<input name="username" maxlength="32" required pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]*" placeholder="IT-02"></label><button class="secondary">Добавить куратора</button></form></div>'):'')+'</div>'
}
async function fetchTeam(){
 const current=desk;
 const request=++current.teamSeq;
 try{
  const result=await json('/api/team');
  if(current!==desk||request!==current.teamSeq||page!=='team')return;
  const old=desk.team;desk.team=result;
  const box=$('#messages');if(!box)return;
  if(!old||JSON.stringify(old.messages)!==JSON.stringify(result.messages)){
   const end=!old||box.scrollHeight-box.scrollTop-box.clientHeight<60;
   box.innerHTML=messages();if(end)box.scrollTop=box.scrollHeight
  }
  if($('#members')&&(!old||JSON.stringify(old.members)!==JSON.stringify(result.members)))$('#members').innerHTML=memberList()
 }catch(err){if(token&&desk===current&&page==='team')notify(err.message,true)}
}
function handleDesk(a,id,t){
 if(a==='agent-filter'){desk.agentGroup=id;render();return true}
 if(a==='new-device'){go('devices');$('#register-form input')?.focus();return true}
 if(a==='device'){inspect(id);return true}
 if(a==='pair-new'){desk.detail=null;newPair(id);return true}
 if(a==='ai-settings'){aiSettings();return true}
 if(a==='ask-device'){desk.device=id;desk.history=[];desk.question='';go('assistant');return true}
 if(a==='issue-device'){checkoutData={device:id,borrower:'',manual_confirmed:false};go('checkout');$('#checkout-form input[name=borrower]')?.focus();return true}
 if(a==='clear-thread'){desk.history=[];desk.question='';render();return true}
 if(a==='suggest'){const input=$('#assistant-form textarea');desk.question=input.value=id;input.focus();return true}
 if(a==='share'){
  const m=desk.history[Number(id)];if(!m)return true;
  desk.draft=('Сводка · '+(desk.device||'Все устройства')+'\n'+m.text).slice(0,2400);go('team');$('#team-form textarea')?.focus();return true
 }
 if(a==='copy'){copyText('#'+id);return true}
 if(!['pause','resume','detach','diagnose','ai-check','ai-off','revoke'].includes(a))return false;
 actionWork(async()=>{
  if(a==='ai-check'||a==='ai-off'){
   if(a==='ai-off'&&!confirm('Отключить ИИ для всех сотрудников и удалить ключ, сохранённый в кабинете?'))return;
   modalInfo(a==='ai-off'?'Отключаю…':'Запрашиваю ответ модели…');
   const r=await json('/api/ai/'+(a==='ai-check'?'check':'disconnect'),{});
   hideDialog();desk.external=false;notify(r.message);return
  }
  if(a==='revoke'){
   if(!confirm('Отозвать доступ куратора '+id+'?'))return;
   await json('/api/team/members/'+encodeURIComponent(id)+'/revoke',{});
   await fetchTeam();notify('Доступ отозван');return
  }
  const d=snap.devices.find(x=>x.id===id);
  if(!d)return;
  if(a==='detach'&&!confirm('Отключить '+id+'? Текущий доступ агента и код установки будут отозваны.'))return;
  if(a==='pause'&&!confirm('Приостановить сбор на '+id+'? Агент продолжит проверять разрешение на возобновление.'))return;
  const mode=a==='pause'||a==='resume';
  const endpoint=mode?'pause':a;
  await json('/api/devices/'+encodeURIComponent(id)+'/'+endpoint,mode?{paused:a==='pause'}:{});
  if(a==='diagnose'&&!$('#dialog').open)inspect(id);
  notify(a==='diagnose'?'Запрос принят':mode?'Режим сбора изменён':'Доступ отозван')
 });return true
}
async function copyText(selector){
 const el=$(selector);if(!el)return;
 try{await navigator.clipboard.writeText(el.textContent);modalInfo('Скопировано')}
 catch{const range=document.createRange();range.selectNodeContents(el);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);modalInfo('Текст выделен. Скопируйте его вручную.')}
}
function deskSubmit(f,formID){
 const current=desk;
 const data=new FormData(f);
 const value=k=>String(data.get(k)||'').trim();
 if(formID==='assistant-form'){
  const q=value('question'),target=desk.device;if(!q||desk.aiWait)return;
  const external=data.has('external');
  const history=desk.history.slice(-3).map(m=>m.q);
  desk.aiWait=true;desk.question=q;render();
  return json('/api/assistant',{device_id:target||null,text:q,external,history}).then(m=>{
   if(current!==desk||desk.device!==target)return;
   desk.history.push({...m,q});desk.history=desk.history.slice(-12);desk.question=''
  }).catch(err=>{if(current===desk)notify(err.message,true)}).finally(()=>{
   if(current===desk){desk.aiWait=false;if(page==='assistant'){render();const box=$('#answers');box.scrollTop=box.scrollHeight}}
  })
 }
 return actionWork(async()=>{
  if(formID==='pair-form'){
   const r=await json('/api/devices/'+encodeURIComponent(f.dataset.id)+'/pair',{allow_repair:data.has('allow_repair')});deviceSetup(r)
  }
  if(formID==='member-form'){
   const r=await json('/api/team/members',{username:value('username')});
   showDialog(dlgTop('Ключ куратора '+r.id)+'<p>Этот ключ показывается один раз. Передайте его лично сотруднику.</p><pre class="secret" id="staff-key">'+e(r.key)+'</pre>'+btn('copy','Скопировать','staff-key','primary')+modalMsg);
   await fetchTeam()
  }
  if(formID==='team-form'){
   await json('/api/team/messages',{text:value('message')});desk.draft='';await fetchTeam()
  }
  if(formID==='model-form'){
   const body={key:value('api_secret'),provider:value('provider'),model:value('model')};
   f.elements.api_secret.value='';modalInfo('Проверяю ответ модели…');
   const r=await json('/api/ai/configure',body);hideDialog();notify(r.message)
  }
 })
}
function updateDesk(){
 if(page==='team')fetchTeam();
 if(page==='agents'&&document.activeElement?.id==='agent-filter'&&!$('#dialog').open&&!busy&&Date.now()-lastPointer>750){
  const content=document.createElement('template');content.innerHTML=agents();
  const live=$('#view .panel-body');
  if(live)live.replaceWith(content.content.querySelector('.panel-body'));
 }
 if(!$('#dialog').open)return;
 if(desk.detail!==null&&Date.now()-lastPointer>400&&!busy)inspect(desk.detail,true);
 if(desk.setup&&$('#pair-status')){
  const d=snap.devices.find(x=>x.id===desk.setup.id);
  const accepted=d?.fresh&&d.agent_version&&!d.pair_pending&&d.connected&&d.paired_at>=desk.setup.expires-600;
  $('#pair-status').textContent=accepted?'Первый замер получен · '+dt(d.last_seen):d?.pair_pending?'Ожидаем установки…':snap.now>=desk.setup.expires&&!(d?.paired_at>=desk.setup.expires-600)?'Срок кода истёк. Откройте карточку ПК и выберите «Подключить заново».':'Ожидаем первый замер…'
 }
}

