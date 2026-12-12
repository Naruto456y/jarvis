/* Облегчение под слабый телефон (Redmi Note 4X, WebView = Chrome 57). Грузится первым, в <head>.
   Все циклы requestAnimationFrame (реактор, сетка) идут не чаще ~25 кадров/с:
   на каждый кадр и так не хватает мощности, а пропущенные кадры давали рывки и «тупящую» скорость. */
(function () {
  var FRAME_MS = 40;
  var raf = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = function (cb) {
    var wait = Math.max(0, FRAME_MS - (performance.now() - (cb._t || 0)));
    return setTimeout(function () {
      raf(function (t) { cb._t = performance.now(); cb(t); });
    }, wait);
  };
  document.documentElement.className += ' phone';
})();
