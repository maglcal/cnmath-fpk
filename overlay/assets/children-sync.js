/* 孩子档案同步层（可选 · 默认关闭）：把「孩子档案 + 诊断记录」同步一份到
 * 这台 NAS 上当前飞牛账号专属的本地文件。
 *
 * 边界（2026-12-16 原作者书面同意）：
 * - 仅在用户于档案页主动开启后（localStorage 标记为 '1'）才访问 /api/children；
 *   未开启时本模块不发出任何请求，行为与纯浏览器本地存储完全一致。
 * - 只读取/写入孩子档案与诊断记录两个键；错题本、盲区、冲刺计划、试卷设置不参与。
 * - 身份由飞牛统一网关注入（服务端只认 X-Trim-Userid），本脚本不传任何用户标识。
 * - 始终保留 localStorage 作为本地缓存与离线兜底；服务端不可用时不影响本地使用。
 */
(function () {
  'use strict';

  var CC = window.CnmChildren;
  if (!CC) return;

  var FLAG = 'cnmChildren.server.v1';
  var PROFILES_KEY = 'cnmChildren.v1';
  var RECORDS_KEY = 'cnmChildren.records.v1';
  var API = resolveApi();

  var suppress = false;
  var rev = null;
  var timer = null;
  var queue = Promise.resolve();
  var toggleEl = null;
  var statusEl = null;
  var deleteBtn = null;
  var statusKind = '';
  var statusText = '';

  function resolveApi() {
    var script = document.currentScript;
    if (!script) {
      var list = document.getElementsByTagName('script');
      for (var i = 0; i < list.length; i++) {
        if (list[i].src && list[i].src.indexOf('children-sync.js') >= 0) { script = list[i]; break; }
      }
    }
    try {
      var base = new URL('../', script && script.src ? script.src : location.href).href;
      return base + 'api/children';
    } catch (e) {
      return '../api/children';
    }
  }

  function enabled() {
    try { return localStorage.getItem(FLAG) === '1'; } catch (e) { return false; }
  }

  function readLocal(key, emptyVal) {
    var raw;
    try { raw = localStorage.getItem(key); } catch (e) { throw new Error('浏览器本地存储不可用。'); }
    if (raw === null) return emptyVal;
    try {
      var v = JSON.parse(raw);
      return (v === null || v === undefined) ? emptyVal : v;
    } catch (e) { throw new Error('浏览器本地档案数据格式异常。'); }
  }

  function localSnapshot() {
    try {
      var p = readLocal(PROFILES_KEY, null);
      if (!p || !Array.isArray(p.children)) p = { v: 1, current: null, children: [] };
      var r = readLocal(RECORDS_KEY, null);
      if (!r || typeof r !== 'object' || Array.isArray(r)) r = {};
      return { profiles: p, records: r };
    } catch (e) {
      return null;
    }
  }

  function canon(v) {
    if (Array.isArray(v)) return '[' + v.map(canon).join(',') + ']';
    if (v && typeof v === 'object') {
      return '{' + Object.keys(v).sort().map(function (k) {
        return JSON.stringify(k) + ':' + canon(v[k]);
      }).join(',') + '}';
    }
    return JSON.stringify(v);
  }

  function sameData(snap, srv) {
    if (!snap || !srv) return false;
    return canon(snap.profiles) === canon(srv.profiles) &&
      canon(snap.records) === canon(srv.records || {});
  }

  function fmtTime(d) {
    function p(n) { return (n < 10 ? '0' : '') + n; }
    return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }

  function errorText(res) {
    var st = res && (res.httpStatus || res.status);
    if (st === 401) return '未识别到飞牛登录用户，请从飞牛桌面入口重新打开本应用。';
    if (st === 413) return '档案超过 10 MB 上限，未保存到 NAS。';
    if (st === 403) return '请求来源校验未通过，已拒绝。';
    if (st === 409) return 'NAS 上的档案已被更新，正在合并重试。';
    return 'NAS 本地服务暂不可用，数据仍保存在浏览器本地；下次保存或打开时会重试。';
  }

  function renderStatus() {
    if (!statusEl) return;
    if (statusKind === 'error') {
      statusEl.className = 'small err';
      statusEl.textContent = statusText;
      return;
    }
    statusEl.className = 'small' + (enabled() ? '' : ' muted');
    statusEl.textContent = statusText || (enabled()
      ? '已开启：保存时同步一份到 NAS 本地。'
      : '当前关闭：只保存在浏览器本地。');
  }

  function setStatus(kind, text) {
    statusKind = kind || '';
    statusText = text || '';
    renderStatus();
  }

  function request(method, body) {
    var opts = {
      method: method,
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'X-CNM-Request': 'children-sync' }
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(API, opts).then(function (res) {
      return res.text().then(function (txt) {
        var data = null;
        try { data = JSON.parse(txt); } catch (e) {}
        if (!data || typeof data !== 'object') data = { ok: false, error: 'bad_response' };
        data.httpStatus = res.status;
        return data;
      });
    });
  }

  function getSync() {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', API, false);
    xhr.setRequestHeader('X-CNM-Request', 'children-sync');
    try { xhr.send(null); }
    catch (e) { throw new Error('network'); }
    var data = null;
    try { data = JSON.parse(xhr.responseText); } catch (e) {}
    if (xhr.status !== 200 || !data || !data.ok) {
      var err = new Error('sync_get_failed');
      err.response = data || { httpStatus: xhr.status };
      if (!err.response.httpStatus) err.response.httpStatus = xhr.status;
      throw err;
    }
    return data;
  }

  /* 把服务器上的档案合并进本地（复用档案页现成的「导入预览 + 合并」语义：
   * 同 ID 档案合并、同名新档案自动改名、同一条诊断记录取较新者）。 */
  function mergeServer(srv) {
    if (!srv || !srv.profiles || !Array.isArray(srv.profiles.children)) {
      throw new Error('服务器档案格式异常。');
    }
    if (!srv.profiles.children.length) return { changed: false, merged: false };
    var before = localSnapshot();
    if (!before) throw new Error('无法读取浏览器本地档案。');
    var serverRecords = srv.records && typeof srv.records === 'object' ? srv.records : {};
    if (sameData(before, { profiles: srv.profiles, records: serverRecords })) {
      return { changed: false, merged: true };
    }
    var backup = {
      format: 'cn-math-taxonomy.children',
      version: 1,
      exportedAt: new Date().toISOString(),
      profiles: srv.profiles,
      records: serverRecords
    };
    suppress = true;
    try {
      var preview = CC.previewImport(backup);
      CC.importBackup(backup, preview.token);
    } finally {
      suppress = false;
    }
    var after = localSnapshot();
    return {
      changed: !before || !after ? false :
        (canon(before.profiles) !== canon(after.profiles) || canon(before.records) !== canon(after.records)),
      merged: true
    };
  }

  function enqueue(fn) {
    queue = queue.then(fn).catch(function (e) {
      setStatus('error', (e && e.message === 'storage_unavailable') ? '浏览器本地存储不可用。' : '同步失败，数据仍保存在浏览器本地；下次保存或打开时会重试。');
    });
    return queue;
  }

  function pushNow(attempt) {
    if (!enabled()) return Promise.resolve();
    attempt = attempt || 0;
    var snap = localSnapshot();
    if (!snap) { setStatus('error', '无法读取浏览器本地档案，未同步到 NAS。'); return Promise.resolve(); }

    if (rev === null) {
      return request('GET').then(function (got) {
        if (!got.ok) { setStatus('error', errorText(got)); return; }
        rev = typeof got.revision === 'number' ? got.revision : 0;
        if (got.exists) {
          try { mergeServer(got); } catch (e) { setStatus('error', e.message || '合并服务器档案失败。'); return; }
        }
        return pushNow(attempt);
      });
    }

    if (!snap.profiles.children.length) {
      return request('DELETE').then(function (res) {
        if (res.ok) {
          rev = 0;
          setStatus('ok', '已没有孩子档案，NAS 上的副本已清空。');
        } else {
          setStatus('error', errorText(res));
        }
      });
    }

    return request('PUT', {
      baseRevision: rev,
      profiles: snap.profiles,
      records: snap.records
    }).then(function (res) {
      if (res.ok) {
        rev = typeof res.revision === 'number' ? res.revision : rev + 1;
        setStatus('ok', '已保存到 NAS（' + snap.profiles.children.length + ' 个孩子 · ' + fmtTime(new Date()) + '）。');
        return;
      }
      if (res.code === 'conflict' && attempt < 2) {
        try { mergeServer(res); } catch (e) { setStatus('error', e.message || '合并服务器档案失败。'); return; }
        if (typeof res.revision === 'number') rev = res.revision;
        return pushNow(attempt + 1);
      }
      setStatus('error', errorText(res));
    });
  }

  function schedulePush() {
    if (suppress || !enabled()) return;
    if (timer) clearTimeout(timer);
    timer = setTimeout(function () {
      timer = null;
      if (!enabled()) return;
      enqueue(function () { return pushNow(0); });
    }, 150);
  }

  /* 包装 CnmChildren 的写操作：让所有页面的保存动作自动同步（仅在开关开启时）。 */
  function wrapApi() {
    ['add', 'update', 'remove', 'setCurrent', 'saveRecord', 'moveRecord', 'removeRecord', 'importBackup']
      .forEach(function (name) {
        var orig = CC[name];
        if (typeof orig !== 'function') return;
        CC[name] = function () {
          var result = orig.apply(this, arguments);
          var ok = true;
          if (result && typeof result === 'object' && typeof result.ok === 'boolean') ok = result.ok;
          else if (name === 'setCurrent' || name === 'saveRecord') ok = result !== false;
          if (ok) schedulePush();
          return result;
        };
      });
  }

  /* 页面加载时（若已开启）先拉取并合并一次，保证页面首次渲染就看到最新档案。 */
  function initialSync() {
    if (!enabled()) return;
    var got;
    try { got = getSync(); }
    catch (e) {
      setStatus('error', e && e.response ? errorText(e.response)
        : '无法连接 NAS 本地档案服务；档案仍保存在浏览器本地。');
      return;
    }
    rev = typeof got.revision === 'number' ? got.revision : 0;
    if (got.exists) {
      var merged;
      try { merged = mergeServer(got); }
      catch (e) { setStatus('error', '合并 NAS 档案失败：' + (e.message || '数据格式异常')); return; }
      var snap = localSnapshot();
      if (!snap) { setStatus('error', '无法读取浏览器本地档案。'); return; }
      if (!sameData(snap, got)) {
        enqueue(function () { return pushNow(0); });
        setStatus('syncing', '正在把本机新数据同步到 NAS…');
      } else {
        setStatus('ok', '已同步 NAS 本地档案（' + snap.profiles.children.length + ' 个孩子）。');
      }
    } else {
      var snap0 = localSnapshot();
      if (snap0 && snap0.profiles.children.length) {
        enqueue(function () { return pushNow(0); });
        setStatus('syncing', '正在把浏览器中的档案保存到 NAS…');
      } else {
        setStatus('ok', '已开启：添加孩子后会保存一份到 NAS。');
      }
    }
  }

  function doDelete() {
    try { localStorage.setItem(FLAG, '0'); } catch (e) {}
    if (toggleEl) toggleEl.checked = false;
    setStatus('syncing', '正在删除 NAS 上的档案副本…');
    request('DELETE').then(function (res) {
      if (res.ok) {
        rev = 0;
        setStatus('idle', res.deleted ? '已删除 NAS 上的档案副本。' : 'NAS 上没有需要删除的档案副本。');
      } else {
        setStatus('error', errorText(res));
      }
    }).catch(function () {
      setStatus('error', '无法连接 NAS 本地服务，未删除；请稍后重试。');
    });
  }

  function askDelete() {
    if (!window.confirm('删除 NAS 上当前飞牛账号的档案副本？\n\n浏览器里的档案不受影响；删除后会同时关闭「保存到 NAS 本地」同步。')) return;
    doDelete();
  }

  function syncNowEnable() {
    setStatus('syncing', '正在连接 NAS 本地服务…');
    var got;
    try { got = getSync(); }
    catch (e) {
      setStatus('error', e && e.response ? errorText(e.response)
        : '已开启，但暂时连不上 NAS 本地服务；数据仍保存在浏览器本地，下次保存或打开时会重试。');
      return;
    }
    rev = typeof got.revision === 'number' ? got.revision : 0;
    if (got.exists) {
      var merged;
      try { merged = mergeServer(got); }
      catch (e) { setStatus('error', '合并 NAS 档案失败：' + (e.message || '数据格式异常')); return; }
      if (merged.changed) {
        setStatus('ok', '已从 NAS 同步档案，正在刷新页面…');
        setTimeout(function () { location.reload(); }, 60);
        return;
      }
      var snap = localSnapshot();
      if (!snap) { setStatus('error', '无法读取浏览器本地档案。'); return; }
      if (!sameData(snap, got)) {
        enqueue(function () { return pushNow(0); });
        setStatus('syncing', '正在上传本地档案到 NAS…');
      } else {
        setStatus('ok', '已开启：NAS 与浏览器档案一致。');
      }
    } else {
      var snap0 = localSnapshot();
      if (!snap0) { setStatus('error', '无法读取浏览器本地档案。'); return; }
      if (snap0.profiles.children.length) {
        enqueue(function () { return pushNow(0); });
        setStatus('syncing', '正在上传本地档案到 NAS…');
      } else {
        setStatus('ok', '已开启：添加孩子后会保存一份到 NAS。');
      }
    }
  }

  function onToggle() {
    if (!toggleEl) return;
    if (toggleEl.checked) {
      try { localStorage.setItem(FLAG, '1'); }
      catch (e) { toggleEl.checked = false; setStatus('error', '浏览器不允许写入本地存储，无法开启。'); return; }
      syncNowEnable();
    } else {
      try { localStorage.setItem(FLAG, '0'); } catch (e) {}
      setStatus('idle', '已关闭同步：档案只保存在浏览器本地。');
      if (window.confirm('已关闭同步。是否同时删除 NAS 上当前账号的档案副本？\n\n点「确定」删除（浏览器中的档案不受影响）；点「取消」保留副本，稍后可在本页手动删除。')) {
        doDelete();
      }
    }
  }

  function buildUi() {
    var backup = document.querySelector('.kid-backup');
    if (!backup || document.getElementById('cnm-server-section')) return;
    var style = document.createElement('style');
    style.textContent = '.kid-server .cnm-server-toggle{display:flex;gap:8px;align-items:flex-start;font-weight:700;cursor:pointer;}'
      + '.kid-server .cnm-server-toggle input{width:18px;height:18px;margin-top:2px;flex:0 0 auto;}';
    document.head.appendChild(style);
    var sec = document.createElement('section');
    sec.className = 'kid-backup kid-server';
    sec.id = 'cnm-server-section';
    sec.setAttribute('aria-labelledby', 'cnm-server-title');
    sec.innerHTML =
      '<h2 id="cnm-server-title">保存到 NAS 本地（可选）</h2>' +
      '<p>开启后，孩子档案与诊断记录会在每次保存时同步一份到这台 NAS 上、当前飞牛账号专属的本地文件（应用自己的数据目录）。默认关闭；关闭时只保存在浏览器本地，不向服务器读写。</p>' +
      '<p><label class="cnm-server-toggle"><input type="checkbox" id="cnm-server-enabled"> <span><strong>保存到 NAS 本地</strong>（按当前飞牛账号隔离）</span></label></p>' +
      '<p class="muted small">仅同步孩子档案与诊断记录；错题本、盲区、冲刺计划与试卷设置仍只保存在浏览器。数据不出网、不上传第三方、不需要账号密码；服务只通过飞牛统一网关的本机 Socket 访问，不开放 TCP 端口。</p>' +
      '<p id="cnm-server-status" class="small" role="status"></p>' +
      '<button type="button" id="cnm-server-delete">删除 NAS 上的档案副本</button>' +
      '<p class="muted small">删除只移除 NAS 上当前飞牛账号的档案副本并关闭同步，不影响浏览器里的档案；卸载应用时也会自动清理已落盘档案。</p>';
    backup.parentNode.insertBefore(sec, backup);
    toggleEl = document.getElementById('cnm-server-enabled');
    statusEl = document.getElementById('cnm-server-status');
    deleteBtn = document.getElementById('cnm-server-delete');
    toggleEl.checked = enabled();
    toggleEl.addEventListener('change', onToggle);
    deleteBtn.addEventListener('click', askDelete);
    renderStatus();
  }

  function whenDomReady(fn) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
    else fn();
  }

  /* 已开启时同步拉取一次（本地 Socket，毫秒级），让随后加载的页面脚本直接渲染合并后的档案。 */
  initialSync();
  wrapApi();
  whenDomReady(buildUi);

  window.cnmChildrenSync = {
    enabled: enabled,
    sync: function () {
      if (!enabled()) return Promise.resolve();
      return enqueue(function () { return pushNow(0); });
    }
  };
})();
