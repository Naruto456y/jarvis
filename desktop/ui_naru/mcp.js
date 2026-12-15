/* Раздел «MCP» в правой панели: серверы, состояние, вкл/выкл, добавление. Свёрнут, пока не открыт. */
(function () {
  const fold = document.getElementById('mcpFold');
  if (!fold) return;
  const list = document.getElementById('mcpList'), count = document.getElementById('mcpCount');
  const msg = document.getElementById('mcpMsg');
  const STATE = { ok: 'подключён', error: 'ошибка', off: 'выключен', wait: 'проверка' };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  window.onMcp = function (rows) {
    list.textContent = '';
    let ok = 0;
    rows.forEach(function (r) {
      if (r.state === 'ok') ok++;
      const row = el('div', 'mcp-row mcp-' + r.state);
      row.appendChild(el('span', 'mcp-dot'));
      const info = el('div', 'mcp-info');
      info.appendChild(el('b', null, r.title));
      info.appendChild(el('small', null, STATE[r.state] + (r.state === 'ok' ? ' · ' + r.tools + ' инстр.' : '') +
        (r.error ? ' · ' + r.error : '')));
      row.appendChild(info);
      const sw = el('button', 'mcp-sw' + (r.enabled ? ' on' : ''), r.enabled ? 'ВКЛ' : 'ВЫКЛ');
      sw.type = 'button';
      sw.title = r.enabled ? 'Выключить сервер' : 'Включить сервер';
      sw.onclick = function () {
        if (bridge && bridge.mcp_set_enabled) bridge.mcp_set_enabled(r.name, !r.enabled, function () { bridge.mcp_refresh(); });
      };
      row.appendChild(sw);
      list.appendChild(row);
    });
    count.textContent = ok + '/' + rows.length;
  };

  fold.addEventListener('toggle', function () {
    if (fold.open && typeof bridge !== 'undefined' && bridge && bridge.mcp_refresh) bridge.mcp_refresh();
  });

  document.getElementById('mcpAdd').addEventListener('submit', function (ev) {
    ev.preventDefault();
    if (typeof bridge === 'undefined' || !bridge || !bridge.mcp_add) { msg.textContent = 'Нет связи с Python'; return; }
    const f = function (id) { return document.getElementById(id).value; };
    bridge.mcp_add(f('mcpName'), f('mcpCmd'), f('mcpArgs'), function (err) {
      msg.textContent = err || 'Добавлен. Разрешённые инструменты: mcp_servers.json (read/write)';
      if (!err) { ['mcpName', 'mcpCmd', 'mcpArgs'].forEach(function (i) { document.getElementById(i).value = ''; }); bridge.mcp_refresh(); }
    });
  });
})();
