'use strict';
const $=s=>document.querySelector(s);
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons={overview:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',devices:'<rect x="4" y="3" width="16" height="13" rx="2"/><path d="M2 20h20"/>',checkout:'<path d="M6 3h12l3 5v12H3V8zM3 8h6l1 3h4l1-3h6"/>',readiness:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 6-7"/>',incidents:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/>',journal:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h6"/>',sim:'<path d="M8 3h8M10 3v7L4 20a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1L14 10V3M7 16h10"/>',person:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',check:'<path d="m5 12 4 4L19 6"/>',warning:'<path d="M12 3 2 21h20L12 3zm0 6v5m0 3h.01"/>',offline:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/>'};
const ico=name=>'<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(icons[name]||icons.incidents)+'</svg>';
const nav=[['overview','Обзор','overview'],['devices','Устройства','devices'],['checkout','Выдача','checkout'],['readiness','Готовность','readiness'],['incidents','Инциденты','incidents'],['journal','Журнал','journal'],['sim','Тестовый стенд','sim']];
const states={ready:'Готов',issued:'Выдан',offline:'Нет связи',sleep_expected:'Сон ожидается',waking:'Пробуждается',attention:'Требует внимания',unknown:'Ожидает агента',resolved:'Устранён',human:'Передан человеку',queued:'Одобрено',running:'Исполняется',verify:'Проверяется',succeeded:'Подтверждено',failed:'Не устранён',cancelled:'Отменено'};
sessionStorage.removeItem('labwatch_key');
let token='', lastActivity=Date.now(), lastPointer=0, snap=null, page='overview', selectedIncident=null, detailExplanation=null, busy=false, loading=null, refreshed=false;
let config={room:'Кабинет A',required:4,battery:30}, readyResult=null, filter='', onlyOpen=true, registerData={id:'',label:'',room:'Кабинет A'}, checkoutData={device:'',borrower:'',manual_confirmed:false}, returnData={device:''}, simData={};
let toastTimer;
function notify(msg,error=false){const el=$(error?'#error':'#toast');el.textContent=msg;el.classList.remove('hidden');if(!error){clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.add('hidden'),4200)}}
function clearError(){$('#error').classList.add('hidden')}
async function api(path,body,opts={}){
 const sentToken=token;
 const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)}),...opts});
 if(sentToken!==token)throw new Error('Сеанс завершён');
 if(response.status===401){lock();const message='Войдите с действующим ключом сотрудника';$('#login-error').textContent=message;throw new Error(message)}
 if(!response.ok){let detail;try{detail=(await response.json()).detail}catch{detail='HTTP '+response.status}throw new Error(typeof detail==='string'?detail:'Проверьте введённые данные')}
 return response;
}
async function json(path,body){return (await api(path,body)).json()}
function lock(){$('#login-error').textContent='';token='';snap=null;page='overview';refreshed=false;readyResult=null;registerData={id:'',label:'',room:'Кабинет A'};checkoutData={device:'',borrower:'',manual_confirmed:false};returnData={device:''};hideDialog();selectedIncident=null;detailExplanation=null;$('#dialog-content').innerHTML='';$('#view').innerHTML='';$('#nav').innerHTML='';$('#key').value='';$('#shell').classList.add('hidden');$('#login').classList.remove('hidden')}
function openShell(){$('#login').classList.add('hidden');$('#shell').classList.remove('hidden')}
function deviceBadge(d){return badge(d.state)+(d.issued&&d.state!=='issued'?' '+badge('issued'):'')}
function badge(s){const symbol={ready:'check',issued:'person',offline:'offline',attention:'warning',resolved:'check'}[s];return '<span class="badge '+e(s)+'">'+(symbol?ico(symbol):'')+e(states[s]||s)+'</span>'}
const dt=t=>t==null?'—':new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const metric=(x,battery=false)=>x==null?'—':'<div class="metric">'+Math.round(x)+' %<div class="metric-track"><div class="metric-fill '+((battery?x<20:x>=95)?'bad':(battery?x<30:x>=85)?'warn':'')+'" style="width:'+Math.max(0,Math.min(100,x))+'%"></div></div></div>';
const batteryMetric=d=>d.fresh?metric(d.battery,true):(d.last_battery==null?'—':'<span class="muted small" title="Последний замер; не текущий заряд">посл. '+Math.round(d.last_battery)+' %</span>');
const panel=(title,body,action='')=>'<section class="panel"><div class="panel-heading"><h2>'+e(title)+'</h2>'+action+'</div>'+body+'</section>';
const rooms=()=>[...new Set((snap?.devices||[]).map(d=>d.room))];
function roomOptions(selected){return rooms().length?rooms().map(r=>'<option '+(r===selected?'selected':'')+' value="'+e(r)+'">'+e(r)+'</option>').join(''):'<option value="">Нет кабинетов</option>'}
const active=()=>snap.incidents.filter(i=>i.resolved==null);
function incStatus(i){if(i.resolved!=null)return 'resolved';if(i.job&&['queued','running','verify','failed'].includes(i.job.status))return i.job.status;if(i.human)return 'human';return i.kind==='offline'?'offline':'attention'}
function showDialog(html){$('#dialog-content').innerHTML=html;const d=$('#dialog');if(!d.open)d.showModal()}
function hideDialog(){if($('#dialog').open)$('#dialog').close()}
function dlgTop(title){return '<div class="dialog-top"><h2>'+e(title)+'</h2><button class="close" data-action="close" aria-label="Закрыть">×</button></div>'}
function stats(){return '<div class="stats">'+[['devices','Устройств',snap.counts.total],['readiness','Готовы',snap.counts.ready],['person','Выданы',snap.counts.issued],['incidents','Инциденты',snap.counts.incidents]].map(([i,t,v])=>'<div class="stat"><div class="stat-icon">'+ico(i)+'</div><div><div class="stat-label">'+t+'</div><div class="stat-value digits">'+v+'</div></div></div>').join('')+'</div>'}
function tableDevices(list,actions=false){return '<div class="table-wrap"><table><thead><tr><th>Устройство</th><th>Кабинет</th><th>Состояние</th><th>CPU</th><th>RAM</th><th>Диск</th><th>Заряд</th><th>Последний замер</th>'+(actions?'<th>Метка</th>':'')+'</tr></thead><tbody>'+list.map(d=>'<tr><td class="device-id"><button class="link-button" data-action="device" data-id="'+e(d.id)+'">'+e(d.id)+'</button><small>'+(d.kind==='sim'?'СИМУЛЯЦИЯ':'РЕАЛЬНЫЙ АГЕНТ')+'</small></td><td>'+e(d.room)+'</td><td>'+deviceBadge(d)+(d.readiness_reason?'<small class="reason">'+e(d.readiness_reason)+'</small>':'')+'</td><td>'+metric(d.cpu)+'</td><td>'+metric(d.ram)+'</td><td>'+metric(d.disk)+'</td><td>'+batteryMetric(d)+'</td><td>'+dt(d.last_seen)+'</td>'+(actions?'<td><button class="secondary btn-sm" data-action="qr" data-id="'+e(d.id)+'">QR</button></td>':'')+'</tr>').join('')+'</tbody></table>'+(!list.length?'<div class="empty">Устройств пока нет.</div>':'')+'</div>'}
function tableInc(list){return '<div class="table-wrap"><table><thead><tr><th>Время</th><th>Устройство</th><th>Кабинет</th><th>Описание</th><th>Статус</th><th>Действие</th></tr></thead><tbody>'+list.map(i=>'<tr><td>'+dt(i.opened)+'</td><td class="device-id">'+e(i.device_id)+'</td><td>'+e(i.room)+'</td><td>'+e(i.title)+'</td><td>'+badge(incStatus(i))+'</td><td><button class="secondary btn-sm" data-action="incident" data-id="'+i.id+'">Открыть</button></td></tr>').join('')+'</tbody></table>'+(!list.length?'<div class="empty">Нет инцидентов в этом списке.</div>':'')+'</div>'}
function localReadiness(){
 const ds=snap.devices.filter(d=>d.room===config.room), confirmed=ds.filter(d=>d.state==='ready'&&(config.battery===0||(d.battery!==null&&d.battery>=config.battery))).length;
 return {confirmed,deficit:Math.max(0,config.required-confirmed)};
}
function overview(){
 if(!rooms().includes(config.room))config.room=rooms()[0]||'';
 const r=localReadiness();
 return stats()+'<section class="panel readiness"><h2>Готовность к занятию</h2><div class="ready-row"><label>Кабинет<select id="overview-room" name="room" aria-label="Кабинет">'+roomOptions(config.room)+'</select></label><div class="val"><span>Требуется</span><strong class="digits">'+config.required+'</strong></div><div class="val"><span>Готовы (подтверждено)</span><strong class="green digits">'+r.confirmed+'</strong></div><div class="val"><span>Дефицит</span><strong class="'+(r.deficit?'red':'green')+' digits">'+r.deficit+'</strong></div><button class="primary" data-action="readiness-go">Проверить</button></div></section>'+panel('Устройства',tableDevices(snap.devices.slice(0,12)))+panel('Активные инциденты',tableInc(active().slice(0,8)));
}
const isAdmin=()=>snap?.staff?.role==='admin';
function devices(){
 const ds=snap.devices.filter(d=>[d.id,d.label,d.room].join(' ').toLowerCase().includes(filter.toLowerCase()));
 return (isAdmin()?panel('Подключить реальное устройство','<div class="panel-body"><form id="register-form" class="form-row"><label>ID (латиница)<input name="id" value="'+e(registerData.id)+'" required maxlength="32" pattern="[A-Za-z0-9][A-Za-z0-9_\\-]*" placeholder="TEST-01"></label><label>Название<input name="label" required maxlength="60" placeholder="Тестовый ноутбук" value="'+e(registerData.label)+'"></label><label>Кабинет / кампус<input name="room" required maxlength="80" value="'+e(registerData.room)+'"></label><button type="button" data-action="submit-form" class="primary">Создать токен</button></form><p class="note">Токен показывается один раз. Запусти агент отдельно командой из инструкции. Симулированные устройства не получают реальных команд.</p></div>'):'')+panel('Все устройства','<div class="panel-body"><label>Поиск<input id="device-filter" placeholder="ID или кабинет" value="'+e(filter)+'"></label></div>'+tableDevices(ds,true));
}
function checkout(){
 const open=snap.loans.filter(l=>l.returned==null), closed=snap.loans.filter(l=>l.returned!=null);
 const candidates=snap.devices.filter(d=>!d.issued);
 const options=list=>list.map(d=>'<option value="'+e(d.id)+'">'+e(d.label||d.id)+' — '+e(states[d.state]||d.state||'')+'</option>').join('');
 const rows=(list,ret)=>'<div class="table-wrap"><table><thead><tr><th>Устройство</th><th>Код получателя</th><th>Получено</th><th>Возвращено</th>'+(ret?'<th>Действие</th>':'')+'</tr></thead><tbody>'+list.map(l=>'<tr><td class="device-id">'+e(l.device_id)+'</td><td>'+e(l.borrower)+'</td><td>'+dt(l.opened)+'</td><td>'+dt(l.returned)+'</td>'+(ret?'<td><button class="secondary btn-sm" data-action="quick-return" data-id="'+e(l.device_id)+'">Вернуть</button></td>':'')+'</tr>').join('')+'</tbody></table>'+(!list.length?'<div class="empty">Нет записей.</div>':'')+'</div>';
 return '<div class="split">'+panel('Выдать ноутбук','<div class="panel-body"><form id="checkout-form"><label>QR-код или ID устройства<input required name="device" list="issue-options" placeholder="LAP-01 или LABWATCH:LAP-01" value="'+e(checkoutData.device)+'"><datalist id="issue-options">'+options(candidates)+'</datalist></label><label style="margin-top:10px">Код ученика / тестовый код<input name="borrower" required maxlength="32" pattern="[A-Za-z0-9_\\-]+" title="Латинские буквы, цифры, дефис или подчёркивание" placeholder="U-001" value="'+e(checkoutData.borrower)+'"></label><label class="check-line"><input type="checkbox" name="manual_confirmed" '+(checkoutData.manual_confirmed?'checked':'')+'> Ноутбук фактически выдан после очной проверки, даже если его готовность не подтверждена</label><button type="button" data-action="submit-form" class="primary" style="margin-top:14px">Подтвердить выдачу</button></form><p class="note">Используйте код, а не ФИО. Можно ввести ID или сканировать QR сканером, который вводит текст.</p></div>')+panel('Вернуть ноутбук','<div class="panel-body"><form id="return-form"><label>QR-код или ID устройства<input name="device" list="return-options" required value="'+e(returnData.device)+'" placeholder="LAP-01"><datalist id="return-options">'+options(open.map(l=>({id:l.device_id,label:l.device_id,state:"issued"})))+'</datalist></label><button type="button" data-action="submit-form" class="primary" style="margin-top:14px">Подтвердить возврат</button></form><p class="note">Возврат закрывает выдачу; готовность оценивается по последней доступной свежей телеметрии.</p></div>')+'</div>'+panel('Активные выдачи',rows(open,true))+panel('История возвратов',rows(closed,false));
}
function tokenDialog(id,key){selectedIncident=null;detailExplanation=null;showDialog(dlgTop('Токен устройства')+'<p>ID: <b>'+e(id)+'</b>. Скопируйте ключ сейчас. Он не отображается повторно.</p><pre class="secret" id="token-code">'+e(key)+'</pre><button class="primary" data-action="copy-token">Скопировать токен</button><p class="note">На Windows распакуйте архив агента, запустите Install-LabWatch.cmd от имени администратора, укажите HTTPS-адрес <b>'+e(location.origin)+'</b>, ID и этот токен. Не вводите ключ сотрудника на учебном ПК.</p>')}
function readiness(){
 if(!rooms().includes(config.room))config.room=rooms()[0]||'';
 if(!rooms().length)return panel('Готовность к занятию','<p class="empty">Сначала зарегистрируйте хотя бы одно устройство в разделе «Устройства».</p>');
 let body='<div class="panel-body"><form id="readiness-form" class="form-row"><label>Кабинет<select name="room">'+roomOptions(config.room)+'</select></label><label>Требуется ноутбуков<input type="number" min="1" max="200" name="required" required value="'+config.required+'"></label><label>Минимальный заряд, %<input type="number" min="0" max="100" name="battery" required value="'+config.battery+'"></label><button type="button" data-action="submit-form" class="primary">Проверить</button></form><p class="note">Заряд 0% отключает дополнительную проверку заряда; базовый порог 30% для известных показателей остаётся. Данные не гарантируют исправность всех программ — это оценка по доступной телеметрии.</p></div>';
 if(readyResult){const r=readyResult;body+='<div class="panel-body"><div class="ready-row"><div class="val"><span>Требуется</span><strong>'+r.required+'</strong></div><div class="val"><span>Подтверждено</span><strong class="green">'+r.confirmed+'</strong></div><div class="val"><span>Дефицит</span><strong class="'+(r.deficit?'red':'green')+'">'+r.deficit+'</strong></div></div><p style="margin-top:15px"><b>Готовые:</b> '+e(r.ready.join(', ')||'Нет')+'</p><p class="muted small">Проверено '+dt(r.at)+'</p><h3 style="margin-top:16px">Почему остальные исключены</h3>'+(r.excluded.length?'<ul class="sub-list">'+r.excluded.map(x=>'<li><b>'+e(x.id)+'</b> — '+e(x.reason)+'</li>').join('')+'</ul>':'<p class="muted">Нет исключений.</p>')+'<h3 style="margin-top:16px">Кандидаты из других кабинетов</h3><p>'+e(r.other_room_candidates.join(', ')||'Нет')+'</p><p class="muted small">Это кандидаты для согласования переноса, а не автоматически зарезервированные устройства.</p></div>'}
 return panel('Требования к занятию',body);
}
function incidents(){let list=onlyOpen?active():snap.incidents;return panel('Инциденты',tableInc(list),'<button class="secondary btn-sm" data-action="toggle-inc">'+(onlyOpen?'Показать историю':'Только активные')+'</button>')}
function journal(){let names={registered:'Регистрация',incident_open:'Обнаружен инцидент',incident_resolved:'Инцидент закрыт',recovery_approved:'Исправление одобрено',recovery_started:'Исправление запущено',recovery_result:'Результат агента',recovery_timeout:'Тайм-аут',escalated:'Передано человеку',checkout:'Выдача',checkout_manual:'Ручная выдача',return:'Возврат',simulation:'Сценарий',staff_issued:'Ключ сотрудника выдан',staff_revoked:'Ключ сотрудника отозван',device_token_rotated:'Токен устройства сменён',power_suspending:'Переход ко сну',power_resumed:'Пробуждение',power_telemetry_restored:'Телеметрия восстановлена',demo_seeded:'Создан стенд'};return panel('Журнал действий','<div class="table-wrap"><table><thead><tr><th>Время</th><th>Источник</th><th>Событие</th><th>Устройство</th><th>Подробности</th></tr></thead><tbody>'+snap.audit.map(a=>'<tr><td>'+dt(a.at)+'</td><td>'+e(a.actor)+'</td><td>'+e(names[a.event]||a.event)+'</td><td>'+e(a.device_id||'—')+'</td><td>'+e(a.detail)+'</td></tr>').join('')+'</tbody></table>'+(!snap.audit.length?'<div class="empty">Журнал пуст.</div>':'')+'</div>')}
function sim(){
 if(!snap.demo)return panel('Режим тестирования','<div class="panel-body"><p>Симулятор отключён. Перезапустите сервер в демо-режиме.</p></div>');
 const modes=[['normal','Норма'],['offline','Потеря связи'],['sleep','Переход ко сну'],['wake','Пробуждение'],['load','Устойчивый высокий CPU'],['cache','Ошибка кеша агента'],['low_battery','Низкий заряд'],['low_disk','Мало места']];
 return panel('Управляемые сценарии','<div class="panel-body"><p>Изменения затрагивают только симулированные устройства. CPU-инцидент появится после трёх измерений; потеря связи — через 30 секунд. «Сон» показывает ожидаемую паузу, «Пробуждение» возобновляет измерения.</p><div class="sim-tools">'+snap.devices.filter(d=>d.kind==='sim').map(d=>'<div class="sim-row"><div class="device-id">'+e(d.id)+'</div>'+badge(d.state)+'<div class="actions"><select class="sim-mode" data-id="'+e(d.id)+'" aria-label="Сценарий '+e(d.id)+'">'+modes.map(([v,t])=>'<option value="'+v+'" '+((simData[d.id]||d.sim_mode)===v?'selected':'')+'>'+t+'</option>').join('')+'</select><button class="secondary btn-sm" data-action="sim-apply" data-id="'+e(d.id)+'">Применить</button></div></div>').join('')+'</div><p class="note">Для Recovery выберите ошибку кеша, откройте инцидент и одобрите исправление. Симулятор выполнит его к следующему циклу телеметрии.</p></div>');
}
function render(){
 if(!snap)return;
 if(page==='sim'&&(!isAdmin()||!snap.demo))page='overview';
 $('#nav').innerHTML=nav.filter(([key])=>key!=='sim'||(isAdmin()&&snap.demo)).map(([key,title,icon])=>'<button class="nav-button '+(page===key?'active':'')+'" data-action="nav" data-page="'+key+'">'+ico(icon)+e(title)+'</button>').join('');
 $('#page-title').textContent=nav.find(x=>x[0]===page)?.[1]||'Обзор';
 $('#subtitle').textContent=(isAdmin()?'Администратор':'Куратор')+' · '+snap.staff.id;
 $('#connection-text').textContent=snap.demo?'Локальный тест':'Реальные устройства';
 $('#ai-side').textContent=snap.ai_model?'ИИ: '+snap.ai_provider+' / '+snap.ai_model:'ИИ: отключён';
 $('#view').innerHTML=({overview,devices,checkout,readiness,incidents,journal,sim})[page]();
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
   if(!refreshed||force||canRefreshView()){render();refreshed=true}
   else if(selectedIncident!==null&&$('#dialog').open&&!busy)renderIncident();
   openShell()
  }catch(err){
   if(startedToken!==token)return;
   $('#connection-dot').classList.add('disconnected');$('#connection-text').textContent='Нет связи с сервером';if(force)notify(err.message,true)
  }
 })();
 loading=work;try{await work}finally{if(loading===work)loading=null}
}
function normalizeDevice(v){return String(v||'').trim().toUpperCase().replace(/^LABWATCH:/,'').trim()}
function formObj(form){const result=Object.fromEntries(new FormData(form));if(form.id==='checkout-form')result.manual_confirmed=!!form.elements.manual_confirmed.checked;return result}
async function actionWork(fn){if(busy)return;busy=true;clearError();try{await fn();await refresh(true)}catch(err){notify(err.message,true);if($('#dialog').open){const box=document.createElement('p');box.className='error-box';box.textContent=err.message;$('#dialog-content').append(box)}}finally{busy=false}}
$('#login-form').addEventListener('submit',async ev=>{
 ev.preventDefault();const button=ev.target.querySelector('button');if(button.disabled)return;button.disabled=true;
 token=$('#key').value.trim();const startedToken=token;$('#login-error').textContent='';
 try{const next=await json('/api/state');if(token!==startedToken)return;snap=next;lastActivity=Date.now();$('#key').value='';openShell();render();refreshed=true}
 catch(err){if(!token||token===startedToken){lock();$('#login-error').textContent=err.message}}
 finally{button.disabled=false}
});
$('#logout').addEventListener('click',()=>{hideDialog();lock()});
$('#dialog').addEventListener('close',()=>{if($('#dialog').open)return;selectedIncident=null;detailExplanation=null;$('#dialog-content').innerHTML=''});
document.addEventListener('input',ev=>{
 const t=ev.target;
 if(t.id==='device-filter'){filter=t.value;const pos=t.selectionStart;render();$('#device-filter')?.focus();$('#device-filter')?.setSelectionRange(pos,pos)}
 if(t.closest('#register-form'))registerData=formObj(t.closest('form'));
 if(t.closest('#checkout-form'))checkoutData=formObj(t.closest('form'));
 if(t.closest('#return-form'))returnData=formObj(t.closest('form'));
 if(t.closest('#readiness-form')){const v=formObj(t.closest('form'));config={room:v.room,required:Number(v.required)||1,battery:Number(v.battery)||0};readyResult=null}
});
document.addEventListener('change',ev=>{
 const t=ev.target;if(t.id==='overview-room'){config.room=t.value;render()}
 if(t.classList.contains('sim-mode'))simData[t.dataset.id]=t.value;
});
const workflowForms=new Set(['register-form','checkout-form','return-form','readiness-form']);
function submitWorkflow(f){
 if(!f||!workflowForms.has(f.id)||busy||!token||!f.reportValidity())return;
 const b=formObj(f);
 return actionWork(async()=>{
 if(f.id==='register-form'){
  const r=await json('/api/devices',{...b,id:b.id.trim().toUpperCase()});registerData={id:'',label:'',room:b.room};
  tokenDialog(r.id,r.token);
 }
 if(f.id==='checkout-form'){if(b.manual_confirmed&&!confirm('Подтвердить фактическую выдачу после очной проверки? Это не изменит состояние техники и не разрешит исправление на выданном устройстве.'))return;await json('/api/checkout',{device_id:normalizeDevice(b.device),borrower:b.borrower.trim(),manual_confirmed:b.manual_confirmed});checkoutData={device:'',borrower:'',manual_confirmed:false};notify('Выдача зарегистрирована')}
 if(f.id==='return-form'){await json('/api/return',{device_id:normalizeDevice(b.device)});returnData={device:''};notify('Возврат зарегистрирован')}
 if(f.id==='readiness-form'){config={room:b.room,required:Number(b.required),battery:Number(b.battery)};readyResult=await json('/api/readiness',config);notify('Готовность проверена')}
 })
}
// Explicit workflow buttons do not trigger document navigation. Capture any
// native submit (including accessibility tools) before performing API actions.
document.addEventListener('submit',ev=>{
 const f=ev.target;if(!workflowForms.has(f.id))return;
 ev.preventDefault();return submitWorkflow(f);
},true);
document.addEventListener('keydown',ev=>{
 if(ev.key!=='Enter'||ev.isComposing||!ev.target.matches?.('input:not([type=checkbox])'))return;
 const f=ev.target.closest('form');if(!f||!workflowForms.has(f.id))return;
 ev.preventDefault();return submitWorkflow(f);
},true);
document.addEventListener('click',ev=>{
 const t=ev.target.closest('[data-action]');if(!t)return;
 const a=t.dataset.action,id=t.dataset.id;
 if(a==='submit-form'){ev.preventDefault();return submitWorkflow(t.closest('form'))}
 if(a==='nav'){page=t.dataset.page;clearError();render();window.scrollTo(0,0);return}
 if(a==='close'){hideDialog();return}
 if(a==='toggle-inc'){onlyOpen=!onlyOpen;render();return}
 if(a==='incident'){selectedIncident=Number(id);detailExplanation=null;showDialog('');renderIncident();return}
 if(a==='device'){const d=snap.devices.find(x=>x.id===id);if(!d)return;showDialog(dlgTop(d.label)+'<p class="muted">'+e(d.id)+' • '+e(d.room)+' • '+(d.kind==='sim'?'Симуляция':'Реальный агент')+'</p><div class="detail-grid"><div>Состояние<br>'+deviceBadge(d)+'</div><div>CPU<br>'+metric(d.cpu)+'</div><div>RAM<br>'+metric(d.ram)+'</div><div>Диск<br>'+metric(d.disk)+'</div><div>Заряд<br>'+batteryMetric(d)+'</div><div>Последний замер<br>'+dt(d.last_seen)+'</div></div>'+(d.power_hint?'<p class="note">Последнее уведомление питания: '+dt(d.power_at)+'. Текущие показатели не подтверждены до нового замера.</p>':'')+'<button class="secondary" data-action="qr" data-id="'+e(id)+'">Получить QR-метку</button>'+(isAdmin()&&d.kind==='real'?' <button class="secondary" data-action="rotate-token" data-id="'+e(id)+'">Перевыпустить токен</button>':'')+(d.readiness_reason?'<p class="note">'+e(d.readiness_reason)+'</p>':''));return}
 if(a==='copy-token'){const key=$('#token-code')?.textContent;if(key)navigator.clipboard.writeText(key).then(()=>notify('Токен скопирован')).catch(()=>notify('Выделите токен и скопируйте вручную',true));return}
 if(a==='readiness-go'){page='readiness';render();if(config.room)actionWork(async()=>{readyResult=await json('/api/readiness',config)});return}
 actionWork(async()=>{
  if(a==='rotate-token'){if(!confirm('Старый токен немедленно перестанет работать. Вы уверены?'))return;const r=await json('/api/devices/'+encodeURIComponent(id)+'/rotate-token',{});tokenDialog(r.id,r.token)}
  if(a==='approve'){if(!confirm('Подтвердить пересоздание только собственного кеша LabWatch?'))return;await json('/api/incidents/'+id+'/approve',{});notify('Исправление согласовано. Ожидается агент.')}
  if(a==='escalate'){await json('/api/incidents/'+id+'/escalate',{});notify('Передано ответственному специалисту')}
  if(a==='explain'){detailExplanation={source:'Диагностика',text:'Анализ…'};renderIncident();try{detailExplanation=await json('/api/incidents/'+id+'/explain',{})}catch(err){detailExplanation={source:'Диагностика',text:'Не удалось получить объяснение: '+err.message}}renderIncident()}
  if(a==='sim-apply'){const mode=simData[id]||snap.devices.find(x=>x.id===id).sim_mode;await json('/api/sim',{device_id:id,mode});delete simData[id];notify('Сценарий применён')}
  if(a==='quick-return'){await json('/api/return',{device_id:id});notify('Возврат зарегистрирован')}
  if(a==='qr'){const r=await api('/api/label/'+encodeURIComponent(id));const blob=await r.blob();const url=URL.createObjectURL(blob);showDialog(dlgTop('QR-метка '+id)+'<p>Содержит только LABWATCH:'+e(id)+'. Распечатайте SVG и закрепите на ноутбуке.</p><img class="qr" alt="QR '+e(id)+'" src="'+url+'"><a class="link-button" href="'+url+'" download="'+e(id)+'.svg">Скачать SVG-метку</a>');setTimeout(()=>URL.revokeObjectURL(url),120000)}
 })
});
document.addEventListener('pointerdown',()=>{lastPointer=lastActivity=Date.now()},true);
document.addEventListener('keydown',()=>{lastActivity=Date.now()});
setInterval(()=>{if(!refreshed)return;if(token&&Date.now()-lastActivity>15*60*1000){lock();return}refresh(false)},3000);
