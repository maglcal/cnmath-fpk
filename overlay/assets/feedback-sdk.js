/**
 * 飞牛插件反馈 SDK（原生 JS，无依赖）
 *
 * 用法：
 *   <script src="feedback-sdk.js"
 *           data-endpoint="https://你的反馈中心域名"
 *           data-plugin="fnmedia-ext"
 *           data-version="1.2.0"></script>
 * 引入后页面右下角出现「反馈」按钮，点击弹出表单。
 *
 * 或手动初始化：
 *   FeedbackSDK.init({ endpoint, plugin, version, position:'right' })
 */
(function () {
  "use strict";

  var CFG = {
    endpoint: "",
    plugin: "",
    version: "",
    position: "right",
    accent: "#4f8cff",
    showContext: true,
    privacy: "",
  };

  var toastEl = null;

  function el(tag, attrs, style) {
    var e = document.createElement(tag);
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (style) for (var s in style) e.style[s] = style[s];
    return e;
  }

  function toast(msg, ms) {
    if (!toastEl) {
      toastEl = el("div", null, {
        position: "fixed", left: "50%", bottom: "96px", transform: "translateX(-50%)",
        background: "rgba(20,22,28,.95)", color: "#fff", padding: "9px 16px",
        borderRadius: "8px", fontSize: "13px", zIndex: "2147483000",
        boxShadow: "0 6px 24px rgba(0,0,0,.35)", transition: "opacity .2s",
        opacity: "0", pointerEvents: "none", maxWidth: "82vw",
      });
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.style.opacity = "1";
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { toastEl.style.opacity = "0"; }, ms || 2200);
  }

  // 采集上下文：尽力而为，取不到就空
  function collectContext() {
    var ctx = {
      os_version: "",
      locale: navigator.language || "",
      page: location.href,
      user_id: "",
      username: "",
    };
    try {
      // 飞牛微应用若注入全局身份，可在此读取（不同版本字段可能不同，做兼容）
      if (window.TRIM_USER) {
        ctx.user_id = window.TRIM_USER.userid || window.TRIM_USER.id || "";
        ctx.username = window.TRIM_USER.username || window.TRIM_USER.name || "";
      }
    } catch (e) {}
    try {
      // 尝试从 URL 或 meta 拿系统版本（宿主可能注入）
      var m = document.querySelector('meta[name="fnos-version"]');
      if (m) ctx.os_version = m.getAttribute("content") || "";
    } catch (e) {}
    return ctx;
  }

  function buildModal() {
    var mask = el("div", null, {
      position: "fixed", inset: "0", background: "rgba(0,0,0,.55)",
      display: "flex", alignItems: "center", justifyContent: "center",
      zIndex: "2147483000", padding: "16px",
    });

    var box = el("div", null, {
      background: "#171a21", color: "#e6e9ef", width: "460px", maxWidth: "100%",
      borderRadius: "14px", padding: "22px", fontFamily:
        '-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif',
      border: "1px solid #2a3040", maxHeight: "88vh", overflow: "auto",
    });

    box.innerHTML =
      '<div style="font-size:16px;font-weight:600;margin-bottom:4px">提交反馈</div>' +
      '<div style="font-size:12px;color:#8b93a3;margin-bottom:16px">' +
      (CFG.privacy || '反馈会提交到开发者服务器，请勿填写密码等敏感信息。') + '</div>' +
      '<label style="font-size:12px;color:#8b93a3">类型</label>' +
      '<div id="fsdk-types" style="display:flex;gap:8px;margin:6px 0 14px"></div>' +
      '<label style="font-size:12px;color:#8b93a3">标题</label>' +
      '<input id="fsdk-title" maxlength="120" placeholder="一句话描述" ' +
      'style="width:100%;margin:6px 0 14px;padding:9px 11px;background:#0f1115;' +
      'border:1px solid #2a3040;border-radius:8px;color:#e6e9ef;font-size:13px;box-sizing:border-box">' +
      '<label style="font-size:12px;color:#8b93a3">详细描述</label>' +
      '<textarea id="fsdk-content" rows="5" maxlength="5000" placeholder="发生了什么 / 你期望怎样" ' +
      'style="width:100%;margin:6px 0 14px;padding:9px 11px;background:#0f1115;' +
      'border:1px solid #2a3040;border-radius:8px;color:#e6e9ef;font-size:13px;' +
      'box-sizing:border-box;resize:vertical;font-family:inherit"></textarea>' +
      '<label style="font-size:12px;color:#8b93a3">联系方式（选填）</label>' +
      '<input id="fsdk-contact" maxlength="120" placeholder="邮箱 / IM，方便回复你" ' +
      'style="width:100%;margin:6px 0 6px;padding:9px 11px;background:#0f1115;' +
      'border:1px solid #2a3040;border-radius:8px;color:#e6e9ef;font-size:13px;box-sizing:border-box">' +
      // 蜜罐字段：正常人看不见也不会填
      '<input id="fsdk-website" type="text" tabindex="-1" autocomplete="off" ' +
      'style="position:absolute;left:-9999px;width:1px;height:1px;opacity:0" aria-hidden="true">' +
      '<div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px">' +
      '<button id="fsdk-cancel" style="padding:8px 16px;background:transparent;' +
      'border:1px solid #2a3040;border-radius:8px;color:#e6e9ef;cursor:pointer;font-size:13px">取消</button>' +
      '<button id="fsdk-submit" style="padding:8px 18px;background:' + CFG.accent + ';' +
      'border:none;border-radius:8px;color:#fff;cursor:pointer;font-size:13px">提交</button>' +
      '</div>';

    mask.appendChild(box);
    document.body.appendChild(mask);

    // 类型选择
    var types = [
      { v: "issue", t: "问题" },
      { v: "suggestion", t: "建议" },
      { v: "experience", t: "体验" },
    ];
    var chosen = "issue";
    var typeWrap = box.querySelector("#fsdk-types");
    types.forEach(function (tp, i) {
      var b = el("button", null, {
        flex: "1", padding: "7px 0", borderRadius: "8px", cursor: "pointer",
        fontSize: "13px", border: "1px solid #2a3040",
        background: i === 0 ? CFG.accent : "transparent",
        color: i === 0 ? "#fff" : "#e6e9ef",
      });
      b.textContent = tp.t;
      b.onclick = function () {
        chosen = tp.v;
        Array.prototype.forEach.call(typeWrap.children, function (c, ci) {
          c.style.background = ci === i ? CFG.accent : "transparent";
          c.style.color = ci === i ? "#fff" : "#e6e9ef";
        });
      };
      typeWrap.appendChild(b);
    });

    function close() { mask.remove(); }
    box.querySelector("#fsdk-cancel").onclick = close;
    mask.addEventListener("click", function (e) { if (e.target === mask) close(); });

    box.querySelector("#fsdk-submit").onclick = function () {
      var title = box.querySelector("#fsdk-title").value.trim();
      var content = box.querySelector("#fsdk-content").value.trim();
      var contact = box.querySelector("#fsdk-contact").value.trim();
      var honeypot = box.querySelector("#fsdk-website").value;

      if (!title) { toast("请填写标题"); return; }
      if (!content) { toast("请填写详细描述"); return; }

      var btn = this;
      btn.disabled = true;
      btn.textContent = "提交中…";

      FeedbackSDK.submit({
        type: chosen, title: title, content: content, contact: contact,
        website: honeypot,
        context: CFG.showContext ? collectContext() : {},
      }).then(function (res) {
        if (res && res.ok) {
          close();
          toast("已提交，感谢反馈！");
        } else {
          throw new Error("提交失败");
        }
      }).catch(function () {
        btn.disabled = false;
        btn.textContent = "提交";
        toast("提交失败，请稍后重试");
      });
    };

    setTimeout(function () {
      var t = box.querySelector("#fsdk-title");
      if (t) t.focus();
    }, 50);
  }

  function buildButton() {
    var b = el("button", null, {
      position: "fixed", bottom: "24px",
      right: CFG.position === "left" ? "auto" : "24px",
      left: CFG.position === "left" ? "24px" : "auto",
      zIndex: "2147483000", padding: "9px 16px", borderRadius: "999px",
      background: CFG.accent, color: "#fff", border: "none", cursor: "pointer",
      fontSize: "13px", boxShadow: "0 6px 20px rgba(0,0,0,.3)",
      display: "flex", alignItems: "center", gap: "6px",
    });
    b.innerHTML = '<span style="font-size:15px">✎</span> 反馈';
    b.title = "提交问题 · 建议 · 体验";
    b.onclick = buildModal;
    document.body.appendChild(b);
  }

  var FeedbackSDK = {
    init: function (opts) {
      if (opts) for (var k in opts) if (opts[k] !== undefined) CFG[k] = opts[k];
      if (!CFG.endpoint || !CFG.plugin) {
        console.error("[FeedbackSDK] 缺少 endpoint 或 plugin 配置");
        return;
      }
      CFG.endpoint = CFG.endpoint.replace(/\/+$/, "");
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", buildButton);
      } else {
        buildButton();
      }
    },

    // 供插件自行调用（不弹默认表单时）
    submit: function (payload) {
      var url = CFG.endpoint + "/api/feedback";
      var body = Object.assign({
        plugin: CFG.plugin,
        plugin_version: CFG.version,
        type: "issue",
        title: "",
        content: "",
        contact: "",
        context: {},
      }, payload);

      return fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    },
  };

  window.FeedbackSDK = FeedbackSDK;

  // 自动从 script 标签 data-* 初始化
  (function auto() {
    var s = document.currentScript;
    if (!s) {
      var all = document.getElementsByTagName("script");
      for (var i = 0; i < all.length; i++) {
        if (/feedback-sdk(\.min)?\.js/.test(all[i].src)) { s = all[i]; break; }
      }
    }
    if (!s) return;
    var endpoint = s.getAttribute("data-endpoint");
    var plugin = s.getAttribute("data-plugin");
    if (endpoint && plugin) {
      FeedbackSDK.init({
        endpoint: endpoint,
        plugin: plugin,
        version: s.getAttribute("data-version") || "",
        position: s.getAttribute("data-position") || "right",
        accent: s.getAttribute("data-accent") || CFG.accent,
        privacy: s.getAttribute("data-privacy") || "",
      });
    }
  })();
})();
