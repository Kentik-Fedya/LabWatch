'use strict';
let scanned=null, cameraSession=0;
function resetScan(){
 scanned=null;
 stopCamera();
}
function stopCamera(){
 cameraSession++;
 document.querySelector('#take-camera')?.srcObject?.getTracks().forEach(t=>t.stop());
}
function stickerCode(value){
 try{
  const u=new URL(value);
  return u.origin===location.origin && u.pathname==='/' && /^#take=[\w-]{24}$/.test(u.hash)?u.hash.slice(6):null;
 }catch{return null}
}
async function readSticker(value){
 scanned=null;
 const code=stickerCode(value);
 if(!code){notify('Нужна новая QR-метка LabWatch. Попросите её у куратора.',true);return}
 const epoch=generation;
 try{
  const info=await json('/api/student/scan',{code});
  if(epoch!==generation)return;
  scanned={...info,code};clearError();go('student')
 }catch(err){if(epoch===generation)notify(err.message,true)}
}
function openSticker(){
 if(snap?.staff.role!=='student'||!location.hash.startsWith('#take='))return;
 const value=location.href;
 history.replaceState(null,'',location.pathname);
 readSticker(value)
}
window.addEventListener('hashchange',openSticker);
document.addEventListener('visibilitychange',()=>{if(document.hidden&&$('#take-camera')){stopCamera();hideDialog()}});
async function scanCamera(){
 const serial=++cameraSession;
 showDialog(dlgTop('Сканирование QR')+'<video id="take-camera" autoplay muted playsinline></video><p id="camera-tip">Наведите камеру на наклейку ноутбука.</p>');
 const video=$('#take-camera');
 try{
  let reader;
  try{if((await BarcodeDetector.getSupportedFormats()).includes('qr_code'))reader=new BarcodeDetector({formats:['qr_code']})}catch{}
  if(!reader&&!window.jsQR)await new Promise((ok,fail)=>{
   const s=document.createElement('script');s.src='/static/jsQR.js';s.onload=ok;s.onerror=fail;document.head.append(s)
  });
  if(serial!==cameraSession||!video.isConnected)return;
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true});
  const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});
  if(serial!==cameraSession||!video.isConnected){stream.getTracks().forEach(t=>t.stop());return}
  video.srcObject=stream;await video.play();
  while(serial===cameraSession&&video.isConnected){
   let hit;
   if(reader)[hit]=await reader.detect(video);
   else if(video.videoWidth&&video.videoHeight){
    const scale=Math.min(1,800/Math.max(video.videoWidth,video.videoHeight));
    const w=canvas.width=Math.round(video.videoWidth*scale),h=canvas.height=Math.round(video.videoHeight*scale);
    ctx.drawImage(video,0,0,w,h);
    const qr=window.jsQR(ctx.getImageData(0,0,w,h).data,w,h,{inversionAttempts:'dontInvert'});
    if(qr)hit={rawValue:qr.data}
   }
   if(serial!==cameraSession)return;
   if(hit){stopCamera();hideDialog();await readSticker(hit.rawValue);return}
   await new Promise(resolve=>setTimeout(resolve,200))
  }
 }catch{
  if(serial===cameraSession){stopCamera();if($('#camera-tip'))$('#camera-tip').textContent='Камера недоступна. Разрешите доступ к камере в настройках браузера.'}
 }finally{video.srcObject?.getTracks().forEach(t=>t.stop())}
}
function student(){
 const loans=snap.loans;
 const canScan=window.navigator?.mediaDevices?.getUserMedia;
 const take=scanned?
  '<h2>'+e(scanned.device_id)+'</h2><p>Сверьте номер на корпусе.</p><div class="actions">'+btn('take','Взять ноутбук',scanned.code,'primary')+btn('forget','Отмена')+'</div>':
  '<h2>Взять ноутбук</h2>'+(canScan?btn('scan','Сканировать QR','','primary'):'<p>Откройте QR камерой телефона.</p>');
 return '<div class="learner">'+(loans.length?loans.map(l=>
  '<section class="panel panel-body"><div class="actions">'+badge('issued')+'<span>Получен '+dt(l.opened)+'</span></div><h2>'+e(l.device_id)+'</h2><p>Положите ноутбук на место и нажмите «Сдать».</p><div class="actions">'+
  btn('give-back','Сдать',l.id,'primary')+btn('problem','Сообщить о проблеме',l.id)+'</div></section>').join(''):
  '<section class="panel panel-body">'+ico('devices')+take+'</section>')+'</div>'
}
function pupilReports(){
 if(!snap.reports?.length)return '';
 return panel('Обращения учеников · '+snap.reports.length,'<div class="panel-body">'+snap.reports.map(r=>
  '<article class="pupil-note"><strong>'+e(r.device_id)+' · '+e(r.borrower)+'</strong> <span class="muted small">'+dt(r.created)+'</span><p>'+e(r.text)+'</p><div class="actions">'+
  btn('ask-device','Проверить ПК с ИИ',r.device_id)+btn('resolved','Закрыть обращение',r.id)+'</div></article>').join('')+'</div>')
}
document.addEventListener('submit',ev=>{
 const f=ev.target;

 if(f.id==='problem-form'){
  ev.preventDefault();
  const text=f.querySelector('textarea').value.trim();
  if(!text){modalInfo('Опишите проблему',true);return}
  actionWork(async()=>{
   await json('/api/student/problem',{loan_id:Number(f.dataset.id),text});
   hideDialog();notify('Куратор получил сообщение')
  })
 }
});
function lendingAction(a,id){
 if(a==='scan')scanCamera();
 else if(a==='forget'){scanned=null;render()}
 else if(a==='take')actionWork(async()=>{
  if(scanned?.code!==id)throw Error('Отсканируйте метку заново');
  const result=await json('/api/student/take',{code:id});
  scanned=null;notify('Вы взяли '+result.device_id)
 });
 else if(a==='give-back')actionWork(async()=>{
  await json('/api/student/return',{loan_id:Number(id)});
  scanned=null;notify('Ноутбук сдан')
 });
 else if(a==='problem')showDialog(dlgTop('Сообщить о проблеме')+'<form class="stack" id="problem-form" data-id="'+e(id)+'"><label>Что случилось?<textarea required rows="5" maxlength="800" placeholder="Например, не работает тачпад"></textarea></label><div id="modal-message" role="alert"></div><button class="primary">Отправить куратору</button></form>');
 else if(a==='resolved')actionWork(async()=>{
  if(confirm('Проблема устранена? Ноутбук снова можно будет взять после проверки готовности.')){
   await json('/api/reports/'+id+'/resolve',{});notify('Обращение закрыто')
  }
 });
 else return false;
 return true
}
