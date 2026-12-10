/**
 * 飞牛插件反馈 SDK（原生 JS，无依赖）
 *
 * 用法：
 *   <script src="feedback-sdk.js"
 *           data-endpoint="https://你的反馈中心域名"
 *           data-plugin="cn-math-taxonomy"
 *           data-version="1.2.0"></script>
 * 引入后页面右下角出现「反馈」按钮，点击弹出表单。
 *
 * 或手动初始化：
 *   FeedbackSDK.init({ endpoint, plugin, version, position:'right' })
 *
 * 配色：默认继承宿主页的 CSS 变量（--brand / --bg-elev / --text / --line /
 * --bg-muted / --muted / --brand-strong / --brand-soft / --on-brand / --font），
 * 因此会自动跟随当前学科主色。宿主没有这些变量时回退到墨绿浅色主题。
 * 需要强制指定主色时传 accent。
 */
(function () {
  "use strict";

  var CFG = {
    endpoint: "",
    plugin: "",
    version: "",
    position: "right",
    accent: "",            // 留空 = 跟随宿主 --brand
    showContext: true,
    privacy: "",
  };

  var CSS = [
    /* 右下角入口按钮：白底 + 主色描边，不抢页面视觉 */
    ".cnfb-btn{position:fixed;bottom:24px;z-index:2147483000;display:inline-flex;align-items:center;",
    "gap:6px;padding:8px 15px;border-radius:999px;font-size:13px;line-height:1.15;font-family:inherit;",
    "cursor:pointer;background:var(--bg-elev,#fff);color:var(--cnfb-accent, var(--brand, #0f6e62));",
    "border:1px solid var(--cnfb-accent, var(--brand, #0f6e62));box-shadow:0 2px 10px rgba(23,25,31,.10);",
    "transition:background .16s ease,box-shadow .16s ease,transform .1s ease}",
    ".cnfb-btn:hover{background:var(--brand-soft,#e6f4f1);box-shadow:0 5px 18px rgba(23,25,31,.14)}",
    ".cnfb-btn:active{transform:translateY(1px)}",

    /* 遮罩 */
    ".cnfb-mask{position:fixed;inset:0;background:rgba(23,25,31,.42);display:flex;align-items:center;",
    "justify-content:center;z-index:2147483000;padding:16px;animation:cnfb-fade .16s ease-out}",
    "@keyframes cnfb-fade{from{opacity:0}to{opacity:1}}",
    "@keyframes cnfb-pop{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:none}}",

    /* 弹窗本体 */
    ".cnfb-box{background:var(--bg-elev,#fff);color:var(--text,#17191f);width:460px;max-width:100%;",
    "border-radius:16px;padding:22px;border:1px solid var(--line,#e3e6ed);max-height:88vh;overflow:auto;",
    "font-family:var(--font,-apple-system,\"Segoe UI\",\"PingFang SC\",\"Microsoft YaHei\",sans-serif);",
    "font-size:14px;line-height:1.5;box-shadow:0 24px 64px rgba(23,25,31,.22);",
    "animation:cnfb-pop .18s ease-out}",

    ".cnfb-title{font-size:17px;font-weight:600;margin:0 0 4px;letter-spacing:-.01em}",
    ".cnfb-sub{font-size:12px;color:var(--muted,#5c6370);margin:0 0 16px;line-height:1.6}",
    ".cnfb-label{display:block;font-size:12px;color:var(--muted,#5c6370);margin-bottom:6px}",

    ".cnfb-input{width:100%;padding:9px 11px;background:var(--bg-muted,#eef0f3);",
    "border:1px solid var(--line,#e3e6ed);border-radius:10px;color:var(--text,#17191f);",
    "font-size:14px;font-family:inherit;box-sizing:border-box;margin-bottom:14px;",
    "transition:border-color .16s ease,background .16s ease,box-shadow .16s ease}",
    ".cnfb-input::placeholder{color:var(--muted,#5c6370);opacity:.7}",
    ".cnfb-input:focus{outline:none;border-color:var(--cnfb-accent, var(--brand, #0f6e62));background:var(--bg-elev,#fff);",
    "box-shadow:0 0 0 3px var(--brand-soft,#e6f4f1)}",
    "textarea.cnfb-input{resize:vertical;min-height:96px;line-height:1.6}",

    ".cnfb-types{display:flex;gap:8px;margin-bottom:14px}",
    ".cnfb-type{flex:1;padding:8px 0;border-radius:10px;cursor:pointer;font-size:13px;font-family:inherit;",
    "border:1px solid var(--line,#e3e6ed);background:var(--bg-muted,#eef0f3);color:var(--muted,#5c6370);",
    "transition:background .16s ease,color .16s ease,border-color .16s ease}",
    ".cnfb-type:hover{border-color:var(--cnfb-accent, var(--brand, #0f6e62));color:var(--cnfb-accent, var(--brand, #0f6e62))}",
    ".cnfb-type.on{background:var(--cnfb-accent, var(--brand, #0f6e62));border-color:var(--cnfb-accent, var(--brand, #0f6e62));",
    "color:var(--on-brand,#fff);font-weight:500}",

    ".cnfb-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:4px}",
    ".cnfb-cancel{padding:8px 16px;background:transparent;border:1px solid var(--line,#e3e6ed);",
    "border-radius:10px;color:var(--muted,#5c6370);cursor:pointer;font-size:13px;font-family:inherit;",
    "transition:border-color .16s ease,color .16s ease}",
    ".cnfb-cancel:hover{border-color:var(--text,#17191f);color:var(--text,#17191f)}",
    ".cnfb-submit{padding:8px 18px;background:var(--cnfb-accent, var(--brand, #0f6e62));border:1px solid transparent;",
    "border-radius:10px;color:var(--on-brand,#fff);cursor:pointer;font-size:13px;font-family:inherit;",
    "font-weight:500;transition:background .16s ease,opacity .16s ease}",
    ".cnfb-submit:hover{background:var(--brand-strong,#0c574e)}",
    ".cnfb-submit:disabled{opacity:.55;cursor:default;background:var(--cnfb-accent, var(--brand, #0f6e62))}",

    /* 轻提示 */
    ".cnfb-toast{position:fixed;left:50%;bottom:96px;transform:translateX(-50%);",
    "background:var(--cnfb-accent, var(--brand, #0f6e62));color:var(--on-brand,#fff);padding:9px 16px;border-radius:10px;",
    "font-size:13px;line-height:1.4;z-index:2147483001;max-width:82vw;text-align:center;",
    "box-shadow:0 8px 28px rgba(23,25,31,.24);transition:opacity .2s ease;opacity:0;pointer-events:none;",
    "font-family:var(--font,-apple-system,\"Segoe UI\",\"PingFang SC\",\"Microsoft YaHei\",sans-serif)}",

    "@media (max-width:480px){.cnfb-box{padding:18px;border-radius:14px}.cnfb-title{font-size:16px}}",

    /* 打印卷面时入口与浮层必须消失，否则会跟着题目一起印到纸上 */
    "@media print{.cnfb-btn,.cnfb-mask,.cnfb-toast{display:none!important}}",
  ].join("\n");

  var toastEl = null;

  function ensureStyle() {
    if (document.getElementById("cnfb-style")) return;
    var st = document.createElement("style");
    st.id = "cnfb-style";
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }

  // 主色：只有显式传 accent 时才往 body 写变量。没传就什么都不写，
  // 让样式里的 var(--cnfb-accent, var(--brand, #0f6e62)) 直接落到站点主色。
  // 早先写法是把 "var(--brand,…)" 这个字符串塞进自定义属性，部分 webview
  // 内核对「自定义属性值里再套 var()」解析不稳，表现是按钮退化成灰边框灰字。
  function applyAccent() {
    if (!CFG.accent) return;
    var root = document.body || document.documentElement;
    root.style.setProperty("--cnfb-accent", CFG.accent);
  }

  function el(tag, cls, attrs) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function toast(msg, ms) {
    ensureStyle();
    if (!toastEl) {
      toastEl = el("div", "cnfb-toast");
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    // 强制重排后再提不透明度，避免连点时动画不重放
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
    ensureStyle();
    applyAccent();

    var mask = el("div", "cnfb-mask");
    var box = el("div", "cnfb-box", { role: "dialog", "aria-modal": "true", "aria-label": "提交反馈" });

    var h = el("div", "cnfb-title");
    h.textContent = "提交反馈";
    var sub = el("div", "cnfb-sub");
    sub.textContent = CFG.privacy || "反馈会提交到开发者服务器，请勿填写密码等敏感信息。";

    var lbType = el("label", "cnfb-label");
    lbType.textContent = "类型";
    var typeWrap = el("div", "cnfb-types");

    var lbTitle = el("label", "cnfb-label", { for: "cnfb-title-input" });
    lbTitle.textContent = "标题";
    var inTitle = el("input", "cnfb-input", {
      id: "cnfb-title-input", maxlength: "120", placeholder: "一句话描述",
    });

    var lbContent = el("label", "cnfb-label", { for: "cnfb-content-input" });
    lbContent.textContent = "详细描述";
    var inContent = el("textarea", "cnfb-input", {
      id: "cnfb-content-input", rows: "5", maxlength: "5000",
      placeholder: "发生了什么 / 你期望怎样",
    });

    var lbContact = el("label", "cnfb-label", { for: "cnfb-contact-input" });
    lbContact.textContent = "联系方式（选填）";
    var inContact = el("input", "cnfb-input", {
      id: "cnfb-contact-input", maxlength: "120", placeholder: "邮箱 / IM，方便回复你",
    });

    // 蜜罐字段：正常人看不见也不会填
    var honey = el("input", null, {
      type: "text", tabindex: "-1", autocomplete: "off", "aria-hidden": "true",
    });
    honey.style.cssText = "position:absolute;left:-9999px;width:1px;height:1px;opacity:0";

    var actions = el("div", "cnfb-actions");
    var btnCancel = el("button", "cnfb-cancel");
    btnCancel.textContent = "取消";
    var btnSubmit = el("button", "cnfb-submit");
    btnSubmit.textContent = "提交";
    actions.appendChild(btnCancel);
    actions.appendChild(btnSubmit);

    [h, sub, lbType, typeWrap, lbTitle, inTitle, lbContent, inContent,
      lbContact, inContact, honey, actions].forEach(function (n) { box.appendChild(n); });

    mask.appendChild(box);
    document.body.appendChild(mask);

    // 类型选择
    var types = [
      { v: "issue", t: "问题" },
      { v: "suggestion", t: "建议" },
      { v: "experience", t: "体验" },
    ];
    var chosen = "issue";
    types.forEach(function (tp, i) {
      var b = el("button", i === 0 ? "cnfb-type on" : "cnfb-type");
      b.type = "button";
      b.textContent = tp.t;
      b.onclick = function () {
        chosen = tp.v;
        Array.prototype.forEach.call(typeWrap.children, function (c, ci) {
          c.className = ci === i ? "cnfb-type on" : "cnfb-type";
        });
      };
      typeWrap.appendChild(b);
    });

    function close() { mask.remove(); }
    btnCancel.onclick = close;
    mask.addEventListener("click", function (e) { if (e.target === mask) close(); });

    btnSubmit.onclick = function () {
      var title = inTitle.value.trim();
      var content = inContent.value.trim();
      var contact = inContact.value.trim();
      var honeypot = honey.value;

      if (!title) { toast("请填写标题"); return; }
      if (!content) { toast("请填写详细描述"); return; }

      btnSubmit.disabled = true;
      btnSubmit.textContent = "提交中…";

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
        btnSubmit.disabled = false;
        btnSubmit.textContent = "提交";
        toast("提交失败，请稍后重试");
      });
    };

    setTimeout(function () { inTitle.focus(); }, 50);
  }

  function buildButton() {
    ensureStyle();
    applyAccent();
    var b = el("button", "cnfb-btn");
    b.type = "button";
    if (CFG.position === "left") {
      b.style.left = "24px";
    } else {
      b.style.right = "24px";
    }
    var icon = el("span");
    icon.textContent = "✎";
    icon.style.fontSize = "15px";
    icon.style.lineHeight = "1";
    b.appendChild(icon);
    b.appendChild(document.createTextNode(" 反馈"));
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
        accent: s.getAttribute("data-accent") || "",
        privacy: s.getAttribute("data-privacy") || "",
      });
    }
  })();
})();
