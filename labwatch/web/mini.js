'use strict';
(()=>{
 const root=document.createElement('div');
 root.id='companion';root.hidden=true;
 $('#shell').append(root);
 const face='<svg aria-hidden="true" viewBox="0 0 56 56"><g fill="currentColor">'+
 Array.from({length:28},(_,i)=>{
 const a=i/28*2*Math.PI,r=21+2*Math.sin(3*a);
 return '<circle cx="'+(28+r*Math.cos(a))+'" cy="'+(28+r*Math.sin(a))+'" r="'+(1.35+.65*Math.cos(a*2))+'"/>'
 }).join('')+'</g><g class="blink" fill="currentColor"><rect x="19" y="22" width="5" height="11" rx="3"/><rect x="32" y="22" width="5" height="11" rx="3"/></g></svg>';
 root.innerHTML='<button id="orb" aria-label="Мини-чат с Лучом" aria-controls="mini" aria-expanded="false">'+face+'</button>'+
 '<section hidden id="mini" aria-label="Быстрый чат"><header><b>Луч</b><button id="expand-mini">Открыть чат</button><button aria-label="Закрыть" id="hide-mini">×</button></header>'+
 '<select aria-label="Выбор ПК" id="mini-device"></select><div id="mini-log" role="log" aria-live="polite"></div>'+
 '<form id="mini-form"><input id="mini-text" required maxlength="3500" autocomplete="off" placeholder="Спросите Луча" aria-label="Вопрос"><button aria-label="Отправить" class="primary">'+ico('send')+'</button></form><small>Не вводите персональные данные.</small></section>';
 const box=$('#mini'),orb=$('#orb'),target=$('#mini-device'),log=$('#mini-log'),input=$('#mini-text');
 function toggle(open){
  box.hidden=!open;orb.setAttribute('aria-expanded',String(open));
  if(open){syncMini();input.focus()}else orb.focus()
 }
 window.resetMini=()=>{box.hidden=root.hidden=true;log.replaceChildren();delete log.dataset.last;input.value='';target.replaceChildren();delete target.dataset.items;orb.setAttribute('aria-expanded','false')};
 window.syncMini=()=>{
  root.hidden=!isAdmin();
  if(root.hidden||box.hidden)return;
  const items='<option value="">Все ПК</option>'+snap.devices.map(d=>'<option>'+e(d.id)+'</option>').join('');
  if(target.dataset.items!==items){target.innerHTML=items;target.dataset.items=items}
  target.value=desk.device;target.disabled=desk.aiWait;
  $('#mini-form button').disabled=desk.aiWait;
  if(desk.device&&!snap.devices.some(d=>d.id===desk.device)){target.add(new Option('ПК недоступен',desk.device,true,true));delete target.dataset.items}
  const html=desk.history.slice(-8).map(m=>'<p class="mine">'+e(m.q)+'</p><p><b>'+e(m.ai?'Луч · '+m.source:m.source)+'</b><br>'+answerText(m.text)+(m.check?'<br>'+e(checkStatus(m.check)):'')+(m.batch?'<br>'+e(batchStatus(m.batch)):'')+(m.reason?'<br>'+e(m.reason):'')+'</p>').join('')+
   (desk.aiWait?'<p class="mine">'+e(desk.pending)+'</p><p>Готовлю ответ…</p>':'');
  const next=html||'<p>'+(snap.ai_model?'Что проверить?':'Локальная диагностика')+'</p>';
  if(log.dataset.last!==next){log.innerHTML=next;log.dataset.last=next;log.scrollTop=log.scrollHeight}
 };
 orb.onclick=()=>toggle(box.hidden);
 $('#hide-mini').onclick=()=>toggle(false);
 $('#expand-mini').onclick=()=>{toggle(false);go('assistant')};
 target.onchange=()=>{newChat(target.value);syncMini();if(page==='assistant')render()};
 $('#mini-form').onsubmit=async ev=>{
  ev.preventDefault();const q=input.value.trim();if(!q||desk.aiWait)return;
  input.value='';desk.mode=snap.ai_model?'main':'local';await sendChat(q);syncMini()
 };
 document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!box.hidden&&!$('#dialog').open)toggle(false)});
})();
