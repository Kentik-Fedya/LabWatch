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
 '<section hidden id="mini" aria-label="Быстрый чат"><header><span class="tiny-face">'+face+'</span><b>Луч</b><button id="expand-mini">Открыть чат</button><button aria-label="Закрыть" id="hide-mini">'+ico('close')+'</button></header>'+
 '<select aria-label="Выбор ПК" id="mini-device"></select><div id="mini-log" role="log" aria-live="polite"></div>'+
 '<form id="mini-form"><textarea rows="1" id="mini-text" required maxlength="3500" autocomplete="off" placeholder="Напишите Лучу…" aria-label="Вопрос"></textarea><button aria-label="Отправить" class="primary">'+ico('send')+'</button></form><small>Не вводите персональные данные.</small></section>';
 const box=$('#mini'),orb=$('#orb'),target=$('#mini-device'),log=$('#mini-log'),input=$('#mini-text');
 function toggle(open){
  box.hidden=!open;orb.setAttribute('aria-expanded',String(open));
  if(open){syncMini();input.focus()}else orb.focus()
 }
 window.resetMini=()=>{box.hidden=root.hidden=true;log.replaceChildren();delete log.dataset.last;input.value='';target.replaceChildren();delete target.dataset.items;orb.setAttribute('aria-expanded','false')};
 window.syncMini=()=>{
  root.hidden=!isAdmin()||page==='assistant';
  if(root.hidden){box.hidden=true;orb.setAttribute('aria-expanded','false')}
  if(root.hidden||box.hidden)return;
  if(input.value!==desk.question){input.value=desk.question;growText(input)}
  target.hidden=!snap.devices.length&&!desk.device;
  const items='<option value="">Все ПК</option>'+snap.devices.map(d=>'<option>'+e(d.id)+'</option>').join('');
  if(target.dataset.items!==items){target.innerHTML=items;target.dataset.items=items}
  target.value=desk.device;target.disabled=desk.aiWait;
  $('#mini-form button').disabled=desk.aiWait;
  if(desk.device&&!snap.devices.some(d=>d.id===desk.device)){target.add(new Option('ПК недоступен',desk.device,true,true));delete target.dataset.items}
  const html=desk.history.slice(-8).map(m=>'<p class="mine">'+e(m.q)+'</p><p><b>'+e(m.ai?'Луч':m.source)+'</b><br>'+answerText(m.text)+(m.check?'<br>'+e(checkStatus(m.check)):'')+(m.batch?'<br>'+e(batchStatus(m.batch)):'')+(m.reason?'<br>'+e(m.reason):'')+'</p>').join('')+
   (desk.aiWait?'<p class="mine">'+e(desk.pending)+'</p><p>'+typingDots()+' Готовлю ответ</p>':'');
  const next=html+(desk.chatError?'<p role="alert">'+e(desk.chatError)+'</p>':'')||'<div class="mini-welcome"><b>Чем помочь?</b><p>'+e(desk.device?'Выбран '+desk.device:snap.devices.length?'Спросите о готовности ноутбуков или выберите один ПК.':'Можно спросить, как подключить первый ноутбук.')+'</p></div>';
  if(log.dataset.last!==next){log.innerHTML=next;log.dataset.last=next;log.scrollTop=log.scrollHeight}
 };
 orb.onclick=()=>toggle(box.hidden);
 $('#hide-mini').onclick=()=>toggle(false);
 $('#expand-mini').onclick=()=>{toggle(false);go('assistant')};
 target.onchange=()=>{const draft=desk.question;newChat(target.value);desk.question=draft;syncMini();if(page==='assistant')render()};
 input.oninput=()=>{desk.question=input.value;growText(input)};
 input.onkeydown=ev=>{if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();$('#mini-form').requestSubmit()}};
 $('#mini-form').onsubmit=async ev=>{
  ev.preventDefault();const q=input.value.trim();if(!q||desk.aiWait)return;
  input.value='';growText(input);desk.mode=snap.ai_model?'main':'local';await sendChat(q);syncMini();if(!box.hidden)input.focus()
 };
 document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!box.hidden&&!$('#dialog').open)toggle(false)});
})();
