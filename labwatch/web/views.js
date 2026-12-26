'use strict';
const rayFace='<svg aria-hidden="true" viewBox="0 0 64 64" fill="none"><path fill="currentColor" d="M32 6C17 6 6 21 6 38c0 12 10 18 26 18s26-6 26-18C58 21 47 6 32 6Z"/><path d="M17 19Q22 10 34 10" stroke="white" stroke-opacity=".46" stroke-width="3" stroke-linecap="round"/><rect x="12" y="21" width="40" height="26" rx="13" fill="#082451"/><g class="blink" fill="#fff"><rect x="22" y="28" width="5.5" height="12" rx="3"/><rect x="36.5" y="28" width="5.5" height="12" rx="3"/></g><path d="M4 40C0 52 15 56 33 53S66 42 60 35" stroke="#baff38" stroke-width="3.2" stroke-linecap="round"/><circle cx="51" cy="12" r="5" fill="#baff38"/></svg>';
const uiIcons={
 close:'<path d="M6 6l12 12M18 6 6 18"/>',
 write:'<path d="M20 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h7M17 3l4 4-10 10-5 1 1-5z"/>',
 nodes:'<rect x="8" y="2" width="8" height="6" rx="2"/><path d="M12 8v5M5 16v-3h14v3"/><rect x="2" y="16" width="6" height="6" rx="2"/><rect x="16" y="16" width="6" height="6" rx="2"/>',
 brand:'<path d="M3 6.5 7.1 18 12 9.5 16.9 18 21 6.5" style="stroke-width:3.4"/><circle cx="12" cy="4" r="2.15" stroke="none" fill="#baff38"/>',
 overview:'<path d="M3 10 12 2l9 8v10a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1z"/>',
 devices:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M3 17h18l2 2a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1z"/>',
 checkout:'<path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10"/>',
 readiness:'<circle cx="12" cy="12" r="10"/><path d="m7.5 12 3 3 6-6"/>',
 incidents:'<path d="M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3zM12 9v4m0 4h.01"/>',
 journal:'<rect x="4" y="2.5" width="16" height="19" rx="2"/><path d="M8 8h8M8 12h8M8 16h4"/>',
 assistant:'<path d="M10 2c1 6 2 8 8 9-6 1-7 3-8 9-1-6-2-8-8-9 6-1 7-3 8-9ZM19 15l1 3 3 1-3 1-1 3-1-3-3-1 3-1z"/>',
 settings:'<circle cx="7" cy="7" r="3"/><path d="M2 7h2m6 0h12M2 17h12m6 0h2"/><circle cx="17" cy="17" r="3"/>',
 software:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/>',
 send:'<path d="M12 20V4m-7 7 7-7 7 7" style="stroke-width:2.5"/>',copy:'<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 5V3H4a1 1 0 0 0-1 1v12h2"/>',
 trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 14h12l1-14M10 10v6m4-6v6"/>',
 history:'<path d="M3 4v5h5M4 8a9 9 0 1 1-1 7M12 7v5l3 2"/>',
 assistantNew:'<path d="M5 18l-2 3 6-1h8a4 4 0 0 0 4-4V7a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v7q0 3 2 4zM7 10h10M7 14h6"/>',
 team:'<circle cx="9" cy="7" r="4"/><path d="M2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M16 3.5a4 4 0 0 1 0 7.5m2 3a5 5 0 0 1 4 5v2"/>',
 issued:'<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 12l3 3 6-6"/>',
 person:'<circle cx="12" cy="12" r="10"/><circle cx="12" cy="9" r="3"/><path d="M5 19q7-9 14 0"/>',
 plus:'<path d="M3 12h18M12 3v18"/>',right:'<path d="M3 12h18M12 3v18"/>',
 logout:'<path d="M6 5a9 9 0 1 0 12 0M12 2v10"/>',
 download:'<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h4"/>',
 battery:'<rect x="1" y="6" width="19" height="12" rx="2"/><path d="M23 10v4"/><rect x="4" y="9" width="11" height="6" rx=".7" fill="currentColor" stroke="none"/>'
};
function overview(){
 if(!rooms().includes(config.room))config.room=rooms()[0]||'';
 const r=localReadiness();
 const band=rooms().length?'<section class="readiness"><h2>Готовность <br>к занятию</h2><select id="overview-room" name="room" aria-label="Кабинет">'+roomOptions(config.room)+'</select><div class="ready-row">'+
 [['Требуется',config.required,''],['Готовы',r.confirmed,'green'],['Дефицит',r.deficit,r.deficit?'red':'green']].map(([label,n,cl])=>'<div class="val"><span>'+label+'</span><strong class="'+cl+'">'+n+'</strong></div>').join('')+
 '</div>'+btn('readiness-go','Проверить')+'</section>':
 '<section class="first-run">'+ico('devices')+'<div><h2>Подключите первый ноутбук</h2><p>'+(isAdmin()?'Введите ID и кабинет. Скачайте персональный файл для Windows и запустите его на учебном ПК.':'Попросите администратора подключить ноутбук. После первого замера здесь появятся показатели.')+'</p></div></section>';
 const loans=snap.loans.filter(l=>l.returned==null);
 const current=loans.length?panel('На руках · '+loans.length,'<div class="panel-body">'+loans.slice(0,6).map(l=>'<div class="account-row"><strong>'+e(l.device_id)+'</strong><span>'+e(l.borrower)+'</span><span>'+dt(l.opened)+' МСК</span></div>').join('')+'</div>','<button class="link-button" data-action="nav" data-page="checkout">Вся история</button>'):'';
 return stats()+pupilReports()+current+band+(snap.devices.length?panel('Устройства',tableDevices(snap.devices.slice(0,8)),btn('nav-devices','Все устройства','','link-button')):'')+
 (snap.devices.length?panel('Активные инциденты',tableInc(active().slice(0,8))):'')
}
function stats(){
 return '<div class="stats">'+[['devices','Устройств',snap.counts.total,'devices'],['readiness','Готовы',snap.counts.ready,'readiness'],['issued','Выданы',snap.counts.issued,'checkout'],['incidents','Инциденты',snap.counts.incidents,'incidents']].map(([icon,title,value,section])=>'<button type="button" class="stat" data-action="nav" data-page="'+section+'">'+ico(icon)+'<span><strong>'+value+'</strong>'+title+'</span></button>').join('')+'</div>'
}
function capacity(total,free){
 if(!total||free==null)return '';
 const size=n=>(n>0&&n<107374182.4?'&lt;0,1':(n/2**30).toLocaleString('ru-RU',{maximumFractionDigits:1}));
 return '<small class="capacity">Доступно '+size(free)+' из '+size(total)+' ГиБ</small>'
}
function tableDevices(list,actions=false){
 if(!list.length)return '<p class="empty">Устройств не найдено</p>';
 return '<div class="table-wrap"><table class="inventory"><thead><tr><th>Устройство</th><th>Кабинет</th><th>Состояние</th><th>CPU</th><th>ОЗУ</th><th>Диск</th><th>Заряд</th><th>Последний замер</th>'+(actions?'<th>Метка</th>':'')+'</tr></thead><tbody>'+list.map(d=>
 '<tr><td class="device-id">'+btn('device',ico('devices')+e(d.id),d.id,'link-button')+(d.label&&d.label!==d.id?'<small>'+e(d.label)+'</small>':'')+'</td><td>'+e(d.room)+'</td><td title="'+e(d.readiness_reason||'')+'">'+deviceBadge(d)+'</td><td>'+metric(d.cpu)+'</td><td>'+metric(d.ram)+capacity(d.ram_total,d.ram_available)+'</td><td>'+metric(d.disk)+capacity(d.disk_total,d.disk_free)+'</td><td>'+batteryMetric(d)+'</td><td>'+dt(d.last_seen)+'</td>'+(actions?'<td>'+btn('qr','QR',d.id,'flat btn-sm')+'</td>':'')+'</tr>').join('')+'</tbody></table></div>'
}
function devices(){
 const ds=snap.devices.filter(d=>[d.id,d.label,d.room].join(' ').toLowerCase().includes(filter.toLowerCase()));
 const form='<form id="register-form" class="form-row"><label>ID ноутбука<input name="device_code" value="'+e(registerData.device_code||'')+'" required maxlength="32" pattern="[A-Za-z0-9][A-Za-z0-9_\\-]*" placeholder="PC-01" title="Латиница, цифры, дефис или подчёркивание"></label>'+
 '<label>Название<input name="label" maxlength="60" placeholder="Необязательно" value="'+e(registerData.label)+'"></label>'+
 '<label>Кабинет или кампус<input name="room" required maxlength="80" value="'+e(registerData.room)+'"></label>'+
 btn('submit-form',snap.installer?'Подготовить файл':'Создать токен','','primary')+'</form>';
 const option=snap.installer?'<label class="check-line"><input form="register-form" type="checkbox" name="allow_repair" '+(registerData.allow_repair?'checked':'')+'>Восстановление кеша</label>'+repairInfo()+'':'';
 return (isAdmin()?panel('Подключить ноутбук','<div class="panel-body">'+form+option+'</div>'):'')+panel('Все устройства',tableDevices(ds,true),'<input aria-label="Поиск по устройствам" id="device-filter" placeholder="ID, название или кабинет" value="'+e(filter)+'">')
}
function repairInfo(){return '<details class="repair-info"><summary aria-label="Подробнее о восстановлении">Как это работает?</summary><p>Куратор подтверждает каждое восстановление. Агент меняет только кеш LabWatch.</p></details>'}
function agents(){
 if(!isAdmin())return '';
 const list=snap.devices.filter(d=>d.kind==='real');
 const attention=new Set(active().map(i=>i.device_id));
 const groups=[['all','Все',()=>true],['issues','С ошибками',d=>attention.has(d.id)],['quiet','Без связи',d=>!d.fresh&&!d.paused],['paused','На паузе',d=>d.paused]];
 const query=desk.agentQuery.trim().toLowerCase();
 const tests=groups.find(g=>g[0]===desk.agentGroup)[2];
 const ds=list.filter(d=>tests(d)&&[d.id,d.label,d.room].join(' ').toLowerCase().includes(query));
 const choices=groups.map(([key,label,match])=>'<button type="button" class="chip" data-action="agent-filter" data-id="'+key+'" aria-pressed="'+(desk.agentGroup===key)+'">'+label+' <span>'+list.filter(match).length+'</span></button>').join('');
 const rows=ds.map(d=>{
  const version=d.agent_version?'v'+e(d.agent_version):d.fresh?'Прежняя версия':d.connected?'Ожидает замер':d.pair_pending?'Ожидает установки':'Нет привязки';
  const info=d.checking?'Ждём ответ агента…':d.check_timeout?'Нет ответа на запрос':d.paused?(d.control_at?'Пауза подтверждена':'Ожидаем подтверждение'):d.checked_at?'Проверен · '+dt(d.checked_at):d.last_seen?'Замер · '+dt(d.last_seen):'';
  const problem=active().find(i=>i.device_id===d.id);
  return '<article class="agent-row"><div><strong>'+e(d.id)+'</strong> '+deviceBadge(d)+' · '+e(d.room)+'<p class="muted small">'+(d.id!==d.label?e(d.label)+' · ':'')+version+'</p></div>'+
   '<div><p class="small muted">'+e(info)+'</p>'+(problem?btn('incident',e(problem.title),problem.id,'link-button'):'')+'</div>'+
   '<div class="actions">'+(d.agent_version&&d.fresh&&!d.checking?btn('diagnose','Проверить сейчас',d.id,'flat btn-sm'):'')+
   (d.agent_version?btn(d.paused?'resume':'pause',d.paused?'Возобновить':'Пауза',d.id,'flat btn-sm'):'')+
   btn('device','Управление',d.id,'secondary btn-sm')+
   (d.connected||d.pair_pending?btn('detach','Отозвать доступ',d.id,'danger btn-sm'):btn('remove','Удалить из парка',d.id,'danger btn-sm'))+'</div></article>'
 }).join('');
 const search='<input id="agent-filter" aria-label="Поиск агентов" value="'+e(desk.agentQuery)+'" placeholder="ID, название или кабинет">';
 return panel('Агенты Windows','<div class="panel-body"><div class="chips">'+choices+'</div>'+
 (rows||'<p class="empty">'+(list.length?'По запросу ничего не найдено.':'Добавьте ноутбук. Установщик появится после ввода ID и кабинета.')+'</p>')+
 '</div>',search)
}
function summaryView(){
 const c=snap.counts;
 const values=[['Ноутбуков',c.total],['Готовы',c.ready],['Выданы',c.issued],['Проблемы',c.incidents]];
 const rooms=Object.entries(snap.rooms);
 const stats='<div class="stats">'+values.map(([label,count])=>'<div class="stat"><div><strong>'+count+'</strong>'+label+'</div></div>').join('')+'</div>';
 const grid=rooms.length?'<div class="table-wrap"><table class="inventory"><thead><tr><th>Кабинет</th><th>Всего</th><th>Готовы</th><th>Выданы</th></tr></thead><tbody>'+rooms.map(([room,d])=>'<tr><td>'+e(room)+'</td><td>'+d.total+'</td><td>'+d.ready+'</td><td>'+d.issued+'</td></tr>').join('')+'</tbody></table></div>':'<p class="empty">Ноутбуки пока не подключены.</p>';
 return stats+panel('По кабинетам',grid)+(snap.issues.length?panel('Требуют внимания','<div class="panel-body">'+snap.issues.map(i=>'<div class="account-row"><b>'+e(i.room)+' · '+e(i.device_id)+'</b>'+e(i.title)+'</div>').join('')+'</div>'):'')
}
