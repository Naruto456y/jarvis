/* Имя ассистента в интерфейсе. Страницы написаны на «Джарвис»; в режиме Кеши (ASSISTANT в main.py)
   имя подменяется на лету. Режим приходит как ?p=kesha в адресе окна или как window.PERSONA (веб-сайт). */
(function () {
  var p = new URLSearchParams(location.search).get('p') || window.PERSONA || 'jarvis';
  window.PERSONA = p;
  window.nameFor = function (s) { return s; };
  if (p !== 'kesha') return;
  var F = {'ом': 'ей', 'е': 'е', 'у': 'е', 'а': 'и', '': 'а'};
  var swap = window.nameFor = function (s) {
    return String(s).replace(/Джарвис(ом|е|у|а)?/g, function (m, e) { return 'Кеш' + F[e || '']; }).replace(/JARVIS/g, 'KESHA');
  };
  function fix(n) {
    if (n.nodeType === 3) { var v = swap(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; return; }
    if (n.nodeType !== 1) return;
    ['title', 'placeholder', 'alt'].forEach(function (a) {
      if (n.hasAttribute(a)) { var v = swap(n.getAttribute(a)); if (v !== n.getAttribute(a)) n.setAttribute(a, v); }
    });
    for (var c = n.firstChild; c; c = c.nextSibling) fix(c);
  }
  function run() {
    document.title = swap(document.title);
    fix(document.body);
    new MutationObserver(function (ms) {
      ms.forEach(function (m) {
        if (m.type === 'attributes') fix(m.target);
        else if (m.type === 'characterData') fix(m.target);
        else m.addedNodes.forEach(fix);
      });
    }).observe(document.body, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['title']});
  }
  if (document.body) run(); else document.addEventListener('DOMContentLoaded', run);
})();
