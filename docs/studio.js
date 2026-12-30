'use strict';
const $=q=>document.querySelector(q);
const canvas=$('canvas'), ctx=canvas.getContext('2d');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let ru=new URLSearchParams(location.search).get('lang')==='ru', paused=reduced.matches;
let data, points=[], start=[], target=[], key='core', t0=0, angle=-.1, tilt=.18, drag, last=0, running=false;
const tr=(a,b)=>ru?b:a;
function mark(){
  const m=document.createElement('canvas'), g=m.getContext('2d');
  m.width=m.height=256;
  g.drawImage($('#wordmark'),0,101,256,54);
  const bytes=g.getImageData(0,0,256,256).data, pool=[];
  for(let i=0;i<65536;i++) if(bytes[4*i+3]>128) pool.push(i);
  if(!pool.length) throw Error('mark');
  return Array.from({length:8192},(_,i)=>{
    const p=pool[i*1999%pool.length];
    return [(p%256-128)*11.5,(128-(p>>8))*11.5,((i*137)%110)-55];
  });
}
const order=['core','dog','arm','robot','avatar'];
const loop=$('#motion-loop'), stage=$('.stage');
const spectrum=['#33facb','#15dcf6','#0ea8fa','#1b50fe','#5949fc','#9d4fff','#e858d1','#ff726a','#ffc352'];
let auto=!paused, visible=false, failed=false, previousYaw=0, currentYaw=0;
let nextTime=0, frameId=null;
function cycleLabel(){
  $('#cycle').setAttribute('aria-pressed',String(auto));
}
function highlight(k){
  key=k;
  for(const b of document.querySelectorAll('[data-key]')){
    b.setAttribute('aria-pressed',String(b.dataset.key===key));
  }
}
function select(k,instant=false){
  if(!data)return;
  previousYaw=currentYaw;
  highlight(k);
  start=instant||paused?[]:points.map(p=>p.slice());
  target=data[key];t0=performance.now();
  nextTime=t0+(start.length?6400:4480);
  if(!start.length)points=target.map(p=>p.slice());
  angle=0;tilt=order.includes(k)||key==='mark'?0:.16;
  wake();
}
// The reel and the rotatable samples use the same five starting poses.
function followLoop(){
  const k=order[Math.floor(loop.currentTime/6.4)%order.length];
  if(key!==k)highlight(k);
  if(loop.requestVideoFrameCallback && !loop.paused){
    frameId=loop.requestVideoFrameCallback(followLoop);
  }
}
function showLoop(){
  if(!auto||failed||!data||!visible||document.hidden||paused)return;
  stage.classList.add('playing');
  ctx.clearRect(0,0,canvas.width,canvas.height);
  if(frameId===null)followLoop();
}
function stopLoop(){
  if(frameId!==null)loop.cancelVideoFrameCallback(frameId);
  frameId=null;
  loop.pause();
}
function manual(){
  auto=false;
  stopLoop();
  if(stage.classList.contains('playing')){
    stage.classList.remove('playing');
    select(key,true);
  }
  cycleLabel();
}
function fallback(){
  if(!auto||!data)return;
  failed=true;
  stopLoop();
  stage.classList.remove('playing');
  select(key,true);
}
function sync(){
  if(!data)return;
  if(!visible||document.hidden||paused||!auto||failed){
    stopLoop();
    wake();
  }else{
    loop.play().catch(e=>{if(e.name!=='AbortError')fallback()});
  }
}
loop.addEventListener('playing',showLoop);
if(!loop.requestVideoFrameCallback)loop.addEventListener('timeupdate',()=>{
  if(auto&&!failed&&!loop.paused)followLoop();
});
document.addEventListener('visibilitychange',sync);
function frame(now){
  running=false;
  if(!points.length||!visible||document.hidden||stage.classList.contains('playing'))return;
  const w=canvas.width,h=canvas.height;
  if(auto&&failed&&!paused&&now>=nextTime)select(order[(order.indexOf(key)+1)%order.length]);
  if(!paused&&!drag&&(!auto||failed)){
    angle=auto ? .15*Math.sin((now-t0)*Math.PI*2/6400):angle+Math.min(50,now-last)*.00022;
  }
  last=now;
  const home=order.includes(key)||key==='mark'?0:-.34;
  const duration=auto?1920:820;
  const f=paused||!start.length?1:Math.min(1,Math.max(0,(now-t0)/duration));
  const q=f*f*(3-2*f);
  const yaw=currentYaw=previousYaw+(home+angle-previousYaw)*q;
  const c=Math.cos(yaw),s=Math.sin(yaw),u=Math.cos(tilt),v=Math.sin(tilt);
  ctx.clearRect(0,0,w,h);
  const scale=Math.min(w,h)*.000366;
  ctx.globalCompositeOperation='lighter';
  for(let i=0;i<points.length;i++){
    const p=points[i],a=start[i]||target[i],b=target[i];
    for(let j=0;j<3;j++)p[j]=a[j]+(b[j]-a[j])*q;
    const x=p[0]*c-p[2]*s,z=p[0]*s+p[2]*c;
    const y=p[1]*u-z*v,depth=p[1]*v+z*u;
    const k=scale/(1-.0001*depth),xx=w/2+k*x,yy=h/2-y*k;
    const r=(.00145+((i*73)%17)*.00008)*w;
    const tone=.414+.31*Math.sin(.00187*y+.0019*x+.00063*depth)+.127*Math.sin(.004*depth-.002*x);
    ctx.fillStyle=spectrum[Math.max(0,Math.min(8,Math.round(tone*8)))];
    ctx.globalAlpha=Math.max(.15,Math.min(.98,.70+depth*.00058));
    ctx.fillRect(xx,yy,r,r);
    if(i%9===0){ctx.globalAlpha=.068;ctx.fillRect(xx-2*r,yy-2*r,5*r,5*r)}
  }
  ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
  if(!paused&&!drag&&(!auto||failed))wake();
}
function wake(){if(!running&&visible&&!document.hidden){running=true;requestAnimationFrame(frame)}}
new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;sync()}).observe(canvas);
new ResizeObserver(()=>{
  canvas.width=Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2));
  canvas.height=Math.round(canvas.clientHeight*Math.min(devicePixelRatio,2));wake();
}).observe(canvas);
canvas.onpointerdown=e=>{manual();drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)};
canvas.onpointermove=e=>{if(drag){angle+=(e.clientX-drag[0])*.012;tilt+=(e.clientY-drag[1])*.012;drag=[e.clientX,e.clientY];wake()}};
canvas.onlostpointercapture=()=>{drag=null;wake()};
canvas.onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(e.key))return;
  e.preventDefault();manual();angle+=(Number(e.key==='ArrowRight')-Number(e.key==='ArrowLeft'))*.2;
  tilt+=(Number(e.key==='ArrowDown')-Number(e.key==='ArrowUp'))*.2;wake();
};
for(const b of document.querySelectorAll('[data-key]'))b.onclick=()=>{manual();select(b.dataset.key)};
$('#cycle').onclick=()=>{
  if(auto)manual();
  else{
    paused=false;auto=true;
    if(!order.includes(key))select('core',true);
    loop.currentTime=order.indexOf(key)*6.4;
  }
  pauseLabel();cycleLabel();sync();
};
function pauseLabel(){$('#pause').textContent=paused?tr('Resume','Продолжить'):tr('Pause','Пауза')}
$('#pause').onclick=()=>{paused=!paused;pauseLabel();sync()};
reduced.onchange=()=>{paused=reduced.matches;if(paused)manual();pauseLabel();sync()};
function translate(){
  for(const b of document.querySelectorAll('[data-key]'))b.setAttribute('aria-label',tr(b.dataset.name,b.dataset.local));
  document.documentElement.lang=ru?'ru':'en';
  const link=document.getElementById('crypto-link');
  if(link)link.href=(location.protocol==='file:'?'crypto/index.html':'crypto/')+(ru?'?lang=ru':'');
  document.title=tr('BOGOM OS — One core. Many bodies.','BOGOM OS — Одно ядро. Разные тела.');
  $('#lang').setAttribute('aria-label',ru?'English':'Русский');
  $('#lang').textContent=ru?'EN':'RU';
  for(const el of document.querySelectorAll('[data-ru]')){
    el.dataset.en??=el.textContent;el.textContent=ru?el.dataset.ru:el.dataset.en;
  }
  canvas.setAttribute('aria-label',tr('3D model. Drag or use arrow keys to rotate.','3D-модель. Вращайте пальцем, мышью или стрелками.'));
  $('#modules').replaceChildren();
  for(const [en,r,names] of [
    ['Runtime','Среда выполнения','CORE CONNECTORS PACKAGES'],
    ['Learning and memory','Обучение и память','ADAPT INTELLIGENCE MEMORY'],
    ['Virtual body','Виртуальное тело','APP MOTION'],
    ['Perception','Восприятие','VISION VOICE TOUCH'],
    ['Language and actions','Язык и действия','TEXT LOGIC SKILLS']]){
    const row=document.createElement('div'),label=document.createElement('span');
    row.className='row';label.textContent=tr(en,r);row.append(label);
    for(const n of names.split(' ')){
      const a=document.createElement('a');a.textContent=n;
      a.href='https://github.com/BogomSPB/BOGOM-OS/tree/main/BOGOM-'+n;
      row.append(a);
    }
    $('#modules').append(row);
  }
  pauseLabel();cycleLabel();document.dispatchEvent(new Event('languagechange'));
  if(data){
    $('#scores').replaceChildren();
    for(const [n,hits] of data.learning.samples){
      const bar=document.createElement('div');
      bar.style.setProperty('--score',100*hits/n+'%');
      bar.textContent=hits+' / '+n+tr(' correct predictions',' верных прогнозов');
      $('#scores').append(bar);
    }
  }
}
$('#lang').onclick=()=>{
  ru=!ru;
  translate();
  const url=new URL(location.href);
  if(ru)url.searchParams.set('lang','ru');
  else url.searchParams.delete('lang');
  history.replaceState(null,'',url);
};
translate();

// The replays and local fonts can finish in any order, changing the position
// of deep links. Stop following the destination once a visitor takes control.
const targetId = location.hash.slice(1);
if (['lab','start','experiment','motion','system','collaborate','support'].includes(targetId)) {
  const anchor = document.getElementById(targetId);
  const controller = new AbortController();
  const options = {signal: controller.signal, passive: true};
  const stop = () => controller.abort();
  for (const name of ['keydown','pointerdown','wheel','touchstart','hashchange']) {
    window.addEventListener(name, stop, options);
  }
  const realign = () => {
    if (!controller.signal.aborted && anchor) anchor.scrollIntoView({block:'start'});
  };
  document.addEventListener('replayready',realign,options);
  document.fonts.ready.then(realign);
  window.addEventListener('load',realign,options);
  setTimeout(stop, 8000);
}
Promise.all([fetch('assets/forms.json').then(r=>r.json()),$('#wordmark').decode(),fetch('assets/bodies.json?v=3').then(r=>r.json())]).then(([forms,_,bodies])=>{
  data={...forms,...bodies};data.mark=mark();select('core');translate();sync();
}).catch(()=>{$('#forms').hidden=true;$('.tool').hidden=true;canvas.style.background='center / contain no-repeat url(assets/poster.png?v=3)'}).finally(()=>document.dispatchEvent(new Event('replayready')));

const copyEmail=$('#copy-email');
if(navigator.clipboard?.writeText){
  copyEmail.hidden=false;
  let labelTimer;
  copyEmail.onclick=async()=>{
    clearTimeout(labelTimer);
    try {
      await navigator.clipboard.writeText($('#support-email').pathname);
      copyEmail.textContent=tr('Copied','Скопировано');
    } catch {
      copyEmail.textContent=tr('Copy the address manually','Скопируйте адрес вручную');
    }
    labelTimer=setTimeout(()=>{copyEmail.textContent=tr('Copy email','Скопировать email')},2500);
  };
}
