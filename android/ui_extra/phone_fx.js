/* Эффекты реактора (волны, орбиты, эквалайзер, радар, искры) на телефоне живут в DOM только пока активны.
   Причина: скрытые слои (opacity:0 / display:none) в WebView Android 6 (Chrome 57) продолжали гонять свои
   CSS-анимации каждый кадр и роняли частоту кадров втрое. Подключается после reactor.js. */
(function () {
  var orig = window.applyReactorState;
  var kids = null;            // порядок слоёв внутри <svg>, чтобы вернуть слой на своё место

  function attach(svg, node) {
    var i = kids.indexOf(node), next = null;
    for (var j = i + 1; j < kids.length; j++) { if (kids[j].parentNode === svg) { next = kids[j]; break; } }
    svg.insertBefore(node, next);
  }

  window.applyReactorState = function (el, state, cfg) {
    var s = orig.apply(this, arguments);
    var svg = el.querySelector('svg');
    if (!svg) return s;
    if (!kids) kids = Array.prototype.slice.call(svg.children);
    Object.keys(REACTOR_FX).forEach(function (fx) {
      var layer = null;
      for (var i = 0; i < kids.length; i++) {
        if (kids[i].getAttribute('class') === 'fx-layer fx-' + fx) { layer = kids[i]; break; }
      }
      if (!layer) return;
      var on = s.fx.indexOf(fx) >= 0;
      if (on && !layer.parentNode) attach(svg, layer);
      else if (!on && layer.parentNode) layer.parentNode.removeChild(layer);
    });
    return s;
  };
})();
