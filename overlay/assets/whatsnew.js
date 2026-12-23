/* 升级后主动弹「本版更新内容」（壳工程新增，Copyright © 2026 许诺，MIT License）。
 *
 * 联网边界（verify_grant 条件 1 口径）：零联网。版本、构建号与更新条目全部由
 * 构建脚本从 CHANGES.html 烧入本文件，与关于页「本版更新内容」同源；运行期只
 * 读写 localStorage，不发任何请求、不上报任何数据。
 * 展示时机：localStorage 记录上次打开时的「版本|构建号」，与当前不一致（含首次
 * 打开带本功能的版本）即展示一次并记录；一致则静默。刷新与多标签不重复弹。 */
'use strict';
(function () {
  var CURRENT = '__CNM_VERSION__';
  var BUILD = '__CNM_BUILD_ID__';
  var DATA = __CNM_DATA__;
  var KEY = 'cnmWhatsNew.v1.stamp';
  var BASE = (document.currentScript && document.currentScript.getAttribute('data-base')) || '';

  function lsGet(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* 隐私模式 */ } }

  var stamp = CURRENT + '|' + BUILD;
  if (lsGet(KEY) === stamp) return; // 本版本已展示过
  lsSet(KEY, stamp); // 先记录再展示：刷新、多标签都不会重复弹

  function li(list) {
    var out = '';
    for (var i = 0; i < list.length; i++) out += '<li>' + list[i] + '</li>';
    return out;
  }

  function show() {
    if (!document.body) {
      document.addEventListener('DOMContentLoaded', show);
      return;
    }
    var ov = document.createElement('div');
    ov.id = 'cnm-wn-ov';
    ov.setAttribute('role', 'dialog');
    ov.setAttribute('aria-modal', 'true');
    ov.setAttribute('aria-label', '本版更新内容');

    var card = document.createElement('div');
    card.className = 'wn-card';
    card.innerHTML =
      '<h2>本版更新内容</h2>' +
      '<p class="wn-sub">当前版本 v' + CURRENT + '（构建 ' + BUILD + '）</p>' +
      '<ul class="wn-list">' + li(DATA.items || []) + '</ul>' +
      '<p class="wn-sec"><strong>最近更新</strong></p>' +
      '<ul class="wn-list">' + li(DATA.recent || []) + '</ul>' +
      '<p class="wn-foot">完整改动清单见 <a href="' + BASE + 'CHANGES.html">CHANGES.html</a>。</p>' +
      '<div class="wn-act"><button type="button" class="wn-ok">知道了</button></div>';

    ov.appendChild(card);

    var st = document.createElement('style');
    st.textContent =
      '#cnm-wn-ov{position:fixed;inset:0;z-index:2147483010;background:rgba(15,23,42,.55);' +
      'display:flex;align-items:center;justify-content:center;padding:16px;' +
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}' +
      '#cnm-wn-ov .wn-card{background:#fff;color:#1b1f24;width:min(560px,100%);max-height:82vh;' +
      'overflow:auto;border-radius:14px;padding:20px 22px;box-shadow:0 18px 48px rgba(0,0,0,.28)}' +
      '#cnm-wn-ov h2{margin:0 0 4px;font-size:18px}' +
      '#cnm-wn-ov .wn-sub{margin:0 0 12px;font-size:13px;color:#5c6672}' +
      '#cnm-wn-ov .wn-list{margin:0 0 6px;padding-left:20px;font-size:14px;line-height:1.75}' +
      '#cnm-wn-ov .wn-list li{margin:5px 0}' +
      '#cnm-wn-ov .wn-sec{margin:14px 0 6px;padding-top:12px;border-top:1px solid #e3e7ec;font-size:14px}' +
      '#cnm-wn-ov .wn-foot{margin:12px 0 0;font-size:12.5px;color:#5c6672}' +
      '#cnm-wn-ov .wn-act{margin-top:14px;text-align:right}' +
      '#cnm-wn-ov .wn-ok{border:0;background:#2563eb;color:#fff;border-radius:8px;' +
      'padding:8px 22px;font-size:14px;cursor:pointer}' +
      '#cnm-wn-ov .wn-ok:hover{background:#1d4ed8}' +
      '#cnm-wn-ov a{color:#2563eb}' +
      '@media (prefers-color-scheme: dark){' +
      '#cnm-wn-ov{background:rgba(0,0,0,.62)}' +
      '#cnm-wn-ov .wn-card{background:#1e242c;color:#e6eaef}' +
      '#cnm-wn-ov .wn-sub,#cnm-wn-ov .wn-foot{color:#9aa4b2}' +
      '#cnm-wn-ov .wn-sec{border-top-color:#333b45}' +
      '#cnm-wn-ov .wn-ok{background:#3b82f6}' +
      '#cnm-wn-ov .wn-ok:hover{background:#2563eb}' +
      '#cnm-wn-ov a{color:#60a5fa}}';
    ov.appendChild(st);

    function close() {
      if (ov.parentNode) ov.parentNode.removeChild(ov);
      document.removeEventListener('keydown', onKey);
    }
    function onKey(e) { if (e.key === 'Escape') close(); }
    ov.addEventListener('click', function (e) { if (e.target === ov) close(); });
    card.querySelector('.wn-ok').addEventListener('click', close);
    document.addEventListener('keydown', onKey);

    document.body.appendChild(ov);
    card.querySelector('.wn-ok').focus();
  }

  show();
})();
