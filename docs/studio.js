'use strict';
const $=q=>document.querySelector(q);
const canvas=$('canvas'), ctx=canvas.getContext('2d');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let ru=new URLSearchParams(location.search).get('lang')==='ru', paused=reduced.matches;
let data, points=[], start=[], target=[], key='core', t0=0, angle=-.1, tilt=.18, drag, last=0, running=false;
const tr=(a,b)=>ru?b:a;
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
  angle=0;tilt=0;glancePhase=0;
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
// The manual portrait uses the same 3D points as the rendered animation.
// Eight bytes per point: little-endian XYZ, spectrum position and radiance.
function portraitRenderer(packed){
  const view=new DataView(Uint8Array.from(atob(packed),c=>c.charCodeAt(0)).buffer);
  const count=view.byteLength/8, points=new Float32Array(count*6);
  const ramp=spectrum.map(h=>h.slice(1).match(/../g).map(x=>parseInt(x,16)));
  for(let n=0,i=0;n<view.byteLength;n+=8,i+=6){
    const value=view.getUint8(n+6)*(ramp.length-1)/255,j=Math.min(ramp.length-2,Math.floor(value));
    const power=.81*(view.getUint8(n+7)/88)**2;
    for(let d=0;d<3;d++){
      points[i+d]=view.getInt16(n+2*d,true)/10000;
      points[i+d+3]=power*(ramp[j][d]+(ramp[j+1][d]-ramp[j][d])*(value-j));
    }
  }
  const image=document.createElement('canvas'),g=image.getContext('2d',{alpha:false});
  const size=image.width=image.height=520,buffer=g.createImageData(size,size);
  const zmap=new Float32Array(size*size),screen=new Float32Array(count*3);
  const pixels=new Float32Array(size*size*3);
  function add(i,j,weight){
    const idx=3*i;
    pixels[idx]+=weight*points[j+3];
    pixels[idx+1]+=weight*points[j+4];
    pixels[idx+2]+=weight*points[j+5];
  }
  return (ctx,w,h,c,s,u,v,mix)=>{
    zmap.fill(-2);pixels.fill(0);
    for(let j=0,k=0;j<points.length;j+=6,k+=3){
      const x=points[j]*c-points[j+2]*s,z=points[j]*s+points[j+2]*c;
      const y=points[j+1]*u-z*v,depth=points[j+1]*v+z*u,scale=size*.352/(1-.1*depth);
      const a=size/2+scale*x,b=size/2-scale*y,idx=(b|0)*size+(a|0);
      if(a<2||a>=size-2||b<2||b>=size-2){screen[k]=-1;continue}
      screen[k]=a;screen[k+1]=b;screen[k+2]=depth;
      zmap[idx]=Math.max(zmap[idx],depth);
    }
    for(let j=0,k=0;j<points.length;j+=6,k+=3){
      if(screen[k]<0)continue;
      const a=screen[k],b=screen[k+1],depth=screen[k+2],idx=(b|0)*size+(a|0);
      const front=Math.max(zmap[idx],zmap[idx-1],zmap[idx+1],zmap[idx-size],zmap[idx+size],
        zmap[idx-size-1],zmap[idx-size+1],zmap[idx+size-1],zmap[idx+size+1]);
      const lum=(1.03+.48*depth)*Math.exp(-1.83*Math.max(0,front-depth-.05));
      const dx=a-(a|0),dy=b-(b|0);
      add(idx,j,lum*(1-dx)*(1-dy));add(idx+1,j,lum*dx*(1-dy));
      add(idx+size,j,lum*(1-dx)*dy);add(idx+size+1,j,lum*dx*dy);
    }
    const buf=buffer.data;
    for(let i=0,k=0;i<buf.length;i+=4,k+=3){
      buf[i]=pixels[k];buf[i+1]=pixels[k+1];buf[i+2]=pixels[k+2];buf[i+3]=255;
    }
    g.putImageData(buffer,0,0);
    const d=Math.min(w,h),x=(w-d)/2,y=(h-d)/2;
    ctx.save();ctx.globalCompositeOperation='lighter';ctx.globalAlpha=mix;
    ctx.drawImage(image,x,y,d,d);
    if('filter' in ctx){
      ctx.globalAlpha=.425*mix;
      for(const size of [1.1,4,12]){
        ctx.filter='blur('+(size*d/520)+'px)';ctx.drawImage(image,x,y,d,d);
      }
    }
    ctx.restore();
  };
}
let paintPortrait,glancePhase=0;
function frame(now){
  running=false;
  if(!points.length||!visible||document.hidden||stage.classList.contains('playing'))return;
  if(key==='avatar'&&!paused&&!drag&&!start.length&&now-last<32){wake();return}
  const w=canvas.width,h=canvas.height;
  if(auto&&failed&&!paused&&now>=nextTime)select(order[(order.indexOf(key)+1)%order.length]);
  if(!paused&&!drag&&(!auto||failed)){
    if(auto)angle=.15*Math.sin((now-t0)*Math.PI*2/6400);
    else if(key==='avatar'){
      const phase=glancePhase+Math.min(50,now-last)*Math.PI/3200;
      angle+=.21*(Math.sin(phase)-Math.sin(glancePhase));glancePhase=phase;
    }else angle+=Math.min(50,now-last)*.00022;
  }
  last=now;
  const duration=auto?1920:820;
  const f=paused||!start.length?1:Math.min(1,Math.max(0,(now-t0)/duration));
  const q=f*f*(3-2*f);
  const mix=key==='avatar'&&data.portrait?Math.max(0,(q-.82)/.18):0;
  const yaw=currentYaw=previousYaw+(angle-previousYaw)*q;
  const c=Math.cos(yaw),s=Math.sin(yaw),u=Math.cos(tilt),v=Math.sin(tilt);
  ctx.clearRect(0,0,w,h);
  const scale=Math.min(w,h)*.000366;
  ctx.globalCompositeOperation='lighter';
  if(mix<.999)for(let i=0;i<points.length;i++){
    const p=points[i],a=start[i]||target[i],b=target[i];
    for(let j=0;j<3;j++)p[j]=a[j]+(b[j]-a[j])*q;
    const x=p[0]*c-p[2]*s,z=p[0]*s+p[2]*c;
    const y=p[1]*u-z*v,depth=p[1]*v+z*u;
    const k=scale/(1-.0001*depth),xx=w/2+k*x,yy=h/2-y*k;
    const r=(.00145+((i*73)%17)*.00008)*w;
    const tone=.414+.31*Math.sin(.00187*y+.0019*x+.00063*depth)+.127*Math.sin(.004*depth-.002*x);
    ctx.fillStyle=spectrum[Math.max(0,Math.min(8,Math.round(tone*8)))];
    ctx.globalAlpha=(1-mix)*Math.max(.15,Math.min(.98,.70+depth*.00058));
    ctx.fillRect(xx,yy,r,r);
    if(i%9===0){ctx.globalAlpha=.068*(1-mix);ctx.fillRect(xx-2*r,yy-2*r,5*r,5*r)}
  }
  ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
  if(mix>0){
    if(!paintPortrait)paintPortrait=portraitRenderer(data.portrait);
    paintPortrait(ctx,w,h,c,s,u,v,Math.min(1,mix));
    if(start.length&&q===1){points=target.map(p=>p.slice());start=[]}
  }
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
    loop.currentTime=order.indexOf(key)*6.4;
  }
  pauseLabel();cycleLabel();sync();
};
function pauseLabel(){$('#pause').textContent=paused?tr('Resume','Продолжить'):tr('Pause','Пауза')}
$('#pause').onclick=()=>{paused=!paused;pauseLabel();sync()};
reduced.onchange=()=>{paused=reduced.matches;if(paused)manual();pauseLabel();sync()};
function translate(){
  for(const b of document.querySelectorAll('[data-key]'))b.setAttribute('aria-label',tr(b.dataset.name,b.dataset.local));
  $('#forms').setAttribute('aria-label',tr('Particle models','Модели из частиц'));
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
Promise.all([fetch('assets/forms.json').then(r=>r.json()),fetch('assets/bodies.json?v=4').then(r=>r.json())]).then(([forms,bodies])=>{
  data={learning:forms.learning,...bodies};select('core');translate();sync();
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
