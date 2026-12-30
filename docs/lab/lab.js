'use strict';
(() => {
  const panel = $('#replay');
  const selector = $('#gripper');
  const headings = $('#lab-heading');
  const buttons = [...document.querySelectorAll('[data-trial]')];
  let simulation, trial = 'compression';

  // Three projections of the public fixture. Each ring stores rx, ry and z in mm.
  // Keep the projection and scale identical for all three objects.
  function svg(name, attributes, parent) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [k,v] of Object.entries(attributes)) node.setAttribute(k, v);
    parent.append(node);
    return node;
  }

  function drawSpecimens(samples) {
    const scene = $('#clouds');
    const labels = $('.sample-names');
    scene.replaceChildren();
    labels.replaceChildren();
    samples.forEach((s, i) => {
      const group = svg('g', {transform: 'translate(' + (90 + i*180) + ' 132)'}, scene);
      const project = ([rx,ry,z], j) => {
        const a = j*Math.PI/16, x = rx*Math.cos(a), y = ry*Math.sin(a);
        return [(1.52*(.82*x-.572*y)).toFixed(2), (1.52*(.19*x+.272*y-.943*z)).toFixed(2)];
      };
      const rings = s.rings_mm.map(ring => Array.from({length:32}, (_,j) => project(ring,j)));
      const path = points => 'M' + points.map(p => p.join(',')).join('L');
      const surface = svg('g',{stroke:'currentColor',fill:'none'},group);
      svg('ellipse',{cx:0,cy:3,rx:70,ry:22,opacity:.32,'stroke-dasharray':'2 4'},surface);
      for (let j=0; j<32; j+=2) {
        svg('path',{d:path(rings.map(r => r[j])),opacity:.16,'stroke-width':.85},surface);
      }
      rings.forEach((ring,n) => {
        svg('path',{d:path(ring)+'Z',opacity:n===12 ? .93 : .4,'stroke-width':n===12?1.4:.75},surface);
        // Group the dots into two paths so the figure remains light on mobile.
        for (const near of [false,true]) {
          const points = ring.filter((p,j) => (j<13 || j>28)===near);
          const d = points.map(p => 'M'+p.join(',')+'h.01').join('');
          svg('path',{d,opacity:near ? .98 : .44,'stroke-width':near?2.45:1.75,'stroke-linecap':'round'},surface);
        }
      });
      const label = document.createElement('span');
      labels.append(label);
    });
  }

  const number = (v, places) => v.toFixed(places).replace('.',tr('.',','));
  function update() {
    if (!simulation) return;
    const run = simulation.trials[trial], compression = trial === 'compression';
    const rows = run.readings_mm[selector.value];
    const verified = run.result.status === 'verified';
    const winner = run.result.choice;
    const units = tr(' mm',' мм');
    const names = document.querySelectorAll('.sample-names span');
    const heading = compression
      ? tr('Which sample compresses the least?', 'Какой образец сжимается меньше всего?')
      : tr('Which sample moves the least sideways?', 'Какой образец меньше всего смещается вбок?');
    headings.textContent = heading;
    for (const button of buttons) {
      button.setAttribute('aria-pressed',String(button.dataset.trial===trial));
    }
    $('#lab').classList.toggle('deferred',!verified);
    for (const [i,label] of names.entries()) {
      label.textContent = tr('Sample ', 'Образец ') + (i+1);
      label.classList.toggle('selected',i===winner);
      $('#clouds').children[i].classList.toggle('selected',i===winner);
    }
    $('#answer').textContent = verified
      ? tr('Sample 3 selected', 'Выбран образец № 3')
      : tr('Decision deferred', 'Решение отложено');
    $('#why').textContent = verified
      ? tr('Sample 3 compressed the least in all six checks. The gap between the two lowest values exceeded 0.030 mm for every gripper.',
           'Во всех шести проверках меньше всего сжался третий образец. У каждого захвата разница между двумя наименьшими значениями превысила 0,030 мм.')
      : tr('The difference between samples 2 and 3 was less than 0.0003 mm in every check. The decision rule requires a difference greater than 0.010 mm.',
           'Разница между образцами № 2 и № 3 во всех проверках меньше 0,0003 мм. Для выбора она должна превышать 0,010 мм.');
    $('#readings caption').textContent = heading + ' ' + selector.selectedOptions[0].textContent + units;
    const gaps = [];
    for (const [k, line] of [...$('#readings tbody').rows].entries()) {
      const sorted = rows.map(r => r[k]).sort((a,b) => a-b);
      gaps.push(sorted[1]-sorted[0]);
      rows.forEach((reading,i) => {
        const cell = line.cells[i+1];
        cell.classList.toggle('selected',i===winner);
        cell.textContent = number(reading[k],compression?4:5);
      });
    }
    const gap = Math.min(...gaps);
    const gapLabel = document.createElement('span');
    const separator = document.createElement('span');
    const marginLabel = document.createElement('span');
    gapLabel.textContent = tr('Smallest gap ', 'Мин. разница ') + number(gap,5) + units;
    separator.className = 'sep';
    separator.textContent = '  ·  ';
    marginLabel.textContent = tr('Required > ', 'Требуется > ') + number(run.margin_mm,3) + units;
    $('#gap').replaceChildren(gapLabel,separator,marginLabel);
  }

  buttons.forEach(b => b.addEventListener('click',() => {
    trial = b.dataset.trial;
    update();
  }));
  selector.addEventListener('change', update);
  document.addEventListener('languagechange', update);

  fetch('lab/alpha3.json').then(response => {
    if (!response.ok) throw Error('Replay unavailable');
    return response.json();
  }).then(record => {
    if (record.version !== '2.1.0-alpha.3' ||
        record.trials.compression.result.choice !== 2 ||
        record.trials.shift.result.reason !== 'uncertain') throw Error('Unexpected replay');
    drawSpecimens(record.samples);
    simulation = record;
    update();
    $('#criteria').hidden = panel.hidden = false;
    $('#replay-fallback').hidden = true;
  }).catch(() => {
    simulation = null;
    $('#replay-fallback').hidden = false;
  }).finally(() => document.dispatchEvent(new Event('replayready')));

  // Preserve the plain commands for selection, including in browsers without Clipboard API.
  if (navigator.clipboard?.writeText) {
    for (const block of document.querySelectorAll('.runbox pre')) {
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'copy-command';
      const code = block.querySelector('code').textContent;
      const label = () => {
        copy.textContent = tr('Copy','Копировать');
        copy.setAttribute('aria-label',tr('Copy command ','Скопировать команду ')+code);
      };
      label();
      const feedback = document.createElement('span');
      feedback.className = 'sr-only';
      feedback.setAttribute('role','status');
      let reset;
      copy.addEventListener('click', async () => {
        clearTimeout(reset);
        try {
          await navigator.clipboard.writeText(code);
          copy.textContent = feedback.textContent = tr('Copied','Скопировано');
        } catch {
          const range = document.createRange();
          range.selectNodeContents(block.querySelector('code'));
          const selection = getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
          copy.textContent = feedback.textContent = tr('Selected','Выделено');
        }
        reset = setTimeout(() => { label(); feedback.textContent = ''; },2000);
      });
      document.addEventListener('languagechange',label);
      const group = document.createElement('div');
      group.className = 'snippet';
      block.before(group);
      group.append(block,copy,feedback);
    }
  }
})();
