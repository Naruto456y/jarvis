/* Naru: живая сетка из плюсов на canvas. Плюсы у курсора чуть светлеют и растут,
   по сетке медленно идёт едва заметная волна. */
(function () {
  const STEP = 32, RADIUS = 150, BASE = 0.16, PEAK = 0.75;
  const CELL = 9;                      // плюс с толщиной линии влезает в ±9 px от центра
  const cv = document.createElement('canvas');
  cv.id = 'naruGrid';
  cv.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none';
  document.body.prepend(cv);
  const ctx = cv.getContext('2d');
  let w = 0, h = 0, dpr = 1;
  let mx = -9999, my = -9999;          // курсор (плавно догоняет цель)
  let tx = -9999, ty = -9999;
  let heat = 0, heatT = 0;             // сила подсветки: гаснет, когда курсор ушёл
  // Что нарисовано в каждой клетке сейчас. Перерисовываем только клетки, где вид поменялся:
  // прозрачность на холсте 8-битная, волна медленная — за кадр меняется ~60 плюсов из 750,
  // а раньше каждый кадр заново рисовался весь экран (~1 ядро CPU). Пиксели те же.
  let drawn = [];

  function resize() {
    dpr = window.devicePixelRatio || 1;
    w = window.innerWidth; h = window.innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    cv.style.width = w + 'px'; cv.style.height = h + 'px';   // position задан inline, сетка не двигает вёрстку
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drawn = [];                        // холст очищен — рисуем всё заново
  }

  function cross(x, y, s) {
    ctx.moveTo(x - s, y); ctx.lineTo(x + s, y);
    ctx.moveTo(x, y - s); ctx.lineTo(x, y + s);
  }

  function draw(t) {
    mx += (tx - mx) * 0.18; my += (ty - my) * 0.18;
    heat += (heatT - heat) * 0.08;
    const wave = t / 2600;
    const plain = new Map();           // прозрачность 0..255 -> [x, y, ...] обычных плюсов
    const hot = [];                    // плюсы у курсора: свой размер, толщина и цвет
    let i = 0;
    for (let y = STEP / 2; y < h; y += STEP) {
      for (let x = STEP / 2; x < w; x += STEP, i++) {
        const d = Math.hypot(x - mx, y - my);
        const k = d < RADIUS ? Math.pow(1 - d / RADIUS, 2) * heat : 0;
        const amb = 0.05 * Math.sin(wave + x * 0.006 + y * 0.009);   // тихая волна
        const a = BASE + amb + (PEAK - BASE) * k;
        const aq = Math.round(Math.min(1, Math.max(0, a)) * 255);
        let key;
        if (k > 0) {
          const s = Math.round((4 + 3 * k) * 100) / 100;               // половина длины плюса
          const lw = Math.round((1 + k * 0.6) * 100) / 100;
          // ближе к курсору синий уходит в фиолетовый
          const col = k > 0.02
            ? `rgba(${Math.round(67 + 100 * k)},${Math.round(97 + 42 * k)},${Math.round(238 + 12 * k)},${aq / 255})`
            : `rgba(67,97,238,${aq / 255})`;
          key = col + '|' + s + '|' + lw;
          if (drawn[i] !== key) hot.push([x, y, s, lw, col]);
        } else {
          key = aq;
          if (drawn[i] !== key) {
            let arr = plain.get(aq);
            if (!arr) plain.set(aq, arr = []);
            arr.push(x, y);
          }
        }
        if (drawn[i] !== key) {
          drawn[i] = key;
          ctx.clearRect(x - CELL, y - CELL, CELL * 2, CELL * 2);
        }
      }
    }
    if (plain.size) {
      ctx.lineWidth = 1;
      plain.forEach((arr, aq) => {     // одинаковые плюсы — одним штрихом
        ctx.strokeStyle = `rgba(67,97,238,${aq / 255})`;
        ctx.beginPath();
        for (let j = 0; j < arr.length; j += 2) cross(arr[j], arr[j + 1], 4);
        ctx.stroke();
      });
    }
    for (const [x, y, s, lw, col] of hot) {
      ctx.strokeStyle = col;
      ctx.lineWidth = lw;
      ctx.beginPath();
      cross(x, y, s);
      ctx.stroke();
    }
    requestAnimationFrame(draw);
  }

  window.addEventListener('resize', resize);
  window.addEventListener('mousemove', e => {
    tx = e.clientX; ty = e.clientY; heatT = 1;
    if (mx < -1000) { mx = tx; my = ty; }
  });
  document.addEventListener('mouseleave', () => { heatT = 0; });
  resize();
  requestAnimationFrame(draw);
})();

/* JARVIS: состояние реактора -> body[data-state], от него зависит ритм заголовка (naru.css) */
(function () {
  const orig = window.onState;
  if (typeof orig !== 'function') return;
  window.onState = function (state) {
    document.body.dataset.state = state === 'WAKE' ? 'LISTENING' : state;
    return orig.apply(this, arguments);
  };
})();
