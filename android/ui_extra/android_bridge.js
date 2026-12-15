/* Мост интерфейса Джарвиса с Android: вместо QWebChannel десктопа.
   script.js ждёт qt.webChannelTransport и QWebChannel(...).objects.bridge — подсовываем то же самое,
   а вызовы уходят в Kotlin через window.JarvisNative (@JavascriptInterface). */
(function () {
  const N = window.JarvisNative;
  const call = (fn, ...a) => { try { return N && N[fn] ? N[fn](...a) : undefined; } catch (e) { console.warn(fn, e); } };

  const bridge = {
    send_command: (text) => { call('sendCommand', text); },
    send_from: (src, text) => { call('sendCommand', text); },
    listen_now: () => { call('listenNow'); },
    open_design: () => {},
    get_commands: (cb) => { setTimeout(() => cb(call('getCommands') || '[]'), 0); },
    get_settings: (cb) => { setTimeout(() => cb(call('getSettings') || '{}'), 0); },
    set_setting: (key, valueJson) => { call('setSetting', key, valueJson); },
    save_patterns: (id, json, cb) => { if (cb) cb(false); },
  };

  window.qt = { webChannelTransport: {} };
  window.QWebChannel = function (_transport, cb) { cb({ objects: { bridge: bridge } }); };

  // Kotlin -> страница: onCoreEvent / onState / onSetting уже есть в script.js (их зовёт evaluateJavascript)

  window.addEventListener('load', function () {
    // кнопки, которых нет на телефоне: ДИЗАЙН (студия на ПК) и летающий реактор
    ['btnDesign', 'btnFloat'].forEach(id => { const b = document.getElementById(id); if (b) b.remove(); });

    // панель «Команды» на телефоне открывается поверх остального
    const controls = document.querySelector('.controls');
    const right = document.querySelector('.panel-right');
    if (controls && right) {
      const open = document.createElement('button');
      open.className = 'ctrl-btn';
      open.id = 'btnCmds';
      open.textContent = 'КОМАНДЫ';
      open.onclick = () => document.body.classList.add('show-cmds');
      controls.appendChild(open);

      const close = document.createElement('button');
      close.className = 'ctrl-btn cmds-close';
      close.textContent = 'НАЗАД';
      close.onclick = () => document.body.classList.remove('show-cmds');
      right.insertBefore(close, right.firstChild);
    }
  });
})();
