'use strict';
const $=s=>document.querySelector(s);
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons={...uiIcons,sim:'<path d="M9 3h6m-5 0v7L4 20h16l-6-10V3M7 15h10"/>'};
const ico=name=>'<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(icons[name]||icons.incidents)+'</svg>';
const nav=[['overview','Обзор','overview'],['devices','Устройства','devices'],['agents','Агенты','brand'],['checkout','Выдача','checkout'],['readiness','Готовность','readiness'],['incidents','Инциденты','incidents'],['journal','Журнал','journal'],['assistant','Помощник','assistantNew'],['software','Установки','software'],['settings','Настройки','settings'],['sim','Тестовый стенд','sim']];
const states={paused:'Пауза',ready:'Готов',issued:'Выдан',offline:'Нет связи',sleep_expected:'Сон ожидается',waking:'Пробуждается',attention:'Требует внимания',unknown:'Ожидает агента',resolved:'Устранён',human:'Передан человеку',queued:'Одобрено',running:'Исполняется',verify:'Проверяется',succeeded:'Подтверждено',failed:'Не устранён',cancelled:'Отменено'};
try{sessionStorage.removeItem('labwatch_key')}catch{}
for(const el of document.querySelectorAll('.brand-symbol'))el.innerHTML=ico('brand');
$('#add-device').innerHTML=ico('plus')+' Добавить устройство';$('#logout').innerHTML=ico('logout')+' Выйти';
let generation=0,token='', lastActivity=Date.now(), lastPointer=0, snap=null, page='overview', selectedIncident=null, detailExplanation=null, busy=false, loading=null, refreshed=false;
let config={room:'Кабинет A',required:4,battery:30}, readyResult=null, filter='', onlyOpen=true, registerData={device_code:'',label:'',room:'Кабинет A'}, checkoutData={device:'',borrower:'',manual_confirmed:false}, returnData={device:''}, simData={};
let toastTimer;
function notify(msg,error=false){const el=$(error?'#error':'#toast');el.textContent=msg;el.classList.remove('hidden');if(!error){clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.add('hidden'),4200)}}
function clearError(){$('#error').classList.add('hidden')}
async function api(path,body,opts={}){
 const sentToken=token,epoch=generation;
 const ctrl=new AbortController();const timer=setTimeout(()=>ctrl.abort(),path.includes('ai/')||path.includes('assistant')||path.includes('explain')?45000:20000);
 let response;try{response=await fetch(path,{signal:ctrl.signal,method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)}),...opts})}catch(err){throw new Error(err.name==='AbortError'?'Сервер долго отвечает. Проверьте результат перед повтором.':'Нет связи с LabWatch. Проверьте подключение.')}finally{clearTimeout(timer)}
 if(epoch!==generation||sentToken!==token)throw new Error('Сеанс завершён');
 if(response.status===401){lock();const message='Войдите с действующим личным ключом';$('#login-error').textContent=message;throw new Error(message)}
 if(!response.ok){let detail;try{detail=(await response.json()).detail}catch{detail='HTTP '+response.status}throw new Error(typeof detail==='string'?detail:'Проверьте введённые данные')}
 return response;
}
async function json(path,body){const epoch=generation;const value=await (await api(path,body)).json();if(epoch!==generation)throw Error('Сеанс завершён');return value}
function lock(){generation++;resetDesk();filter='';simData={};busy=false;clearError();$('#toast').classList.add('hidden');$('#login-error').textContent='';token='';snap=null;page='overview';refreshed=false;readyResult=null;registerData={device_code:'',label:'',room:'Кабинет A'};checkoutData={device:'',borrower:'',manual_confirmed:false};returnData={device:''};hideDialog();selectedIncident=null;detailExplanation=null;$('#dialog-content').innerHTML='';$('#view').innerHTML='';$('#nav').innerHTML='';$('#subtitle').textContent='';$('#ai-side').textContent='';$('#key').value='';$('#shell').classList.add('hidden');$('#login').classList.remove('hidden');$('#chat-tools').innerHTML='';applyTheme('blue')}
function openShell(){$('#login').classList.add('hidden');$('#shell').classList.remove('hidden')}
function deviceBadge(d){return badge(d.state)+(d.issued&&d.state!=='issued'?' '+badge('issued'):'')}
function badge(s){return '<span class="badge '+e(s)+'">'+e(states[s]||s)+'</span>'}
const dt=t=>t==null?'—':new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const metric=(x,battery=false)=>x==null?'—':'<div class="metric">'+Math.round(x)+' %<div class="metric-track"><div class="metric-fill '+((battery?x<20:x>=95)?'bad':(battery?x<30:x>=85)?'warn':'')+'" style="width:'+Math.max(0,Math.min(100,x))+'%"></div></div></div>';
const batteryMetric=d=>d.fresh&&d.battery!=null?'<span class="battery '+(d.battery<30?'red':'')+'" title="'+(d.charging==null?'Питание неизвестно':d.charging?'Питание подключено':'Работает от батареи')+'">'+ico('battery')+Math.round(d.battery)+' %</span>':(d.last_battery==null?'—':'<span class="muted small" title="Последний замер; не текущий заряд">посл. '+Math.round(d.last_battery)+' %</span>');
const panel=(title,body,action='')=>'<section class="panel"><div class="panel-heading"><h2>'+e(title)+'</h2>'+action+'</div>'+body+'</section>';
const rooms=()=>[...new Set((snap?.devices||[]).map(d=>d.room))];
function roomOptions(selected){return rooms().length?rooms().map(r=>'<option '+(r===selected?'selected':'')+' value="'+e(r)+'">'+e(r)+'</option>').join(''):'<option value="">Нет кабинетов</option>'}
const active=()=>snap.incidents.filter(i=>i.resolved==null);
function incStatus(i){if(i.resolved!=null)return 'resolved';if(i.job&&['queued','running','verify','failed'].includes(i.job.status))return i.job.status;if(i.human)return 'human';return i.kind==='offline'?'offline':'attention'}
function showDialog(html){$('#dialog-content').innerHTML=html;const d=$('#dialog');if(!d.open)d.showModal()}
function hideDialog(){desk.detail=null;desk.setup=null;if($('#dialog').open)$('#dialog').close()}
function dlgTop(title){return '<div class="dialog-top"><h2 id="modal-heading">'+e(title)+'</h2><button class="close" data-action="close" aria-label="Закрыть">×</button></div>'}

function tableInc(list){return '<div class="table-wrap"><table><thead><tr><th>Время</th><th>Устройство</th><th>Кабинет</th><th>Описание</th><th>Статус</th><th>Действие</th></tr></thead><tbody>'+list.map(i=>'<tr><td>'+dt(i.opened)+'</td><td class="device-id">'+e(i.device_id)+'</td><td>'+e(i.room)+'</td><td>'+e(i.title)+'</td><td>'+badge(incStatus(i))+'</td><td><button class="secondary btn-sm" data-action="incident" data-id="'+i.id+'">Открыть</button></td></tr>').join('')+'</tbody></table>'+(!list.length?'<div class="empty">Нет инцидентов в этом списке.</div>':'')+'</div>'}
function localReadiness(){
 const ds=snap.devices.filter(d=>d.room===config.room), confirmed=ds.filter(d=>d.state==='ready'&&(config.battery===0||(d.battery!==null&&d.battery>=config.battery))).length;
 return {confirmed,deficit:Math.max(0,config.required-confirmed)};
}

const isAdmin=()=>snap?.staff?.role==='curator';

function checkout(){
 const open=snap.loans.filter(l=>l.returned==null), closed=snap.loans.filter(l=>l.returned!=null);
 const candidates=snap.devices.filter(d=>!d.issued);
 const options=list=>list.map(d=>'<option value="'+e(d.id)+'">'+e(d.label||d.id)+' — '+e(states[d.state]||d.state||'')+'</option>').join('');
 const rows=(list,ret)=>'<div class="table-wrap"><table><thead><tr><th>Устройство</th><th>Код получателя</th><th>Получено</th><th>Возвращено</th>'+(ret?'<th>Действие</th>':'')+'</tr></thead><tbody>'+list.map(l=>'<tr><td class="device-id">'+e(l.device_id)+'</td><td>'+e(l.borrower)+'</td><td>'+dt(l.opened)+'</td><td>'+dt(l.returned)+'</td>'+(ret?'<td><button class="secondary btn-sm" data-action="quick-return" data-id="'+e(l.device_id)+'">Вернуть</button></td>':'')+'</tr>').join('')+'</tbody></table>'+(!list.length?'<div class="empty">Нет записей.</div>':'')+'</div>';
 return '<div class="split">'+panel('Выдать ноутбук','<div class="panel-body"><form id="checkout-form"><label>QR-код или ID устройства<input required name="device" list="issue-options" placeholder="LAP-01 или LABWATCH:LAP-01" value="'+e(checkoutData.device)+'"><datalist id="issue-options">'+options(candidates)+'</datalist></label><label style="margin-top:10px">Код ученика / тестовый код<input name="borrower" required maxlength="32" pattern="[A-Za-z0-9_\\-]+" title="Латинские буквы, цифры, дефис или подчёркивание" placeholder="U-001" value="'+e(checkoutData.borrower)+'"></label><label class="check-line"><input type="checkbox" name="manual_confirmed" '+(checkoutData.manual_confirmed?'checked':'')+'> Ноутбук фактически выдан после очной проверки, даже если его готовность не подтверждена</label><button type="button" data-action="submit-form" class="primary" style="margin-top:14px">Подтвердить выдачу</button></form><p class="note">Используйте код, а не ФИО. Можно ввести ID или сканировать QR сканером, который вводит текст.</p></div>')+panel('Вернуть ноутбук','<div class="panel-body"><form id="return-form"><label>QR-код или ID устройства<input name="device" list="return-options" required value="'+e(returnData.device)+'" placeholder="LAP-01"><datalist id="return-options">'+options(open.map(l=>({id:l.device_id,label:l.device_id,state:"issued"})))+'</datalist></label><button type="button" data-action="submit-form" class="primary" style="margin-top:14px">Подтвердить возврат</button></form><p class="note">Возврат закрывает выдачу; готовность оценивается по последней доступной свежей телеметрии.</p></div>')+'</div>'+panel('Активные выдачи',rows(open,true))+panel('История возвратов',rows(closed,false));
}
function tokenDialog(id,key){desk.detail=null;selectedIncident=null;detailExplanation=null;showDialog(dlgTop('Токен устройства')+'<p>ID: <b>'+e(id)+'</b>. Скопируйте ключ сейчас. Он не отображается повторно.</p><pre class="secret" id="token-code">'+e(key)+'</pre><button class="primary" data-action="copy-token">Скопировать токен</button><p class="note">На Windows распакуйте архив агента, запустите Install-LabWatch.cmd от имени администратора, укажите HTTPS-адрес <b>'+e(location.origin)+'</b>, ID и этот токен. Не вводите ключ сотрудника на учебном ПК.</p>')}
function readiness(){
 if(!rooms().includes(config.room))config.room=rooms()[0]||'';
 if(!rooms().length)return panel('Готовность к занятию','<p class="empty">Сначала зарегистрируйте хотя бы одно устройство в разделе «Устройства».</p>');
 let body='<div class="panel-body"><form id="readiness-form" class="form-row"><label>Кабинет<select name="room">'+roomOptions(config.room)+'</select></label><label>Требуется ноутбуков<input type="number" min="1" max="200" name="required" required value="'+config.required+'"></label><label>Минимальный заряд, %<input type="number" min="0" max="100" name="battery" required value="'+config.battery+'"></label><button type="button" data-action="submit-form" class="primary">Проверить</button></form><p class="note">Заряд 0% отключает дополнительную проверку заряда; базовый порог 30% для известных показателей остаётся. Данные не гарантируют исправность всех программ — это оценка по доступной телеметрии.</p></div>';
 if(readyResult){const r=readyResult;body+='<div class="panel-body"><div class="ready-row"><div class="val"><span>Требуется</span><strong>'+r.required+'</strong></div><div class="val"><span>Подтверждено</span><strong class="green">'+r.confirmed+'</strong></div><div class="val"><span>Дефицит</span><strong class="'+(r.deficit?'red':'green')+'">'+r.deficit+'</strong></div></div><p style="margin-top:15px"><b>Готовые:</b> '+e(r.ready.join(', ')||'Нет')+'</p><p class="muted small">Проверено '+dt(r.at)+'</p><h3 style="margin-top:16px">Почему остальные исключены</h3>'+(r.excluded.length?'<ul class="sub-list">'+r.excluded.map(x=>'<li><b>'+e(x.id)+'</b> — '+e(x.reason)+'</li>').join('')+'</ul>':'<p class="muted">Нет исключений.</p>')+'<h3 style="margin-top:16px">Кандидаты из других кабинетов</h3><p>'+e(r.other_room_candidates.join(', ')||'Нет')+'</p><p class="muted small">Это кандидаты для согласования переноса, а не автоматически зарезервированные устройства.</p></div>'}
 return panel('Требования к занятию',body);
}
function incidents(){let list=onlyOpen?active():snap.incidents;return panel('Инциденты',tableInc(list),'<button class="secondary btn-sm" data-action="toggle-inc">'+(onlyOpen?'Показать историю':'Только активные')+'</button>')}
function journal(){let names={ai_budget:'Изменён лимит ИИ',removed:'Удаление из парка',software_plan:'Заявка на установку',software_result:'Результат установки',pair_requested:'Код подготовлен',paired:'Агент подключён',device_edited:'Изменены название или кабинет',command_queued:'Команда поставлена',command_started:'Команда выполняется',command_result:'Результат команды',command_cancelled:'Команда отменена',check_requested:'Запрошена диагностика',check_completed:'Диагностика получена',detached:'Доступ отозван',paused:'Сбор приостановлен',resumed:'Сбор возобновлён',model_changed:'Настройки ИИ',registered:'Регистрация',incident_open:'Обнаружен инцидент',incident_resolved:'Инцидент закрыт',recovery_approved:'Исправление одобрено',recovery_started:'Исправление запущено',recovery_result:'Результат агента',recovery_timeout:'Тайм-аут',escalated:'Передано человеку',checkout:'Выдача',checkout_manual:'Ручная выдача',return:'Возврат',simulation:'Сценарий',staff_issued:'Ключ сотрудника выдан',staff_revoked:'Ключ сотрудника отозван',device_token_rotated:'Токен устройства сменён',power_suspending:'Переход ко сну',power_resumed:'Пробуждение',power_telemetry_restored:'Телеметрия восстановлена',demo_seeded:'Создан стенд'};return panel('Журнал действий','<div class="table-wrap"><table><thead><tr><th>Время</th><th>Источник</th><th>Событие</th><th>Устройство</th><th>Подробности</th></tr></thead><tbody>'+snap.audit.map(a=>'<tr><td>'+dt(a.at)+'</td><td>'+e(a.actor)+'</td><td>'+e(names[a.event]||a.event)+'</td><td>'+e(a.device_id||'—')+'</td><td>'+e(a.detail)+'</td></tr>').join('')+'</tbody></table>'+(!snap.audit.length?'<div class="empty">Журнал пуст.</div>':'')+'</div>')}
function sim(){
 if(!snap.demo)return panel('Режим тестирования','<div class="panel-body"><p>Симулятор отключён. Перезапустите сервер в демо-режиме.</p></div>');
 const modes=[['normal','Норма'],['offline','Потеря связи'],['sleep','Переход ко сну'],['wake','Пробуждение'],['load','Устойчивый высокий CPU'],['cache','Ошибка кеша агента'],['low_battery','Низкий заряд'],['low_disk','Мало места']];
 return panel('Управляемые сценарии','<div class="panel-body"><p>Изменения затрагивают только симулированные устройства. CPU-инцидент появится после трёх измерений; потеря связи — через 30 секунд. «Сон» показывает ожидаемую паузу, «Пробуждение» возобновляет измерения.</p><div class="sim-tools">'+snap.devices.filter(d=>d.kind==='sim').map(d=>'<div class="sim-row"><div class="device-id">'+e(d.id)+'</div>'+badge(d.state)+'<div class="actions"><select class="sim-mode" data-id="'+e(d.id)+'" aria-label="Сценарий '+e(d.id)+'">'+modes.map(([v,t])=>'<option value="'+v+'" '+((simData[d.id]||d.sim_mode)===v?'selected':'')+'>'+t+'</option>').join('')+'</select><button class="secondary btn-sm" data-action="sim-apply" data-id="'+e(d.id)+'">Применить</button></div></div>').join('')+'</div><p class="note">Для Recovery выберите ошибку кеша, откройте инцидент и одобрите исправление. Симулятор выполнит его к следующему циклу телеметрии.</p></div>');
}
function render(){
 if(!snap)return;
 applyTheme(snap.theme);
 const curator=isAdmin();
 if(!curator&&page!=='settings')page='student';
 if(curator&&(page==='student'||(page==='sim'&&!snap.demo)))page='overview';
 const items=curator?nav.filter(([key])=>key!=='sim'||snap.demo):[['student','Мой ноутбук','devices'],['settings','Настройки','settings']];
 const navEl=$('#nav'),previousScroll=navEl.scrollLeft;
 navEl.innerHTML=items.map(([key,title,icon])=>'<button type="button" class="nav-button '+(page===key?'active':'')+'" data-action="nav" data-page="'+key+'" '+(page===key?'aria-current="page"':'')+'>'+ico(icon)+e(title)+'</button>').join('');
 navEl.scrollLeft=previousScroll;
 $('#page-title').textContent=items.find(x=>x[0]===page)?.[1]||'Обзор';
 $('#subtitle').innerHTML=ico('person')+'<span>'+(curator?'Куратор':'Ученик')+'<small>'+e(snap.staff.id)+'</small></span>';
 $('#add-device').classList.toggle('hidden',!curator||['devices','assistant','settings','software'].includes(page));
 $('#connection-text').textContent=snap.demo?'Локальный тест':'На связи';
 $('#ai-side').textContent=curator&&snap.ai_model?modelName(snap.ai_model):'';
 $('#chat-tools').innerHTML=page==='assistant'?btn('dialogs',ico('history')+' История','','flat btn-sm')+btn('new-chat',ico('plus')+' Новый чат','','primary btn-sm'):'';
 $('#shell').classList.toggle('chat-layout',page==='assistant');
 $('#view').innerHTML=({overview,devices,agents,checkout,readiness,incidents,journal,sim,assistant,settings,software,student})[page]();
 if(page==='assistant')positionChat();
 if(selectedIncident!==null&&$('#dialog').open)renderIncident();
}
function renderIncident(){
 const i=snap.incidents.find(x=>x.id===selectedIncident);if(!i){hideDialog();selectedIncident=null;return}
 const j=i.job;
 $('#dialog-content').innerHTML=dlgTop(i.title)+'<p class="muted">'+e(i.device_id)+' • '+e(i.room)+' • '+(i.device_kind==='sim'?'симуляция':'реальный агент')+'</p><div class="detail-grid"><div>Статус<br>'+badge(incStatus(i))+'</div><div>Открыт<br><b>'+dt(i.opened)+'</b></div><div>Закрыт<br><b>'+dt(i.resolved)+'</b></div></div><h3>Диагностика</h3><p class="detail-text">'+e(i.diagnosis)+'</p>'+(i.proposed_action?'<h3 style="margin-top:14px">Разрешённое действие</h3><p>'+e(i.proposed_action)+'. Не затрагивает системные и пользовательские файлы.</p>':'<p class="note">Для этого инцидента автоматическое исправление не предусмотрено.</p>')+(j?'<p class="note"><b>Задача:</b> '+e(states[j.status]||j.status)+'<br>'+e(j.detail||'Ожидается ответ агента')+'</p>':'')+(i.note?'<p class="note">'+e(i.note)+'</p>':'')+'<div class="actions" style="margin-top:18px">'+(i.can_approve?'<button class="primary" data-action="approve" data-id="'+i.id+'">Одобрить исправление</button>':'')+(i.resolved==null&&!i.human&&!['running','verify'].includes(j?.status)?'<button class="secondary" data-action="escalate" data-id="'+i.id+'">Передать специалисту</button>':'')+'<button class="flat" data-action="explain" data-id="'+i.id+'">'+(snap.ai_model?'Объяснить с ИИ':'Объяснить')+'</button></div>'+ (snap.ai_model?'<p class="note">По кнопке обезличенные метрики отправятся во внешний сервис '+e(snap.ai_provider)+'. Может расходовать лимит API. Совет ИИ не исполняется автоматически.</p>':'')+(detailExplanation?'<div class="note"><b>'+e(detailExplanation.source)+'</b><p style="white-space:pre-wrap">'+e(detailExplanation.text)+'</p></div>':'');
}
// Never replace interactive form controls between pointerdown and click/submit.
function canRefreshView(){
 const active=document.activeElement;
 return !busy&&!$('#dialog').open&&Date.now()-lastPointer>750&&!active?.closest?.('#view');
}
async function refresh(force=false){
 if(!token)return;
 if(loading){if(!force)return;await loading;if(!token)return}
 const startedToken=token;
 const work=(async()=>{
  try{
   const next=await json('/api/state');if(startedToken!==token)return;
   snap=next;$('#connection-dot').classList.remove('disconnected');$('#last-refresh').textContent='Обновлено: '+new Date().toLocaleTimeString('ru-RU');
   if(!refreshed||force||(!['assistant','settings','software'].includes(page)&&canRefreshView())){render();refreshed=true}
   else if(selectedIncident!==null&&$('#dialog').open&&!busy)renderIncident();
   $('#connection-text').textContent=snap.demo?'Локальный тест':'На связи';updateDesk();openShell()
  }catch(err){
   if(startedToken!==token)return;
   $('#connection-dot').classList.add('disconnected');$('#connection-text').textContent='Нет связи с сервером';if(force)notify(err.message,true)
  }
 })();
 loading=work;try{await work}finally{if(loading===work)loading=null}
}
function normalizeDevice(v){return String(v||'').trim().toUpperCase().replace(/^LABWATCH:/,'').trim()}
function formKind(form){return form.getAttribute('id')}
function formObj(form){const result=Object.fromEntries(new FormData(form));if(formKind(form)==='checkout-form')result.manual_confirmed=!!form.elements.manual_confirmed.checked;return result}
async function actionWork(fn){
 if(busy||!token)return;
 busy=true;const epoch=generation;clearError();
 try{await fn();if(epoch===generation)await refresh(true)}
 catch(err){if(epoch===generation&&token){if($('#dialog').open&&$('#modal-message'))modalInfo(err.message,true);else if($('#dialog').open){const box=document.createElement('p');box.className='error-box';box.textContent=err.message;$('#dialog-content').append(box)}else notify(err.message,true)}}
 finally{if(epoch===generation){busy=false;if($('#dialog').open&&desk.detail)inspect(desk.detail,true)}}
}
$('#login-form').addEventListener('submit',async ev=>{
 ev.preventDefault();const button=ev.target.querySelector('button');if(button.disabled)return;button.disabled=true;
 token=$('#key').value.trim();const startedToken=token;$('#login-error').textContent='';
 try{const next=await json('/api/state');if(token!==startedToken)return;snap=next;desk.mode=snap.ai_model?'main':'local';lastActivity=Date.now();$('#key').value='';openShell();render();refreshed=true}
 catch(err){if(!token||token===startedToken){lock();$('#login-error').textContent=err.message}}
 finally{button.disabled=false}
});
$('#logout').addEventListener('click',()=>{hideDialog();lock()});
$('#dialog').addEventListener('close',()=>{if($('#dialog').open)return;desk.detail=null;desk.setup=null;selectedIncident=null;detailExplanation=null;$('#dialog-content').innerHTML=''});
document.addEventListener('input',ev=>{
 const t=ev.target;
 if(t.id==='agent-filter'){desk.agentQuery=t.value;const pos=t.selectionStart;render();$('#agent-filter')?.focus();$('#agent-filter')?.setSelectionRange(pos,pos)}
 if(t.id==='device-filter'){filter=t.value;const pos=t.selectionStart;render();$('#device-filter')?.focus();$('#device-filter')?.setSelectionRange(pos,pos)}
 if(t.form&&formKind(t.form)==='register-form')registerData=formObj(t.form);
 if(t.closest('#assistant-form')&&t.name==='question')desk.question=t.value;
 if(t.id==='terminal-input')desk.commandDraft=t.value;
 if(t.id==='ask-text')growText(t);
 if(t.closest('#checkout-form'))checkoutData=formObj(t.closest('form'));
 if(t.closest('#return-form'))returnData=formObj(t.closest('form'));
 if(t.closest('#readiness-form')){const v=formObj(t.closest('form'));config={room:v.room,required:Number(v.required)||1,battery:Number(v.battery)||0};readyResult=null}
});
document.addEventListener('change',ev=>{
 const t=ev.target;
 if(t.id==='assistant-device'){const draft=desk.question;newChat(t.value);desk.question=draft;render();return}
 if(t.id==='reasoning-mode'){desk.mode=t.value;$('#privacy-tip').textContent=privacyText();return}
 if(t.id==='overview-room'){config.room=t.value;render()}
 if(t.classList.contains('sim-mode'))simData[t.dataset.id]=t.value;
});
const extraForms=new Set(['budget-form','model-form','pair-form','assistant-form','member-form','edit-device-form']);
const workflowForms=new Set(['register-form','checkout-form','return-form','readiness-form',...extraForms]);
function submitWorkflow(f){
 if(!f||!workflowForms.has(formKind(f))||busy||!token||!f.reportValidity())return;
 const key=formKind(f);if(extraForms.has(key))return deskSubmit(f,key);
 const b=formObj(f);
 return actionWork(async()=>{
 if(formKind(f)==='register-form'){
  const id=b.device_code.trim().toUpperCase();
  const r=await json('/api/devices',{id,label:b.label.trim()||id,room:b.room.trim(),...(snap.installer?{pair:true,allow_repair:!!b.allow_repair}:{})});
  registerData={device_code:'',label:'',room:b.room};filter='';
  if(r.pair_code)deviceSetup(r);else tokenDialog(r.id,r.token);
 }
 if(formKind(f)==='checkout-form'){if(b.manual_confirmed&&!confirm('Подтвердить фактическую выдачу после очной проверки? Это не изменит состояние техники и не разрешит исправление на выданном устройстве.'))return;await json('/api/checkout',{device_id:normalizeDevice(b.device),borrower:b.borrower.trim(),manual_confirmed:b.manual_confirmed});checkoutData={device:'',borrower:'',manual_confirmed:false};notify('Выдача зарегистрирована')}
 if(formKind(f)==='return-form'){await json('/api/return',{device_id:normalizeDevice(b.device)});returnData={device:''};notify('Возврат зарегистрирован')}
 if(formKind(f)==='readiness-form'){config={room:b.room,required:Number(b.required),battery:Number(b.battery)};readyResult=await json('/api/readiness',config);notify('Готовность проверена')}
 })
}
// Explicit workflow buttons do not trigger document navigation. Capture any
// native submit (including accessibility tools) before performing API actions.
document.addEventListener('submit',ev=>{
 const f=ev.target;if(!workflowForms.has(formKind(f)))return;
 ev.preventDefault();return submitWorkflow(f);
},true);
document.addEventListener('keydown',ev=>{
 if(ev.key==='Enter'&&ev.target.id==='ask-text'&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();return submitWorkflow(ev.target.form)}
 if(ev.key!=='Enter'||ev.isComposing||!ev.target.matches?.('input:not([type=checkbox])'))return;
 const f=ev.target.closest('form');if(!f||!workflowForms.has(formKind(f)))return;
 ev.preventDefault();return submitWorkflow(f);
},true);
document.addEventListener('click',ev=>{
 const t=ev.target.closest('[data-action]');if(!t)return;
 const a=t.dataset.action,id=t.dataset.id;
 if(a==='submit-form'){ev.preventDefault();return submitWorkflow(t.closest('form'))}
 if(a==='nav'){go(t.dataset.page);return}
 if(a==='nav-devices'){go('devices');return}
 if(handleDesk(a,id,t))return;
 if(a==='close'){hideDialog();return}
 if(a==='toggle-inc'){onlyOpen=!onlyOpen;render();return}
 if(a==='incident'){desk.detail=null;selectedIncident=Number(id);detailExplanation=null;showDialog('');renderIncident();return}
 if(a==='copy-token'){copyText('#token-code');return}
 if(a==='readiness-go'){page='readiness';render();if(config.room)actionWork(async()=>{readyResult=await json('/api/readiness',config)});return}
 actionWork(async()=>{
  if(a==='rotate-token'){if(!confirm('Старый токен немедленно перестанет работать. Вы уверены?'))return;const r=await json('/api/devices/'+encodeURIComponent(id)+'/rotate-token',{});tokenDialog(r.id,r.token)}
  if(a==='approve'){if(!confirm('Подтвердить пересоздание только собственного кеша LabWatch?'))return;await json('/api/incidents/'+id+'/approve',{});notify('Исправление согласовано. Ожидается агент.')}
  if(a==='escalate'){await json('/api/incidents/'+id+'/escalate',{});notify('Передано ответственному специалисту')}
  if(a==='explain'){const target=selectedIncident;const current=generation;let result;detailExplanation={source:'Диагностика',text:'Анализ…'};renderIncident();try{result=await json('/api/incidents/'+id+'/explain',{})}catch(err){result={source:'Диагностика',text:'Не удалось получить объяснение: '+err.message}}if(current===generation&&target===selectedIncident&&$('#dialog').open){detailExplanation=result;renderIncident()}}
  if(a==='sim-apply'){const mode=simData[id]||snap.devices.find(x=>x.id===id).sim_mode;await json('/api/sim',{device_id:id,mode});delete simData[id];notify('Сценарий применён')}
  if(a==='quick-return'){hideDialog();await json('/api/return',{device_id:id});notify('Возврат зарегистрирован')}
  if(a==='qr'){desk.detail=null;const r=await api('/api/label/'+encodeURIComponent(id));const blob=await r.blob();const url=URL.createObjectURL(blob);showDialog(dlgTop('QR-метка '+id)+'<p>Содержит только LABWATCH:'+e(id)+'. Распечатайте SVG и закрепите на ноутбуке.</p><img class="qr" alt="QR '+e(id)+'" src="'+url+'"><a class="link-button" href="'+url+'" download="'+e(id)+'.svg">Скачать SVG-метку</a>');setTimeout(()=>URL.revokeObjectURL(url),120000)}
 })
});
document.addEventListener('pointerdown',()=>{lastPointer=lastActivity=Date.now()},true);
document.addEventListener('keydown',()=>{lastActivity=Date.now()});
function pollDashboard(){
 if(!refreshed)return;
 if(token&&Date.now()-lastActivity>15*60*1000){lock();$('#login-error').textContent='Кабинет закрыт после 15 минут бездействия.';return}
 if(!document.hidden)refresh(false)
}
document.addEventListener('visibilitychange',pollDashboard);
setInterval(pollDashboard,3000);
