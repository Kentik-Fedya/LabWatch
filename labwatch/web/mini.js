'use strict';
(()=>{
 const root=document.createElement('div');
 root.id='companion';root.hidden=true;
 $('#shell').append(root);
 root.innerHTML='<button id="orb" aria-label="Мини-чат с Лучом" aria-controls="mini" aria-expanded="false">'+rayFace()+'</button>'+
 '<section hidden id="mini" aria-label="Быстрый чат"><header><span class="tiny-face">'+rayFace()+'</span><b>Луч</b><button id="expand-mini">Открыть чат</button><button aria-label="Закрыть" id="hide-mini">'+ico('close')+'</button></header>'+
 '<div class="pc-choice">'+ico('devices')+'<select aria-label="Выбор ПК" id="mini-device"></select></div><div id="mini-log" role="log" aria-live="polite"></div>'+
 '<form id="mini-form">'+attachLesson()+'<textarea rows="1" id="mini-text" required maxlength="3500" autocomplete="off" placeholder="Напишите Лучу…" aria-label="Вопрос"></textarea><button aria-label="Отправить" class="primary">'+ico('send')+'</button></form><small>Не вводите персональные данные.</small></section>';
 const box=$('#mini'),orb=$('#orb'),target=$('#mini-device'),log=$('#mini-log'),input=$('#mini-text');
 function toggle(open){
  box.hidden=!open;orb.setAttribute('aria-expanded',String(open));
  if(open){
   syncMini();
   const focusTarget=matchMedia('(pointer: fine)').matches?input:$('#hide-mini');
   focusTarget.focus({preventScroll:true})
  }else orb.focus({preventScroll:true})
 }
 window.resetMini=()=>{root.prepend(orb);box.hidden=root.hidden=true;log.replaceChildren();delete log.dataset.last;input.value='';target.replaceChildren();delete target.dataset.items;orb.setAttribute('aria-expanded','false')};
 window.syncMini=()=>{
  root.hidden=!isAdmin()||page==='assistant';
  const parent=(!root.hidden&&page==='overview'&&$('#hero-ray'))||root;
  if(orb.parentNode!==parent)parent.prepend(orb);
  if(root.hidden){box.hidden=true;orb.setAttribute('aria-expanded','false')}
  if(root.hidden||box.hidden)return;
  if(input.value!==desk.question){input.value=desk.question;growText(input)}
  target.hidden=!snap.devices.length&&!desk.device;
  const items='<option value="">Все ПК</option>'+snap.devices.map(d=>'<option>'+e(d.id)+'</option>').join('');
  if(target.dataset.items!==items){target.innerHTML=items;target.dataset.items=items}
  box.classList.toggle('thinking',desk.aiWait);
  target.value=desk.device;target.disabled=desk.aiWait;
  $('#mini-form button.primary').disabled=desk.aiWait;
  if(desk.device&&!snap.devices.some(d=>d.id===desk.device)){target.add(new Option('ПК недоступен',desk.device,true,true));delete target.dataset.items}
  const html=desk.history.slice(-8).map(m=>'<p class="mine">'+e(m.q)+'</p><p><b>'+e(m.ai?'Луч':m.source)+'</b><br>'+answerText(m.text)+(m.check?'<br>'+e(checkStatus(m.check)):'')+(m.batch?'<br>'+e(batchStatus(m.batch)):'')+(m.reason?'<br>'+e(m.reason):'')+'</p>'+planCard(m)).join('')+
   (desk.aiWait?'<p class="mine">'+e(desk.pending)+'</p><p>'+typingDots()+' Готовлю ответ</p>':'');
  const next=html+(desk.chatError?'<p role="alert">'+e(desk.chatError)+'</p>':'')||'<div class="mini-welcome"><span class="ray">'+rayFace()+'</span><b>Чем помочь?</b><p>'+e(desk.device?'Выбран '+desk.device:snap.devices.length?'Могу проверить один ноутбук или весь кабинет.':'Подскажу, как подключить первый ноутбук.')+'</p></div>';
  if(log.dataset.last!==next){log.innerHTML=next;log.dataset.last=next;log.scrollTop=log.querySelector('.mini-welcome')?0:log.scrollHeight}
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
