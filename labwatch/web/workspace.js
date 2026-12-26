'use strict';
// Staff workspaces. No model key or employee credential is kept in web storage.
const freshDesk=()=>({device:'',agentQuery:'',agentGroup:'all',history:[],question:'',thread:null,mode:'local',aiWait:false,turn:0,detail:null,setup:null,members:null,jobs:null,catalog:[],commands:[],commandDevice:null,commandAt:0,commandDraft:'',seq:0});
let desk=freshDesk();
function resetDesk(){desk=freshDesk()}
function btn(action,title,id='',style='secondary'){
 return '<button type="button" class="'+style+'" data-action="'+action+'" data-id="'+e(id)+'">'+title+'</button>'
}
function go(section){
 hideDialog();selectedIncident=null;desk.detail=null;page=section;clearError();render();
 window.scrollTo(0,0);
 if(section==='settings'||section==='software')loadPane(section);
}
function modalInfo(text,err=false){
 const el=$('#modal-message');
 if(!el)return notify(text,err);
 el.textContent=text;el.className=err?'form-error':'green';
}
const modalMsg='<div id="modal-message" role="status"></div>';
function deviceSetup(d){
 const filename='LabWatch-'+(/^\d+\.\d+\.\d+$/.test(snap.version)?snap.version:'0.8.9')+'.exe';
 const command='.\\'+filename+' install';
 desk.detail=null;
 desk.setup={id:d.id,expires:d.expires};
 const help='<p>Откройте скачанный файл двойным щелчком и подтвердите установку в Windows. Можно также выполнить команду из папки с файлом в PowerShell от имени администратора.</p>'+
  '<div class="code-row"><pre class="secret" id="install-command">'+command+'</pre>'+btn('copy','Копировать','install-command','flat')+'</div>';
 showDialog(dlgTop('Подключение '+d.id)+
  '<p>Windows 10/11 · x64. Скачайте файл только на нужный ноутбук. Привязка сработает на первом ПК, который активирует код до <strong>'+e(new Date(d.expires*1000).toLocaleTimeString('ru-RU'))+'</strong>.</p>'+
  '<p class="note">Служба LabWatch автоматически запустится вместе с Windows. Она передаёт технические показатели и число системных ошибок. Содержимое файлов, экран и ввод с клавиатуры не собираются.</p>'+
  '<div class="actions">'+btn('installer',ico('download')+' Скачать '+filename,'','primary')+btn('qr','QR-метка',d.id,'flat')+btn('pair-new','Новый код',d.id,'flat')+'</div>'+help+
  '<details><summary>Если сервер недоступен</summary><p>Проверьте связь в PowerShell из папки с файлом. Проверка не расходует код и не устанавливает службу.</p>'+
  '<div class="code-row"><pre class="secret" id="check-command">.\\'+filename+' check</pre>'+btn('copy','Копировать','check-command','flat')+'</div>'+
  '<p>Если браузер добавил номер копии, укажите её точное имя. При повторном тайм-ауте сообщите IT номер WinHTTP. Новая загрузка с тем же кодом не продлевает срок.</p></details>'+
  '<p class="small muted">Используйте последнюю загрузку. Если агент уже установлен, проверьте его статус до переустановки. Для старого агента v0.6 используйте .\\install-agent.ps1 -Mode Remove из его архива. При блокировке неподписанного файла обратитесь к IT.</p>'+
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
   link.href=fileUrl;link.download=filename;document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(fileUrl),30000);
   modalInfo('Скачивание запущено. После установки удалите скачанный файл.');
  }catch(err){if(download.isConnected)modalInfo(err.message,true)}
  finally{download.disabled=false;download.innerHTML=original}
 };
}
function pairOptions(){
 return '<label class="check-line"><input type="checkbox" name="allow_repair">Восстановление кеша</label>'+repairInfo()+''
}
function editDevice(id){
 const d=snap.devices.find(x=>x.id===id);if(!d)return;
 desk.detail=null;
 showDialog(dlgTop('Название и кабинет')+'<p class="muted">'+e(id)+'</p><form id="edit-device-form" data-id="'+e(id)+'">'+
  '<label>Название<input name="label" required maxlength="60" value="'+e(d.label)+'"></label>'+
  '<label>Кабинет или кампус<input name="room" required maxlength="80" value="'+e(d.room)+'"></label>'+
  '<button class="primary">Сохранить</button></form>'+modalMsg);
}
function newPair(id){
 showDialog(dlgTop('Подключить заново')+'<p>Для '+e(id)+' будет подготовлен новый установщик. Прошлый код загрузки станет недействительным. Действующий агент потеряет доступ после привязки нового.</p><form id="pair-form" data-id="'+e(id)+'">'+pairOptions()+'<button class="primary">Создать установщик</button></form>'+modalMsg)
}
function uptimeText(sec){
 const s=Number(sec||0),d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
 return d?d+' д '+h+' ч':h?h+' ч '+m+' мин':m+' мин';
}
const cmdStates={queued:'В очереди',running:'Выполняется',done:'Выполнено',failed:'Ошибка',cancelled:'Отменено',expired:'Истекло'};
const smartNames={healthy:'В норме',warning:'Предупреждение',unhealthy:'Неисправен',unknown:'Нет данных'};
function versionAtLeast(value,min){
 const a=String(value||'').split('.').map(Number),b=String(min||'').split('.').map(Number);
 for(let i=0;i<3;i++){const x=a[i]||0,y=b[i]||0;if(x!==y)return x>y}
 return true;
}
function commandHistory(id){
 const list=desk.commandDevice===id&&desk.commands?desk.commands:[];
 if(!list.length)return '<p class="small muted">Команд на этом ПК ещё не было.</p>';
 return list.map(c=>{
  const cls=c.status==='done'?'ready':c.status==='failed'||c.status==='expired'?'attention':c.status==='cancelled'?'paused':c.status==='running'?'waking':'unknown';
  return '<div class="terminal-entry"><div class="terminal-head"><span class="badge '+cls+'">'+e(cmdStates[c.status]||c.status)+'</span><span class="small muted">'+dt(c.created)+(c.finished?' · '+dt(c.finished):'')+(c.exit_code!=null?' · код '+e(c.exit_code):'')+'</span>'+(c.status==='queued'?btn('cancel-command','Отменить',c.id,'flat'):'')+'</div>'+
   '<pre class="terminal-cmd">'+e(c.command)+'</pre>'+
   (c.output?'<pre class="terminal-out">'+e(c.output)+'</pre>':'')+
   (c.error?'<p class="form-error">'+e(c.error)+'</p>':'')+
   (c.truncated?'<p class="small muted">Вывод обрезан лимитом.</p>':'')+
  '</div>'
 }).join('')
}
function terminalSection(d){
 if(d.kind!=='real'||!isAdmin()||!d.agent_version)return '';
 if(!versionAtLeast(d.agent_version,'0.8.4'))return '<p class="small muted">Проверки доступны после обновления агента до 0.8.4 (сейчас '+e(d.agent_version)+').</p>';
 const active=commandHistory(d.id).includes('data-action="cancel-command"');
 const canRun=d.fresh&&!d.paused&&!active;
 return '<h3>Проверки агента</h3><select id="terminal-input" aria-label="Проверка" '+(canRun?'':'disabled')+'><option value="Get-Service LabWatchHealth">Состояние службы</option><option value="Get-Date" '+(desk.commandDraft==='Get-Date'?'selected':'')+'>Время на ПК</option></select>'+
  '<div class="actions">'+btn('run-command','Проверить',d.id,'primary')+'</div>'+
  (!canRun?'<p class="note">'+(active?'Предыдущая команда ещё в очереди или выполняется. Дождитесь результата или отмените её.':d.paused?'Сбор приостановлен: сначала возобновите агент.':'Нужна свежая связь с ПК. Команда будет доступна после очередного замера.')+'</p>':'')+
  '<div id="terminal-history">'+commandHistory(d.id)+'</div>';
}
async function loadCommands(id,force=false){
 if(!token)return;
 if(!force&&desk.commandDevice===id&&Date.now()-desk.commandAt<1500)return;
 const epoch=generation;desk.commandDevice=id;desk.commandAt=Date.now();
 try{
  const r=await json('/api/devices/'+encodeURIComponent(id)+'/commands');
  if(epoch!==generation||desk.detail!==id)return;
  desk.commands=Array.isArray(r.commands)?r.commands:[];
  const box=$('#terminal-history');if(box)box.innerHTML=commandHistory(id);
 }catch{}
}
function inspect(id,live=false){
 const d=snap.devices.find(x=>x.id===id);if(!d)return;
 desk.detail=id;desk.setup=null;selectedIncident=null;
 const real=d.kind==='real',managed=!!d.agent_version,admin=isAdmin();
 if(!live&&desk.commandDevice!==id){desk.commands=[];desk.commandDevice=null;desk.commandDraft=''}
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
 (!d.issued?'':btn('nav-loans','К выдаче',id,'flat'))+'</div>';
 const management=real&&admin?'<h3>Управление агентом</h3><div class="actions">'+
 btn('edit-device','Название и кабинет',id,'flat')+
 (managed?btn(d.paused?'resume':'pause',d.paused?'Возобновить сбор':'Приостановить сбор',id):'')+
 (snap.installer?btn('pair-new','Подключить заново',id):'')+
 (!managed&&!snap.installer?btn('rotate-token','Перевыпустить токен',id,'flat'):'')+(d.connected||d.pair_pending?btn('detach','Отозвать доступ',id,'danger'):'')+btn('remove','Удалить из парка',id,'danger')+
 '</div><p class="small muted">Пауза оставляет только проверку разрешения на сбор. Отзыв остановит связь. Для удаления службы на ПК откройте скачанный установщик ещё раз и подтвердите удаление.</p>':'';
 const meta=[d.windows_version?'Windows: '+e(d.windows_version):'',d.uptime!=null?'Работает: '+uptimeText(d.uptime):'',d.network!=null?'Сеть: '+(d.network?'доступна':'нет'):''].filter(Boolean).join(' · ');
 const software=d.software?.length?'<details id="pc-apps"><summary>Установленные программы · '+d.software.length+'</summary><p class="small">'+e(d.software.join(', '))+'</p>'+(d.software_at?'<p class="small muted">Снимок · '+dt(d.software_at)+'</p>':'')+'</details>':'';
 const html=dlgTop(d.label)+'<p class="muted">'+e(id)+' · '+e(d.room)+' · '+(real?(managed?'Агент '+e(d.agent_version):'Реальный ПК'):'Симуляция')+'</p>'+
 (meta?'<p class="small muted">'+meta+'</p>':'')+
 '<div class="detail-grid"><div>Состояние<strong>'+deviceBadge(d)+'</strong></div><div>CPU'+metric(d.cpu)+'</div><div>ОЗУ'+metric(d.ram)+capacity(d.ram_total,d.ram_available)+'</div><div>Диск'+metric(d.disk)+capacity(d.disk_total,d.disk_free)+'</div><div>Заряд<strong>'+batteryMetric(d)+'</strong></div><div>Последний замер<strong>'+dt(d.last_seen)+'</strong></div>'+(real?'<div>Температура<strong>'+(d.temperature!=null?e(Number(d.temperature).toFixed(1))+' °C':'—')+'</strong></div><div>SMART диска<strong>'+e(d.disk_health?smartNames[d.disk_health]||d.disk_health:'—')+'</strong></div>':'')+'</div>'+
 (real&&!d.fresh?'<p class="small muted">Нет свежего замера. Проверьте питание и связь с агентом.</p>':
  real&&d.ram_total==null?'<p class="small muted">Агент не передал объём ОЗУ. Для показателей в ГиБ нужна версия 0.8.9 или новее.</p>':'')+
 (d.fresh&&d.charging!=null?'<p>'+(d.charging?'Питание подключено':'Работает от батареи')+'</p>':'')+software+
 (d.readiness_reason?'<p class="note">'+e(d.readiness_reason)+'</p>':'')+
 (pending?'<p class="note">'+e(pending)+'</p>':'')+evs+
 (links?'<div class="actions">'+links+'</div>':'')+controls+management+terminalSection(d)+modalMsg;
 if(live){
  const activeButton=document.activeElement?.dataset?.action;
  const activeId=document.activeElement?.id;
  const scroll=$('#dialog').scrollTop;
  const prev=$('#modal-message')?.textContent;
  const appsOpen=$('#pc-apps')?.open;
  const appsFocused=document.activeElement?.matches?.('#pc-apps summary');
  $('#dialog-content').innerHTML=html;
  if(appsOpen&&$('#pc-apps'))$('#pc-apps').open=true;
  if(appsFocused)$('#pc-apps summary')?.focus?.({preventScroll:true});
  $('#dialog').scrollTop=scroll;
  if(prev)modalInfo(prev,true);
  if(activeButton)$('#dialog-content [data-action="'+activeButton+'"]')?.focus?.({preventScroll:true});
  else if(activeId)$('#'+activeId)?.focus?.({preventScroll:true})
 }else{showDialog(html);if(real&&admin)loadCommands(id,true)}
}
function handleDesk(a,id,t){
 if(a==='agent-filter'){desk.agentGroup=id;render();return true}
 if(a==='new-device'){go('devices');$('#register-form input')?.focus();return true}
 if(a==='device'){inspect(id);return true}
 if(a==='pair-new'){desk.detail=null;newPair(id);return true}
 if(a==='edit-device'){editDevice(id);return true}
 if(a==='run-command'){
  const text=String($('#terminal-input')?.value||'').trim();
  if(!text){modalInfo('Выберите проверку',true);return true}
  if(!confirm('Запустить проверку на '+id+' от имени службы LocalService (без прав администратора)?\n\n'+text+'\n\nЗапуск и вывод будут записаны в журнал.'))return true;
  actionWork(async()=>{await json('/api/devices/'+encodeURIComponent(id)+'/command',{text});desk.commandDraft='';const input=$('#terminal-input');if(input)input.value='';modalInfo('Команда поставлена в очередь. Ждём агента…');await loadCommands(id,true)});return true
 }
 if(a==='cancel-command'){
  if(!confirm('Отменить команду, пока агент её не получил?'))return true;
  actionWork(async()=>{await json('/api/commands/'+encodeURIComponent(id)+'/cancel',{});if(desk.commandDevice)await loadCommands(desk.commandDevice,true);modalInfo('Команда отменена')});return true
 }
 if(a==='ai-settings'){aiSettings();return true}
 if(a==='nav-loans'){go('checkout');return true}
 if(a==='ask-device'){newChat(id);go('assistant');return true}
 if(handlePortal(a,id,t))return true;
 if(a==='copy'){copyText('#'+id);return true}
 if(!['pause','resume','detach','remove','diagnose','ai-check','ai-off'].includes(a))return false;
 actionWork(async()=>{
  if(a==='ai-check'||a==='ai-off'){
   if(a==='ai-off'&&!confirm('Отключить ИИ для всех сотрудников и удалить ключ, сохранённый в кабинете?'))return;
   modalInfo(a==='ai-off'?'Отключаю…':'Запрашиваю ответ модели…');
   const r=await json('/api/ai/'+(a==='ai-check'?'check':'disconnect'),{});
   hideDialog();if(a==="ai-off")desk.mode="local";notify(r.message);return
  }
  const d=snap.devices.find(x=>x.id===id);
  if(!d)return;
  if(a==='remove'&&!confirm('Удалить '+id+' из парка? Ключ агента и все коды подключения этого ПК будут отозваны. История сохранится. Для удаления службы с самого ПК нужен администратор Windows.'))return;
  if(a==='detach'&&!confirm('Отключить '+id+'? Текущий доступ агента и код установки будут отозваны.'))return;
  if(a==='pause'&&!confirm('Приостановить сбор на '+id+'? Агент продолжит проверять разрешение на возобновление.'))return;
  const mode=a==='pause'||a==='resume';
  const endpoint=mode?'pause':a;
  await json('/api/devices/'+encodeURIComponent(id)+'/'+endpoint,mode?{paused:a==='pause'}:{});
  if(a==='remove'){
   hideDialog();desk.detail=null;
   if(desk.device===id)newChat();
   notify('Устройство удалено из парка. Доступ отозван.');return
  }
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
 if(formID==='assistant-form')return sendChat(value('question'));
 return actionWork(async()=>{
  if(formID==='edit-device-form'){
   await json('/api/devices/'+encodeURIComponent(f.dataset.id)+'/edit',{label:value('label'),room:value('room')});
   hideDialog();desk.detail=null;notify('Название и кабинет сохранены');return
  }
  if(formID==='pair-form'){
   const r=await json('/api/devices/'+encodeURIComponent(f.dataset.id)+'/pair',{allow_repair:data.has('allow_repair')});deviceSetup(r)
  }
  if(formID==='role-form'){
   const role=value('role'),member=desk.members.find(m=>m.id===f.dataset.id),title=value('title');
   const path='/api/accounts/'+encodeURIComponent(f.dataset.id);
   if(role===member.role){
    await json(path+'/title',{title});hideDialog();notify('Название роли сохранено');await loadPane('settings');return
   }
   if(!confirm('Изменить права доступа на «'+roleLabel[role]+'»? Пользователю потребуется войти заново.'))return;
   const result=await json(path+'/role',{role,title});
   hideDialog();if(result.key)showKey(result);else notify('Права изменены. Логин и пароль сохранены.');

   await loadPane('settings');return
  }
  if(formID==='profile-form'){
   await json('/api/profile',{display:value('display'),title:value('title')});notify('Профиль сохранён');return
  }
  if(formID==='member-form'){
   if(value('role')==='curator'&&!confirm('Выдать полный доступ к управлению всей техникой и настройкам?'))return;
   await json('/api/accounts',{username:value('username'),role:value('role'),password:data.get('password'),display:value('display')});
   f.reset();notify('Аккаунт создан');await loadPane('settings')
  }
  if(formID==='model-form'){
   const body={provider:value('provider'),model:value('model')};
   if(value('api_secret'))body.key=value('api_secret');
   f.elements.api_secret.value='';modalInfo('Проверяю ответ модели…');
   const r=await json('/api/ai/configure',body);hideDialog();desk.mode='main';notify(r.message)
  }
 })
}
function updateDesk(){
 if(page==='assistant')refreshChecks();
 if(page==='software'&&!busy&&!$('#dialog').open&&Date.now()-lastPointer>750)loadPane('software');
 if(page==='agents'&&document.activeElement?.id==='agent-filter'&&!$('#dialog').open&&!busy&&Date.now()-lastPointer>750){
  const content=document.createElement('template');content.innerHTML=agents();
  const live=$('#view .panel-body');
  if(live)live.replaceWith(content.content.querySelector('.panel-body'));
 }
 if(!$('#dialog').open)return;
 if(desk.detail!==null&&isAdmin()&&snap.devices.find(x=>x.id===desk.detail)?.kind==='real')loadCommands(desk.detail);
 const typing=document.activeElement?.closest?.('#terminal-input');
 if(desk.detail!==null&&Date.now()-lastPointer>400&&!busy&&!typing)inspect(desk.detail,true);
 if(desk.setup&&$('#pair-status')){
  const d=snap.devices.find(x=>x.id===desk.setup.id);
  const accepted=d?.fresh&&d.agent_version&&!d.pair_pending&&d.connected&&d.paired_at>=desk.setup.expires-600;
  const remain=Math.max(0,Math.ceil(desk.setup.expires-snap.now));
  const pending=d?.pair_pending&&remain>0;
  const used=d?.paired_at>=desk.setup.expires-600;
  const dl=$('[data-action="installer"]');
  if(dl&&!pending)dl.disabled=true;
  $('#pair-status').textContent=accepted?'Первый замер получен · '+dt(d.last_seen):pending?'До истечения кода · '+Math.floor(remain/60)+':'+String(remain%60).padStart(2,'0'):used?'Привязка выполнена. Ожидаем первый замер…':'Код больше не действует. Нажмите «Новый код» и скачайте свежий файл.'
 }
}
