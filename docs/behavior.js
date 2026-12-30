'use strict';
(()=>{
let record, step=0, subject='bird', joint=13;
const messages=[
  ["Connect the avatar", "Подключение аватара", "A new session starts. The virtual camera has yet to supply a verified frame.", "Начинается новая сессия. Кадр виртуальной камеры ещё не проверен."],
  ["Calibrate the camera", "Калибровка камеры", "The core uses a calibration frame to identify the order of the colour channels as blue, green, red (BGR).", "По калибровочному кадру ядро определяет порядок цветовых каналов BGR — синий, зелёный, красный."],
  ["Save an observation", "Сохранение наблюдения", "The test supplies a known object location. The core records it in last_seen. This step does not test image recognition.", "Стенд передаёт готовые сведения о положении объекта. Ядро сохраняет их в поле last_seen. Распознавание объектов на этом шаге не проверяется."],
  ["Verify the right turn", "Проверка поворота направо", "The scene marker changes from red to blue. The core uses this change to confirm the turn.", "Метка в виртуальной сцене меняет цвет с красного на синий. По этому изменению ядро подтверждает поворот."],
  ["Verify the return turn", "Проверка обратного поворота", "Turning left restores the red marker. The core has now confirmed both turns.", "После поворота налево метка снова становится красной. Оба поворота подтверждены."],
  ["Switch devices", "Смена устройства", "The new device starts a separate session. The earlier observation remains in the log, but the previous frame is no longer valid.", "Для другого устройства открывается новая сессия. Предыдущее наблюдение остаётся в журнале. Кадр из прошлой сессии больше не действует."],
  ["Reject the previous command", "Отклонение команды", "The test sends the same right turn directly. The new device has no access to the original virtual scene, so the core rejects the command.", "Стенд напрямую повторяет команду с шага 4. У нового устройства нет доступа к исходной виртуальной сцене. Ядро отклоняет команду."],
  ["Reconnect the avatar", "Повторное подключение аватара", "The stored location is still available. The new session requires a fresh camera frame.", "Запись о положении объекта сохранилась. Для новой сессии нужен новый кадр камеры."],
  ["Recheck the camera format", "Повторная проверка формата", "The core checks the saved BGR channel order against a new frame. The adapter reports revalidated.", "Ядро проверяет сохранённый порядок каналов BGR по новому кадру. Адаптер подтверждает формат и возвращает статус revalidated."]
];
function row(el,label,value) {
  const box=document.createElement('div'),em=document.createElement('em');
  em.textContent=value;box.append(label,em);el.append(box);
}
function command(){
  const item=record.events[step], msg=messages[step];
  const state=record.events.slice(0,step+1).reverse().find(e=>e.reply.body).reply;
  $('#commands').replaceChildren();
  record.events.forEach((e,i)=>{
    const b=document.createElement('button');
    b.textContent=(i+1)+' · '+e.command.slice(6);
    b.setAttribute('aria-pressed',String(i===step));
    b.onclick=()=>{step=i;command();$('#commands').children[i].focus({preventScroll:true})};
    $('#commands').append(b);
  });
  $('#phase').textContent=tr('STEP ','ШАГ ')+(step+1)+' / '+record.events.length;
  $('#reason').textContent=tr(msg[0],msg[1]);
  $('#explain').textContent=tr(msg[2],msg[3]);
  $('#wire').textContent='> '+item.command+'\n'+JSON.stringify(item.reply,null,2);
  $('#memory').replaceChildren();
  row($('#memory'),tr('Body · session','Тело · сессия'),state.body+' / '+state.session);
  row($('#memory'),tr('Last recorded location','Последнее положение объекта'),state.last_seen||'—');
  row($('#memory'),tr('Frame verified','Кадр проверен'),state.frame_verified?tr('yes','да'):tr('no','нет'));
  $('#back').disabled=step===0;
  $('#forth').textContent=step===8?tr('Replay ↻','К началу ↻'):tr('Next step →','Следующий шаг →');
  $('#compare').replaceChildren();
  for(const key of ['control','switch']){
    const run=record[key];
    row($('#compare'),key==='control'?tr('Same device','Без смены устройства'):tr('Device changed','Со сменой устройства'),
        run.turns.length+'/3 · '+run.stop+(run.remaining.length?' · '+tr('pending ','в очереди ')+run.remaining.join(' '):''));
  }
}
function draw(){
  if(!record)return;
  const canvas=$('#curve'),ctx=canvas.getContext('2d');
  const w=canvas.width=Math.round(canvas.clientWidth*2),h=canvas.height=Math.round(canvas.clientHeight*2);
  if(!w||!h)return;
  const series=record[subject==='wolf'?'wolf':'bird'].samples;
  const lines=[1,2].map(k=>series.map(sample=>Math.hypot(...sample[k][joint].map((x,i)=>x-sample[0][joint][i]))/10000));
  const high=Math.max(.0001,...lines.flat()), index=Number($('#scrub').value);
  const x=i=>100+(w-122)*i/40, y=v=>h-54-(h-90)*v/high;
  ctx.font='20px "JetBrains Mono", monospace';ctx.lineWidth=2;
  for(let i=0;i<=4;i++){
    const v=i*high/4;
    ctx.fillStyle='#ABBFDA';ctx.fillText(v.toFixed(4),4,y(v)+6);
    ctx.fillText((i/2).toFixed(1),x(i*10)-18,h-15);
    ctx.fillStyle='#222c41';ctx.fillRect(100,y(v),w-122,2);
  }
  ctx.fillStyle='#ABBFDA';ctx.fillRect(x(index),20,2,h-66);
  lines.forEach((points,k)=>{
    ctx.strokeStyle=k?'#36D9FF':'#BF8CFF';ctx.lineWidth=3;ctx.beginPath();
    points.forEach((v,i)=>ctx.lineTo(x(i),y(v)));ctx.stroke();
    ctx.fillStyle=ctx.strokeStyle;ctx.beginPath();ctx.arc(x(index),y(points[index]),7,0,Math.PI*2);ctx.fill();
  });
  const read=(index/20).toFixed(2)+tr(' s · error ',' с · ошибка ')+lines.map(a=>a[index].toFixed(5)).join(' → ');
  $('#reading').textContent=read;
  canvas.setAttribute('aria-label',read);
}
function motor(){
  const wolf=subject==='wolf',restored=subject==='returnBird',body=wolf?record.wolf:record.bird;
  document.querySelectorAll('[data-body]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.body===subject)));
  const errors=body.errors.slice();
  if(restored)errors[errors.length-1]=record.returnBird.error;
  $('#ratio').textContent=(errors[0]/errors.at(-1)).toFixed(1)+'×';
  $('#stages').replaceChildren();
  errors.forEach((e,i)=>row($('#stages'),(i*120)+tr(' training frames',' кадров обучения'),e.toFixed(7)));
  $('#restore').textContent=restored?
    tr('After training the wolf model, we reopened the database. The bird model retained the same coefficients, recorded poses and final error.','После обучения модели волка мы заново открыли базу. У модели птицы совпали коэффициенты, записанные позы и итоговая ошибка.') :
    tr('The largest reduction in error occurred in the first block. Later blocks did not always improve accuracy.','Сильнее всего ошибка снизилась после первого блока обучения. Последующие блоки не всегда повышали точность.');
  $('#joint').replaceChildren();
  body.roles.forEach((role,i)=>{
    if(i===0)return;
    const name=({7:tr('Wing','Крыло'),8:tr('Wing tip','Край крыла'),4:tr('Leg','Лапа'),5:tr('Shin','Голень'),6:tr('Foot','Стопа'),9:tr('Tail','Хвост')})[role]||tr('Segment','Звено');
    $('#joint').add(new Option(i+' · '+name,i,false,i===joint));
  });
  $('#weights').replaceChildren();
  for(const i of [0,1])row($('#weights'),i?tr('Inertia','Инерция'):tr('Response','Отклик'),
      [body.plans[0],body.plans.at(-1)].map(p=>p[joint][i].toFixed(4)).join(' → '));
  if(restored)row($('#weights'),tr('Saved training frames','Кадров обучения в памяти'),record.returnBird.frames);
  draw();
}
$('#back').onclick=()=>{step=Math.max(0,step-1);command()};
$('#forth').onclick=()=>{step=(step+1)%record.events.length;command()};
$('#joint').onchange=e=>{joint=Number(e.target.value);motor()};
$('#scrub').oninput=draw;
for(const b of document.querySelectorAll('[data-body]'))b.onclick=()=>{subject=b.dataset.body;joint=13;motor()};
document.addEventListener('languagechange',()=>{if(record){command();motor()}});
new ResizeObserver(draw).observe($('#curve'));
fetch('assets/behavior.json').then(r=>r.json()).then(data=>{
  record=data;$('#probe').hidden=false;command();motor();$('#labstatus').textContent='';
}).catch(()=>{$('#probe').hidden=true;$('#labstatus').textContent=tr('Replay unavailable. Download the trace below.','Запись недоступна. Ниже можно скачать измерения.')}).finally(()=>document.dispatchEvent(new Event('replayready')));
})();
