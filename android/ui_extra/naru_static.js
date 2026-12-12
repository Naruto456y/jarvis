/* Naru на телефоне: сетка из плюсов рисуется один раз (без курсора и волны, они на сенсорном экране
   не нужны, а покадровая перерисовка ~300 плюсов съедала процессор). Выглядит так же, как на ПК без наведения. */
(function () {
  var STEP = 32, ALPHA = 0.16;
  var cv = document.createElement('canvas');
  cv.id = 'naruGrid';
  cv.style.cssText = 'position:fixed;left:0;top:0;z-index:0;pointer-events:none';
  document.body.insertBefore(cv, document.body.firstChild);
  var ctx = cv.getContext('2d');

  function draw() {
    var dpr = window.devicePixelRatio || 1, w = window.innerWidth, h = window.innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    cv.style.width = w + 'px'; cv.style.height = h + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.strokeStyle = 'rgba(67,97,238,' + ALPHA + ')';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (var y = STEP / 2; y < h; y += STEP) {
      for (var x = STEP / 2; x < w; x += STEP) {
        ctx.moveTo(x - 4, y); ctx.lineTo(x + 4, y);
        ctx.moveTo(x, y - 4); ctx.lineTo(x, y + 4);
      }
    }
    ctx.stroke();
  }
  window.addEventListener('resize', draw);
  draw();
})();
