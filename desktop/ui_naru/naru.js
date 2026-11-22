/* Naru: живая сетка из плюсов на canvas. Плюсы у курсора чуть светлеют и растут,
   по сетке медленно идёт едва заметная волна. */
(function () {
  const STEP = 32, RADIUS = 150, BASE = 0.16, PEAK = 0.75;
  const cv = document.createElement('canvas');
  cv.id = 'naruGrid';
  cv.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none';
  document.body.prepend(cv);
  const ctx = cv.getContext('2d');
  let w = 0, h = 0, dpr = 1;
  let mx = -9999, my = -9999;          // курсор (плавно догоняет цель)
  let tx = -9999, ty = -9999;
  let heat = 0, heatT = 0;             // сила подсветки: гаснет, когда курсор ушёл

  function resize() {
    dpr = window.devicePixelRatio || 1;
    w = window.innerWidth; h = window.innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    cv.style.width = w + 'px'; cv.style.height = h + 'px';   // position задан inline, сетка не двигает вёрстку
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function draw(t) {
    mx += (tx - mx) * 0.18; my += (ty - my) * 0.18;
    heat += (heatT - heat) * 0.08;
    ctx.clearRect(0, 0, w, h);
    const wave = t / 2600;
    for (let y = STEP / 2; y < h; y += STEP) {
      for (let x = STEP / 2; x < w; x += STEP) {
        const d = Math.hypot(x - mx, y - my);
        const k = d < RADIUS ? Math.pow(1 - d / RADIUS, 2) * heat : 0;
        const amb = 0.05 * Math.sin(wave + x * 0.006 + y * 0.009);   // тихая волна
        const a = BASE + amb + (PEAK - BASE) * k;
        const s = 4 + 3 * k;                                         // половина длины плюса
        // ближе к курсору синий уходит в фиолетовый
        ctx.strokeStyle = k > 0.02
          ? `rgba(${Math.round(67 + 100 * k)},${Math.round(97 + 42 * k)},${Math.round(238 + 12 * k)},${a})`
          : `rgba(67,97,238,${a})`;
        ctx.lineWidth = 1 + k * 0.6;
        ctx.beginPath();
        ctx.moveTo(x - s, y); ctx.lineTo(x + s, y);
        ctx.moveTo(x, y - s); ctx.lineTo(x, y + s);
        ctx.stroke();
      }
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
