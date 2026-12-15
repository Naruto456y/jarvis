/* ============================================================
   РЕАКТОР ДЖАРВИСА: картинка, цвета и анимации по состояниям.
   Общий для окна Джарвиса (index.html) и редактора (reactor_editor.html).
   Свои цвета — reactor_config.js (window.REACTOR_CONFIG), его делает редактор.
   ============================================================ */
const REACTOR_STATES = ['IDLE', 'WAKE', 'LISTENING', 'THINKING', 'SPEAKING', 'ERROR'];
const REACTOR_LABELS = { IDLE: 'ЖДУ', WAKE: 'СЛЫШУ', LISTENING: 'СЛУШАЮ',
  THINKING: 'ДУМАЮ', SPEAKING: 'ГОВОРЮ', ERROR: 'ОШИБКА' };
const REACTOR_FX = { ripple: 'Волны', orbit: 'Орбиты', eq: 'Эквалайзер', radar: 'Радар',
  sparks: 'Искры', breathe: 'Дыхание', flicker: 'Мерцание' };

// main — кольца и шестерня, accent — блики и точки, core — ядро, glow — свечение вокруг;
// spin — оборот шестерни, с; pulse — удар ядра, с; pulseScale — насколько ядро раздувается
const REACTOR_DEFAULT = {
  dark: '#141a33',
  fade: 0.7,                   // с: переход между состояниями (цвета, эффекты, скорости)
  states: {
    IDLE:      { main: '#4361ee', accent: '#7cc8ff', core: '#e6ecff', glow: '#4361ee',
                 glowSize: 24, spin: 22, pulse: 1.8, pulseScale: 1.06, fx: [] },
    WAKE:      { main: '#FFFFFF', accent: '#CFFFFF', core: '#FFFFFF', glow: '#FFFFFF',
                 glowSize: 44, spin: 10, pulse: 0.8, pulseScale: 1.12, fx: ['ripple', 'breathe'] },
    LISTENING: { main: '#00FFAA', accent: '#9CFFD8', core: '#E6FFF5', glow: '#00FFAA',
                 glowSize: 40, spin: 12, pulse: 0.9, pulseScale: 1.1, fx: ['ripple', 'breathe'] },
    THINKING:  { main: '#a78bfa', accent: '#d4c4ff', core: '#f1ebff', glow: '#a78bfa',
                 glowSize: 36, spin: 5, pulse: 1.2, pulseScale: 1.05, fx: ['radar', 'orbit'] },
    SPEAKING:  { main: '#e6ecff', accent: '#9fb2ff', core: '#ffffff', glow: '#4361ee',
                 glowSize: 40, spin: 14, pulse: 0.5, pulseScale: 1.08, fx: ['eq'] },
    ERROR:     { main: '#FF3355', accent: '#FF8FA2', core: '#FFE0E6', glow: '#FF3355',
                 glowSize: 40, spin: 30, pulse: 1.4, pulseScale: 1.04, fx: ['flicker'] }
  }
};

function reactorConfig(override) {
  const user = override || window.REACTOR_CONFIG || {};
  const cfg = { dark: user.dark || REACTOR_DEFAULT.dark,
                fade: user.fade != null ? user.fade : REACTOR_DEFAULT.fade, states: {} };
  REACTOR_STATES.forEach(s => {
    cfg.states[s] = Object.assign({}, REACTOR_DEFAULT.states[s], (user.states || {})[s] || {});
    cfg.states[s].fx = (cfg.states[s].fx || []).slice();
  });
  return cfg;
}

const _HEX = Array.from({ length: 8 }, (_, i) => {
  const a = i * Math.PI / 4;
  return [200 + 160 * Math.sin(a), 200 - 160 * Math.cos(a)];
});

// Реактор собран из слоёв: каждое вращающееся / пульсирующее кольцо — свой <svg>.
// Раньше всё было одной картинкой, и поворот любой детали заставлял каждый кадр заново
// рисовать все 13 размытий и тень (~1,5 ядра CPU, и даже 60 кадров не выходило).
// Теперь слой рисуется один раз, а крутит, масштабирует и гасит его видеокарта.
// Порядок слоёв = порядок деталей в прежнем едином SVG, картинка та же.
const _HEX_PHASE = [0.3, 0, 0.6, 0, 0.3, 0.6, 0.3, 0];   // задержки мигания шестигранников (как раньше)

// анимируем <div>, а не сам <svg>: анимации SVG-элементов Chromium видеокарте не отдаёт
function _layer(cls, inner) {
  return `<div class="r-layer ${cls}"><svg viewBox="0 0 400 400">${inner}</svg></div>`;
}

// дуга с затухающим хвостом (голова — в конце, по часовой); рисуется один раз, крутит слой
function _comet(r, from, sweep, width, cls, head) {
  const at = a => `${(200 + r * Math.cos(a * Math.PI / 180)).toFixed(1)},${(200 + r * Math.sin(a * Math.PI / 180)).toFixed(1)}`;
  const step = sweep / 10;
  const tail = Array.from({ length: 10 }, (_, i) =>
    `<path d="M${at(from + i * step)} A${r},${r} 0 0 1 ${at(from + (i + 1) * step)}" fill="none" class="r-${cls}-stroke"
      stroke-width="${width}" opacity="${Math.pow((i + 1) / 10, 1.6).toFixed(2)}"/>`).join('');
  const [x, y] = at(from + sweep).split(',');
  return `<g filter="url(#softGlow)">${tail}${head ? `<circle cx="${x}" cy="${y}" r="${head}" class="r-core-fill"/>` : ''}</g>`;
}

function _reactorSVG() {
  const hexOf = delay => _HEX.filter((_, i) => _HEX_PHASE[i] === delay).map(([x, y]) =>
    `<g transform="translate(${x.toFixed(0)},${y.toFixed(0)})">` +
    `<polygon points="0,-22 19,-11 19,11 0,22 -19,11 -19,-11" fill="url(#hexGrad)" filter="url(#softGlow)"/></g>`
  ).join('');
  const eq = Array.from({ length: 32 }, (_, i) =>
    `<g transform="rotate(${i * 11.25} 200 200)"><rect class="eq-bar" x="198" y="84" width="4" height="26" rx="2"
      style="animation-delay:${((i * 7) % 13) * -0.09}s;animation-duration:${0.3 + ((i * 5) % 7) * 0.045}s"/></g>`).join('');
  const sparks = Array.from({ length: 10 }, (_, i) =>
    `<g transform="rotate(${i * 36 + 13} 200 200)"><circle class="spark" cx="200" cy="140" r="3"
      style="animation-delay:${i * -0.17}s"/></g>`).join('');
  return `<div class="r-stack">
<svg class="r-defs" width="0" height="0" aria-hidden="true">
  <defs>
    <radialGradient id="glowGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" style="stop-color:var(--r-accent);stop-opacity:.55"/>
      <stop offset="55%" style="stop-color:var(--r-main);stop-opacity:.25"/>
      <stop offset="100%" style="stop-color:var(--r-main);stop-opacity:0"/>
    </radialGradient>
    <radialGradient id="coreGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" style="stop-color:#FFFFFF"/>
      <stop offset="45%" style="stop-color:var(--r-core)"/>
      <stop offset="80%" style="stop-color:var(--r-accent)"/>
      <stop offset="100%" style="stop-color:var(--r-main)"/>
    </radialGradient>
    <radialGradient id="coreInner" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFFFF"/><stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="hexGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" style="stop-color:#FFFFFF"/>
      <stop offset="60%" style="stop-color:var(--r-accent)"/>
      <stop offset="100%" style="stop-color:var(--r-main)"/>
    </radialGradient>
    <filter id="softGlow" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur stdDeviation="4" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
</svg>
${_layer('fx-layer fx-ripple', `
  <circle class="ripple" cx="200" cy="200" r="70"/><circle class="ripple" cx="200" cy="200" r="70"/>
  <circle class="ripple" cx="200" cy="200" r="70"/>`)}
${_layer('pulse-glow', `<circle cx="200" cy="200" r="195" fill="url(#glowGrad)"/>`)}
${_layer('spin spin-a', `
  <circle class="r-dark" cx="200" cy="200" r="160" stroke-width="70"
          stroke-dasharray="48 30" stroke-linecap="round"/>
  <circle class="r-main-stroke" cx="200" cy="200" r="160" fill="none" stroke-width="3"
          stroke-dasharray="48 30" stroke-linecap="round" opacity="0.7"/>`)}
${_layer('spin spin-b hex-blink hex-d0', hexOf(0))}
${_layer('spin spin-b hex-blink hex-d3', hexOf(0.3))}
${_layer('spin spin-b hex-blink hex-d6', hexOf(0.6))}
${_layer('r-static', `<circle class="r-dark-fill" cx="200" cy="200" r="115" opacity="0.95"/>`)}
${_layer('fx-layer fx-radar spin spin-radar', _comet(114, 0, 140, 5, 'main', 4) + _comet(114, 180, 140, 5, 'main', 4))}
${_layer('fx-layer fx-radar spin spin-radar2', `<g transform="matrix(-1 0 0 1 400 0)">${_comet(86, 30, 110, 3, 'accent', 3)}</g>
  <circle class="r-accent-stroke" cx="200" cy="200" r="130" fill="none" stroke-width="6" stroke-dasharray="2 11.6" opacity="0.45"/>`)}
${_layer('fx-layer fx-eq', eq)}
${_layer('spin spin-b', `
  <circle class="r-accent-stroke" cx="200" cy="200" r="98" fill="none" stroke-width="5"
          stroke-dasharray="1 36" stroke-linecap="round" filter="url(#softGlow)"/>`)}
${_layer('r-static', `
  <circle class="r-main-stroke" cx="200" cy="200" r="72" fill="none" stroke-width="5" filter="url(#softGlow)"/>
  <circle class="r-accent-stroke" cx="200" cy="200" r="62" fill="none" stroke-width="1.5" opacity="0.6"/>`)}
${_layer('fx-layer fx-orbit spin spin-o1', _comet(143, 200, 70, 3, 'accent', 5))}
${_layer('fx-layer fx-orbit spin spin-o2', `<g transform="matrix(-1 0 0 1 400 0)">${_comet(99, 90, 60, 2.5, 'core', 3.5)}</g>`)}
${_layer('fx-layer fx-orbit spin spin-o3', _comet(183, -40, 100, 2.5, 'main', 4))}
${_layer('fx-layer fx-sparks', sparks)}
${_layer('pulse-core', `
  <circle cx="200" cy="200" r="55" fill="url(#coreGrad)" filter="url(#softGlow)"/>
  <circle cx="185" cy="185" r="18" fill="url(#coreInner)" opacity="0.9"/>`)}
</div>`;
}

// ---------- движок: скорости и «дыхание» меняются плавно ----------

function _targets(s) {
  return {
    spin: 360 / s.spin,                       // град/с шестерни
    pulse: 1 / s.pulse,                       // ударов ядра в секунду
    pulseAmp: s.pulseScale - 1,
    breath: s.fx.indexOf('breathe') >= 0 ? 0.06 : 0,
    flicker: s.fx.indexOf('flicker') >= 0 ? 1 : 0,
  };
}

// Постоянное движение (вращение колец, удары ядра, свечение) крутят Web Animations на
// видеокарте: JS в каждом кадре не нужен. JS-цикл работает, только пока что-то меняется:
// скорости плавно перетекают после смены состояния, «дыхание», пульс команды, мерцание ошибки.
const _SAMPLES = 32;                   // точек на один удар ядра: кривая гладкая, как раньше
const _wave = ph => 0.5 - 0.5 * Math.cos(2 * Math.PI * ph);

function _coreFrames(amp, muted) {
  // микрофон выключен: резкие «тык-тык» вместо плавного дыхания
  return Array.from({ length: _SAMPLES + 1 }, (_, i) => {
    const ph = i / _SAMPLES;
    return { offset: ph, transform: 'scale(' + (1 + amp * (muted ? Math.exp(-ph * 5) : _wave(ph))).toFixed(4) + ')' };
  });
}

function _glowFrames() {
  return Array.from({ length: _SAMPLES + 1 }, (_, i) =>
    ({ offset: i / _SAMPLES, opacity: (0.75 + 0.25 * _wave(i / _SAMPLES / 1.33)).toFixed(3) }));
}

function _startEngine(el) {
  const stack = el.querySelector('.r-stack');   // «дыхание», пульс и мерцание — на весь реактор
  const q = c => Array.from(el.querySelectorAll('.' + c));
  // [элементы, во сколько раз быстрее шестерни, направление]
  const spins = [[q('spin-a'), 1], [q('spin-b'), -1 / 1.36], [q('spin-radar'), 3],
                 [q('spin-radar2'), -2], [q('spin-o1'), 4], [q('spin-o2'), -5], [q('spin-o3'), 2]];
  // один оборот за 360 с при скорости 1: playbackRate = градусов в секунду
  const spinAnims = [];
  spins.forEach(([els, mul]) => els.forEach(e => {
    const a = e.animate([{ transform: 'rotate(0deg)' }, { transform: `rotate(${mul < 0 ? -360 : 360}deg)` }],
                        { duration: 360000, iterations: Infinity });
    a.playbackRate = 0;
    spinAnims.push([a, Math.abs(mul)]);
  }));
  // удар ядра и свечение: один период = 1 с при скорости 1, playbackRate = ударов в секунду
  const pulseAnims = [];
  q('pulse-core').forEach(e => pulseAnims.push(e.animate(_coreFrames(0, false), { duration: 1000, iterations: Infinity })));
  const corePulse = pulseAnims.slice();
  q('pulse-glow').forEach(e => pulseAnims.push(e.animate(_glowFrames(), { duration: 1000, iterations: Infinity })));
  pulseAnims.forEach(a => { a.playbackRate = 0; });

  const st = el._reactor = { cur: null, target: null, ease: 0.4, boostUntil: 0, wake: null };
  let boost = 0, boostPh = 0, breathPh = 0, flickT = 0, flickV = 1;
  let last = 0, running = false;
  let shown = { spin: null, pulse: null, amp: null, muted: null, scale: null, opacity: null };

  function apply(c) {
    if (c.spin !== shown.spin) {
      spinAnims.forEach(([a, mul]) => a.updatePlaybackRate(c.spin * mul));
      shown.spin = c.spin;
    }
    if (c.pulse !== shown.pulse) {
      pulseAnims.forEach(a => a.updatePlaybackRate(c.pulse));
      shown.pulse = c.pulse;
    }
    const amp = +c.pulseAmp.toFixed(4), muted = !!el._muted;
    if (amp !== shown.amp || muted !== shown.muted) {
      corePulse.forEach(a => a.effect.setKeyframes(_coreFrames(amp, muted)));
      shown.amp = amp; shown.muted = muted;
    }
  }

  function frame(now) {
    if (!el.isConnected || el._reactor !== st) { running = false; return; }
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now;
    const t = st.target, c = st.cur;
    const k = 1 - Math.exp(-dt / Math.max(0.05, st.ease));
    let settled = true;
    for (const key in t) {
      c[key] += (t[key] - c[key]) * k;
      if (Math.abs(t[key] - c[key]) < 1e-4 * Math.max(1, Math.abs(t[key]))) c[key] = t[key];
      else settled = false;
    }
    apply(c);
    breathPh = (breathPh + c.pulse / 1.4 * dt) % 1;
    const boostOn = now < st.boostUntil;
    boost += ((boostOn ? 1 : 0) - boost) * (1 - Math.exp(-dt / 0.15));   // плавно вкл/выкл
    if (!boostOn && boost < 1e-4) boost = 0;
    boostPh = (boostPh + dt / 1.2) % 1;
    const scale = 'scale(' + (1 + c.breath * _wave(breathPh) + 0.08 * boost * _wave(boostPh)).toFixed(4) + ')';
    if (scale !== shown.scale) { stack.style.transform = scale; shown.scale = scale; }
    flickT -= dt;
    if (flickT <= 0) {               // мерцание ошибки: случайные короткие провалы яркости
      flickT = 0.05 + Math.random() * 0.25;
      flickV = Math.random() < 0.3 ? 0.45 + Math.random() * 0.3 : 1;
    }
    const opacity = (1 - c.flicker * (1 - flickV)).toFixed(3);
    if (opacity !== shown.opacity) { stack.style.opacity = opacity; shown.opacity = opacity; }
    // всё ровное — засыпаем до следующей смены состояния или пульса
    if (settled && !boost && !c.breath && !c.flicker) {
      running = false;
      if (scale !== 'scale(1.0000)') { stack.style.transform = 'scale(1.0000)'; shown.scale = 'scale(1.0000)'; }
      if (opacity !== '1.000') { stack.style.opacity = '1.000'; shown.opacity = '1.000'; }
      return;
    }
    requestAnimationFrame(frame);
  }

  st.wake = () => {
    if (!st.target) return;
    if (!st.cur) st.cur = Object.assign({}, st.target);
    if (running) return;
    running = true;
    last = 0;
    requestAnimationFrame(frame);
  };
}

function buildReactor(el) {
  el.innerHTML = _reactorSVG();
  _startEngine(el);
}

function applyReactorState(el, state, cfg) {
  cfg = cfg || reactorConfig();
  el._lastState = [state, cfg];
  let s = cfg.states[state] || cfg.states.IDLE;
  if (el._muted) {   // красный, ядро не крутится, медленные удары
    s = Object.assign({}, s, { main: '#FF2840', accent: '#FF5060', core: '#FF2840', glow: '#FF2840',
      pulse: 0.7, pulseScale: 1.06, spin: 60, fx: [] });
  }
  const st = el.style;
  st.setProperty('--r-main', s.main);
  st.setProperty('--r-accent', s.accent);
  st.setProperty('--r-core', s.core);
  st.setProperty('--r-glow', s.glow);
  st.setProperty('--r-glow-size', s.glowSize + 'px');
  st.setProperty('--r-dark', cfg.dark);
  st.setProperty('--r-fade', cfg.fade + 's');
  if (el._reactor) {
    el._reactor.target = _targets(s);
    el._reactor.ease = cfg.fade * 0.6;   // экспонента: за fade скорость догоняет цель на ~80%
    el._reactor.wake();
  }
  Object.keys(REACTOR_FX).forEach(fx => el.classList.toggle('fx-' + fx, s.fx.indexOf(fx) >= 0));
  return s;
}

// микрофон выключен: реактор краснеет и замирает (только «тык-тык» ядра)
function setReactorMuted(el, muted) {
  el._muted = !!muted;
  if (el._lastState) applyReactorState(el, el._lastState[0], el._lastState[1]);
}

// короткий пульс: повторный вызов только продлевает его, а не запускает вторую анимацию
function pulseReactorEngine(el, ms) {
  if (el._reactor) {
    el._reactor.boostUntil = performance.now() + (ms || 1000);
    el._reactor.wake();
  }
}
