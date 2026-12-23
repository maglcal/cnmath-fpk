#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从上游快照组装 app/www/：只搬运行时文件，按授权条件 1–7 做确定性裁剪与覆盖。

原则：
- 每个裁剪锚点都必须命中，命中不到直接 FAIL（上游一改就暴露，绝不静默漏过）。
- 上游源码只读，改造全在 overlay/ 覆盖层。
- 输出全部强制 LF。
用法：python tools/build_site.py --upstream DIR --root ROOT [--build-id ID] [--stats-config FILE]
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
import time
from pathlib import Path

RUNTIME_FILES = [
    'index.html',
    'explore/index.html', 'explore/app.js',
    'diagnose/index.html', 'diagnose/engine.js', 'diagnose/app.js',
    'diagnose/share.js', 'diagnose/style.css',
    'children/index.html', 'children/history.html', 'children/page.js',
    'children/history.js', 'children/children.css',
    'wrongbook/index.html', 'wrongbook/wrongbook.js', 'wrongbook/wrongbook.css',
    'finals/index.html', 'finals/finals.js', 'finals/finals.css',
    'english/index.html', 'english/app.js', 'english/scenes.js', 'english/style.css',
]
# 与 sync_data.py 的 DATA_FILES / DATA_DIRS 保持一致（新引擎实际 fetch 的数据）
DATA_FILES = [
    'topics.json', 'dependencies.json', 'id-aliases.json',
    'cn-curriculum-standards.json', 'questions.json',
]
DATA_DIRS = ['questions', 'mappings', 'english']
HTML_PAGES = [
    'index.html', 'explore/index.html', 'diagnose/index.html',
    'children/index.html', 'children/history.html', 'wrongbook/index.html',
    'finals/index.html', 'english/index.html',
]

errors = []


def need(cond, msg):
    if not cond:
        errors.append(msg)


def patch(text, pattern, repl, label, count=1, flags=0):
    """替换并断言命中次数；0 次或次数不符都记 FAIL。"""
    new, n = re.subn(pattern, repl, text, count=0, flags=flags)
    if n != count:
        errors.append('裁剪锚点 [%s] 命中 %d 次，预期 %d 次' % (label, n, count))
    return new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--upstream', required=True)
    ap.add_argument('--build-id', default='local',
                    help='测试构建序号（如 0.1.0.10），打到关于页版本戳')
    ap.add_argument('--build-label', default='测试构建',
                    help='版本戳构建类型标签（测试构建 / 正式版）')
    ap.add_argument('--stats-config', default=None,
                    help='私有 stats-endpoint.js；不传则不注入，产物零统计请求')
    args = ap.parse_args()

    root = Path(args.root)
    src = Path(args.upstream)
    out = root / 'app/www'
    overlay = root / 'overlay'

    need(src.is_dir(), '上游目录不存在: %s' % src)
    need((src / 'LICENSE').is_file(), '上游 LICENSE 缺失')
    need((root / 'UPSTREAM_COMMIT').is_file(), 'UPSTREAM_COMMIT 缺失')
    need((root / 'UPSTREAM_DATA_COMMIT').is_file(), 'UPSTREAM_DATA_COMMIT 缺失'
         '（上游 2026-11-25 拆分后走双轨：站点源冻结 + 数据经 tools/sync_data.py 同步）')
    if errors:
        return report()

    commit = (root / 'UPSTREAM_COMMIT').read_text(encoding='utf-8').strip()
    data_commit = (root / 'UPSTREAM_DATA_COMMIT').read_text(encoding='utf-8').strip()
    head = ''
    try:
        import subprocess
        head = subprocess.check_output(['git', '-C', str(src), 'rev-parse', 'HEAD'],
                                      text=True).strip()
    except Exception as e:
        errors.append('无法读取上游 HEAD: %s' % e)
    if head:
        # 拆分后快照 HEAD 停在 data-sync 同步链上（站点基线 + 数据覆盖 commit），
        # 不再要求 HEAD == 站点 commit，改为三条结构校验：
        st = subprocess.run(['git', '-C', str(src), 'status', '--porcelain'],
                            capture_output=True, text=True)
        need(not st.stdout.strip(),
             '快照工作树有未提交改动，构建必须基于干净的同步 commit:\n%s' % st.stdout.strip()[:400])
        anc = subprocess.run(['git', '-C', str(src), 'merge-base', '--is-ancestor', commit, head],
                             capture_output=True)
        need(anc.returncode == 0,
             '快照 HEAD(%s) 不包含站点基线 UPSTREAM_COMMIT(%s)' % (head[:8], commit[:8]))
        # 数据同步点在 origin/main 上、不在本地 data-sync 链上，不能用祖先关系校验；
        # 改为实质校验：快照 HEAD 中各数据 blob/tree 必须与数据同步点逐一一致。
        for name in DATA_FILES:
            b1 = subprocess.run(['git', '-C', str(src), 'rev-parse', 'HEAD:data/%s' % name],
                                capture_output=True, text=True)
            b2 = subprocess.run(['git', '-C', str(src), 'rev-parse', '%s:data/%s' % (data_commit, name)],
                                capture_output=True, text=True)
            need(b1.returncode == 0, '快照 HEAD 缺少 data/%s' % name)
            need(b2.returncode == 0,
                 '数据同步点 %s 不在快照仓对象库中，先在快照仓 git fetch origin' % data_commit[:8])
            if b1.returncode == 0 and b2.returncode == 0:
                need(b1.stdout.strip() == b2.stdout.strip(),
                     'data/%s 与数据同步点 %s 不一致（快照被改动或 UPSTREAM_DATA_COMMIT 过期）'
                     % (name, data_commit[:8]))
        for d in DATA_DIRS:
            b1 = subprocess.run(['git', '-C', str(src), 'rev-parse', 'HEAD:data/%s' % d],
                                capture_output=True, text=True)
            b2 = subprocess.run(['git', '-C', str(src), 'rev-parse', '%s:data/%s' % (data_commit, d)],
                                capture_output=True, text=True)
            need(b1.returncode == 0, '快照 HEAD 缺少 data/%s/ 目录' % d)
            need(b2.returncode == 0,
                 '数据同步点 %s 缺少 data/%s/ 目录' % (data_commit[:8], d))
            if b1.returncode == 0 and b2.returncode == 0:
                need(b1.stdout.strip() == b2.stdout.strip(),
                     'data/%s/ 目录树与数据同步点 %s 不一致（快照被改动或白名单过期）'
                     % (d, data_commit[:8]))

    # 清场重建（app/www 是产物，非源码）
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # 1. 复制运行时文件（白名单，绝不整仓 cp）
    for rel in RUNTIME_FILES:
        s = src / rel
        need(s.is_file(), '运行时文件缺失: %s' % rel)
        if s.is_file():
            d = out / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)

    # 2. assets/：整目录搬，随后删 PWA/推广/赞助相关
    shutil.copytree(src / 'assets', out / 'assets')
    for rel in ['assets/pwa.js', 'assets/pwa.css', 'assets/kp.css',
                'assets/stats-config.js', 'assets/stats.js', 'assets/og-cover.jpg']:
        p = out / rel
        if p.exists():
            p.unlink()
    for rel in ['assets/sponsor', 'assets/icons']:
        p = out / rel
        if p.exists():
            shutil.rmtree(p)

    # 3. 数据：平文件白名单（questions.json 单文件不进产物——新版运行时全部读
    #    data/questions/<学科>.json 拆分，全量只在构建期抽 figures 用）+ 目录白名单
    (out / 'data').mkdir(parents=True, exist_ok=True)
    for name in DATA_FILES:
        if name == 'questions.json':
            continue
        s = src / 'data' / name
        need(s.is_file(), '数据文件缺失: data/%s' % name)
        if s.is_file():
            shutil.copy2(s, out / 'data' / name)
    for d in DATA_DIRS:
        s = src / 'data' / d
        need(s.is_dir(), '数据目录缺失: data/%s/' % d)
        if s.is_dir():
            shutil.copytree(s, out / 'data' / d, dirs_exist_ok=True)

    # 3.5 图示索引 figures.json：错题本按 qid 取题干图 / 选项图。
    #     错题快照刻意不存图（localStorage 单桶 300 条 × 最大 33KB 图必顶爆配额，
    #     写失败连错题本身都记不进去），改在构建期从上游全量题库抽一份只含图的
    #     轻量索引，错题本页懒加载。产物不再带全量 questions.json（新版运行时
    #     全部读拆分题库），抽图源改读快照仓上游全量（上游双写期仍在）。
    qpath = src / 'data' / 'questions.json'
    figs = {}
    if qpath.is_file():
        try:
            bank = json.loads(qpath.read_text(encoding='utf-8'))
            for q in (bank if isinstance(bank, list) else (bank.get('questions') or [])):
                if not isinstance(q, dict) or not q.get('id'):
                    continue
                e = {}
                if isinstance(q.get('figure'), str) and q['figure']:
                    e['f'] = q['figure']
                cf = {}
                for ch in (q.get('choices') or []):
                    if isinstance(ch, dict) and ch.get('figure') and ch.get('key') is not None:
                        cf[str(ch['key'])] = ch['figure']
                if cf:
                    e['c'] = cf
                if q.get('hideChoiceText'):
                    e['h'] = 1
                if e:
                    figs[str(q['id'])] = e
        except Exception as ex:
            errors.append('figures.json 生成失败: %s' % ex)
    need(figs, 'figures.json 生成为空（题库应含图题，题库结构变了？）')
    if figs:
        (out / 'data' / 'figures.json').write_text(
            json.dumps(figs, ensure_ascii=False, separators=(',', ':')) + '\n',
            encoding='utf-8', newline='\n')
        print('[site] 图示索引 %d 题，%.2f MB' % (
            len(figs), (out / 'data' / 'figures.json').stat().st_size / 1024 / 1024))

    # 4. 逐页裁剪 + 注入
    for rel in HTML_PAGES:
        p = out / rel
        if not p.is_file():
            continue
        t = p.read_text(encoding='utf-8')
        prefix = '' if '/' not in rel else '../'

        # 4.1 禁 PWA：manifest / pwa.css / pwa.js / apple-touch-icon
        t = patch(t, r'\s*<link rel="manifest"[^>]*>\s*', '\n', rel + ' manifest', 1)
        t = patch(t, r'\s*<link rel="stylesheet" href="[^"]*pwa\.css">\s*', '\n', rel + ' pwa.css', 1)
        t = patch(t, r'\s*<script src="[^"]*pwa\.js"></script>\s*', '\n', rel + ' pwa.js', 1)
        t = re.sub(r'\s*<link rel="apple-touch-icon"[^>]*>\s*', '\n', t)

        # 4.2 移除商品推广 / 知识点索引 / 第三方搜索入口
        t = patch(t, r'\s*<a class="nav-link" href="[^"]*goods/">学习好物</a>', '', rel + ' nav goods', 1)
        # kp 入口只存在于首页与知识图谱页；其余页必须确认「本来就没有」，防止上游新增
        kp_expect = 1 if rel in ('index.html', 'explore/index.html') else 0
        t = patch(t, r'\s*<a class="nav-link" href="[^"]*kp/">知识点索引</a>', '',
                  rel + ' nav kp', kp_expect)
        t = patch(t, r'\s*<a class="btn btn-lg" href="[^"]*goods/">学习好物</a>', '',
                  rel + ' hero goods', 0)
        # 注：上游 pre-split 已自行删除首页 hero 导流大按钮，预期 0——若命中 1 说明
        # 导流回归，FAIL-LOUD 触发人工确认（届时应裁掉而非放行）。
        t = patch(t, r'\s*<a class="nav-link resource-search-btn"[\s\S]*?</a>', '',
                  rel + ' 资源搜索', 1 if rel == 'index.html' else 0)
        t = patch(t, r'\s*<a class="iq-card"[\s\S]*?</a>', '',
                  rel + ' 智商测试卡', 1 if rel == 'index.html' else 0)
        t = patch(t, r'\s*<a class="top-banner"[^>]*>[\s\S]*?</a>', '',
                  rel + ' 顶部导流横幅', 1)
        need('iq-card' not in t, rel + ' 智商测试卡未清干净')
        need('top-banner' not in t, rel + ' 顶部导流横幅未清干净')

        # 4.3 OG / Twitter 外链元信息（指向作者站点，属导流）
        t = re.sub(r'\s*<meta (?:property="og:|name="twitter:)[^>]*>', '', t)
        # 域名检查必须放在 OG 清理之后；此处页面不得出现任何第三方站点地址
        need('pansgo.com' not in t, rel + ' 仍含第三方域名')

        # 4.4 注入统计端点配置（仅当构建时给了私有配置）
        if args.stats_config:
            t = patch(t, r'(\s*<script src="[^"]*stats-config\.js"></script>)',
                      '\n<script src="%sassets/stats-endpoint.js"></script>\\1' % prefix,
                      rel + ' 注入端点', 1)

        # 4.5 footer 注入「关于 / 改动清单」入口
        footer = ('<footer class="site-footer">\n  <p>'
                  '<a href="%sABOUT-NAS.html">关于 / 数据来源</a> · '
                  '<a href="%sCHANGES.html">改动清单</a> · '
                  '<a href="https://github.com/xiaoyang111222/cn-math-taxonomy/issues/new/choose">提交 Issue</a>'
                  '</p>' % (prefix, prefix))
        t = patch(t, r'<footer class="site-footer">[\s\S]*?</footer>', footer + '\n</footer>',
                  rel + ' footer', 1)

        # 4.6 云同步文案改本地：裁掉 account/sync 后「登录后同步到云端」不成立，
        #     留着就是误导（点了没入口、说了不生效）。children 页由 7.1.2 单独处理。
        copy_fix = {
            'english/index.html': (
                '不登录时进度只存在这台浏览器；登录账号（可选）后会同步到云端。',
                '进度只存在这台浏览器，不上传。'),
            'wrongbook/index.html': (
                '不登录时数据只留在这台浏览器，不会上传；登录账号（可选）后才同步到云端。',
                '数据只留在这台浏览器，不会上传。'),
            'finals/index.html': (
                '不登录时计划只存在这台浏览器，不会上传；登录账号（可选）后才同步到云端。',
                '计划只存在这台浏览器，不会上传。'),
        }
        if rel in copy_fix:
            old_c, new_c = copy_fix[rel]
            t = patch(t, re.escape(old_c), lambda m: new_c, rel + ' 云同步文案', 1)

        p.write_text(t, encoding='utf-8', newline='\n')

    # 5. 诊断页：移除第三方导流提示
    dj = out / 'diagnose/app.js'
    if dj.is_file():
        t = dj.read_text(encoding='utf-8')
        t = patch(t, r"\s*page\.append\(h\('p', \{ class: 'iq-line'[\s\S]*?\}\)\)\);",
                  '', 'diagnose iq-line', 1)
        dj.write_text(t, encoding='utf-8', newline='\n')

    # 6. 分享图：二维码指向作者站点 → 改为本地说明，不出外网
    sh = out / 'diagnose/share.js'
    if sh.is_file():
        t = sh.read_text(encoding='utf-8')
        t = patch(t, r"var SHARE_URL = 'https://math\.pansgo\.com/\?from=share';",
                  "var SHARE_URL = '';  // 本地离线版：不生成指向外部站点的二维码",
                  'share SHARE_URL', 1)
        t = patch(t, r'\s*drawQr\(ctx, SHARE_URL, qrX, qrY, qrSize\);',
                  "\n    ctx.fillStyle = '#0f766e';\n"
                  "    ctx.font = font(700, 40);\n"
                  "    ctx.textAlign = 'center';\n"
                  "    ctx.fillText('本地离线版', qrX + qrSize / 2, qrY + qrSize / 2);\n"
                  "    ctx.textAlign = 'left';",
                  'share drawQr', 1)
        t = patch(t, r"ctx\.fillText\('扫码打开本站', qrX \+ qrSize \+ 48, qrY \+ qrSize / 2 - 8\);",
                  "ctx.fillText('数据留在本机', qrX + qrSize + 48, qrY + qrSize / 2 - 8);",
                  'share 扫码文案', 1)
        sh.write_text(t, encoding='utf-8', newline='\n')

    # 5.5 诊断页：试卷回录后直接出报告（?from=paper&subject=xxx）。
    #     不改引擎/源逻辑，仅在 init() 无 target 参数时插入一条恢复分支；
    #     只有带 from=paper 且 localStorage 存档存在才触发，其它入口行为不变。
    #     回录的会话里答错的题在引擎里处于「待确认」态，render() 会经 nextItem()
    #     再追问一道巩固题——但线下做题的结果就是终态，不该被反复追问。
    #     故这里直接 renderResult()：summarize 会把待确认的错题按 weak 计入报告，
    #     且 renderResult 内嵌 saveToChild/noteBlind，档案/盲区联动照常。
    dj = out / 'diagnose/app.js'
    if dj.is_file():
        t = dj.read_text(encoding='utf-8')
        t = patch(t,
                  r"(    renderStart\(\);\n  \}\n\n  document\.addEventListener)",
                  "    if (params.get('from') === 'paper') {\n"
                  "      const saved = lsGet(sessionKey());\n"
                  "      if (saved && restoreSession(saved)) { renderResult(); return; }\n"
                  "    }\n"
                  "\\1",
                  'diagnose 试卷回录恢复', 1)
        dj.write_text(t, encoding='utf-8', newline='\n')

    # 5.6 错题本图示（2026-12-17）：错题快照只存文本不存图（见 3.5），页面在有错题时
    #     懒加载 data/figures.json 按 qid 补图——题干图 + 选项图；hideChoiceText 的题
    #     选项只显字母不显文字（与诊断页 / 试卷一致，防打印练习页泄答案）。
    #     figureEl 白名单与诊断页 figureEl 逐字一致；三个 JS 锚点 + 一个样式锚点全 FAIL-LOUD。
    wb = out / 'wrongbook' / 'wrongbook.js'
    if wb.is_file():
        t = wb.read_text(encoding='utf-8')

        # (a) 图素渲染白名单 + 懒加载状态机（挂在 subjectName 之后，el() 已在其前定义）
        anchor_a = "  function subjectName(key) { return SUBJECT_NAME[key] || key || '数学'; }"
        code_a = anchor_a + r'''
  var figs = null;      // null=未加载；{}=已加载（没有图或加载失败）
  var figsBusy = false;
  function figureEl(svg) {
    if (typeof svg !== 'string' || svg.indexOf('<svg') !== 0) return null;
    if (/<\s*script|foreignObject|<\s*image\b|https?:\/\//i.test(svg.replace('xmlns="http://www.w3.org/2000/svg"', ''))) return null;
    var wrap = el('div', 'q-figure');
    wrap.innerHTML = svg;
    var node = wrap.querySelector('svg');
    if (!node) return null;
    node.setAttribute('role', 'img');
    node.setAttribute('aria-hidden', 'true');
    node.setAttribute('focusable', 'false');
    return wrap;
  }
  function ensureFigs() {
    if (figs || figsBusy) return;
    figsBusy = true;
    fetch('../data/figures.json')
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (d) {
        figsBusy = false;
        figs = (d && typeof d === 'object') ? d : {};
        render();
      });
  }'''
        t = patch(t, re.escape(anchor_a), lambda m: code_a, 'wrongbook 图示索引', 1)

        # (b) 题干图：题号/题干之后挂 .q-figure
        anchor_b1 = ('    art.appendChild(head);\n'
                     '\n'
                     '    if (e.choices && e.choices.length) {')
        code_b1 = ('    art.appendChild(head);\n'
                   '\n'
                   '    var fg = (figs && figs[e.qid]) || null;\n'
                   '    var sfig = fg ? figureEl(fg.f) : null;\n'
                   '    if (sfig) art.appendChild(sfig);\n'
                   '\n'
                   '    if (e.choices && e.choices.length) {')
        t = patch(t, re.escape(anchor_b1), lambda m: code_b1, 'wrongbook 题干图', 1)

        # (c) 选项图：hideChoiceText 的题选项只显字母（文字会直接泄答案）
        anchor_b2 = ("      e.choices.forEach(function (c) { ul.appendChild(el('li', null, "
                     "c.key + '. ' + c.text)); });")
        code_b2 = ("      var hideT = !!(fg && fg.h);\n"
                   "      e.choices.forEach(function (c) {\n"
                   "        var li = el('li', null, hideT ? c.key + '.' : c.key + '. ' + c.text);\n"
                   "        var cfig = fg && fg.c ? figureEl(fg.c[c.key]) : null;\n"
                   "        if (cfig) li.appendChild(cfig);\n"
                   "        ul.appendChild(li);\n"
                   "      });")
        t = patch(t, re.escape(anchor_b2), lambda m: code_b2, 'wrongbook 选项图', 1)

        # (d) 懒加载触发点：空本 early-return 之后（只有真有错题才拉 figures.json）
        anchor_c = '    var subjects = [];'
        code_c = ('    ensureFigs();   // 有错题才懒加载图示索引；到位后自动重渲染补图\n'
                  + anchor_c)
        t = patch(t, re.escape(anchor_c), lambda m: code_c, 'wrongbook 懒加载触发', 1)

        wb.write_text(t, encoding='utf-8', newline='\n')

    # (e) 图示限宽：site.css 的 .q-figure svg 宽度跟容器走（上限 440px），在错题本里
    #     题干图会撑到 440×334、选项图拉成大饼；多轮收窄后定格题干 190×140、
    #     选项 100×60（用户 2026-12-17 逐轮指定，选项图 100×60 为用户点名尺寸）。
    wcss = out / 'wrongbook' / 'wrongbook.css'
    if wcss.is_file():
        t = wcss.read_text(encoding='utf-8')
        anchor_d = '.wb-choices li { margin: 3px 0; overflow-wrap: anywhere; }'
        code_d = (anchor_d +
                  '\n.wb-card > .q-figure { margin: 8px 0 4px; }'
                  '\n.wb-card > .q-figure svg { max-width: 190px; max-height: 140px; }'
                  '\n.wb-choices .q-figure { margin: 4px 0 4px; }'
                  '\n.wb-choices .q-figure svg { max-width: 100px; max-height: 60px; }')
        t = patch(t, re.escape(anchor_d), lambda m: code_d, 'wrongbook 图示样式', 1)
        wcss.write_text(t, encoding='utf-8', newline='\n')

    # 7. 覆盖层：纯本地事件钩子、统计适配、关于页、改动清单、许可全文
    shutil.copy2(overlay / 'assets/stats.js', out / 'assets/stats.js')
    shutil.copy2(overlay / 'assets/stats-config.js', out / 'assets/stats-config.js')
    shutil.copy2(overlay / 'assets/update-check.js', out / 'assets/update-check.js')
    shutil.copy2(overlay / 'ABOUT-NAS.html', out / 'ABOUT-NAS.html')
    shutil.copy2(overlay / 'CHANGES.html', out / 'CHANGES.html')

    # 7.0.1 裁掉云端账号/同步（合规红线）：account.js 直连 api.math.pansgo.com
    #      （verify_grant 条件 1 外部引用 + 零联网原则），sync.js 依赖其登录态。
    #      页面 script 标签一并裁除，否则 check_refs 引用完整性 FAIL。
    #      activity.js（本地打卡）、edition.js（本地映射投影）、english.js 保留。
    for rel in ('assets/account.js', 'assets/sync.js'):
        p = out / rel
        if p.exists():
            p.unlink()
    for rel in HTML_PAGES:
        p = out / rel
        if not p.is_file():
            continue
        t = p.read_text(encoding='utf-8')
        for name in ('account', 'sync'):
            n = 1 if ('assets/%s.js' % name) in t else 0
            t = patch(t, r'\s*<script src="[^"]*assets/%s\.js"></script>' % name,
                      '', rel + ' 裁 ' + name, n)
        p.write_text(t, encoding='utf-8', newline='\n')

    # 7.1 试卷模块（0.1.4 新增，纯本地零外部请求）：独立页 + 工具脚本
    need((overlay / 'paper/index.html').is_file(), 'overlay/paper/index.html 缺失')
    need((overlay / 'assets/paper-tools.js').is_file(), 'overlay/assets/paper-tools.js 缺失')
    (out / 'paper').mkdir(parents=True, exist_ok=True)
    shutil.copy2(overlay / 'paper/index.html', out / 'paper/index.html')
    shutil.copy2(overlay / 'assets/paper-tools.js', out / 'assets/paper-tools.js')

    # 7.1.1 孩子档案同步层（0.1.4 测试版新增，可选开启的 NAS 本地档案存储）：
    #      复制脚本并在每个加载 children.js 的页面紧随其后注入，保证：
    #      ① 未开启开关时脚本零请求；② 已开启时先合并服务器档案，再让页面脚本渲染。
    cs_src = overlay / 'assets/children-sync.js'
    need(cs_src.is_file(), 'overlay/assets/children-sync.js 缺失（可选 NAS 本地档案存储）')
    if cs_src.is_file():
        shutil.copy2(cs_src, out / 'assets/children-sync.js')
        cs_hash = hashlib.sha256(cs_src.read_bytes()).hexdigest()[:8]
        child_pages = HTML_PAGES + ['paper/index.html']
        for rel in child_pages:
            p = out / rel
            if not p.is_file():
                continue
            t = p.read_text(encoding='utf-8')
            if 'assets/children.js' not in t:
                continue
            prefix = '' if '/' not in rel else '../'
            t = patch(t, r'(<script src="(?:\.\./)?assets/children\.js"></script>)',
                      '\\1\n<script src="' + prefix + 'assets/children-sync.js?v=' + cs_hash + '"></script>',
                      rel + ' 档案同步层', 1)
            p.write_text(t, encoding='utf-8', newline='\n')

    # 7.1.2 档案页底部说明同步改为「默认浏览器本地 + 可选 NAS 本地副本」。
    ck = out / 'children/index.html'
    if ck.is_file():
        t = ck.read_text(encoding='utf-8')
        old_note = ('<p class="muted small kid-note">档案和诊断记录默认只保存在当前浏览器中，不登录就不会上传；'
                    '登录账号（可选，邮箱验证码）后才会同步到云端，方便换设备。清除浏览器数据或更换设备前，仍建议先导出备份。</p>')
        new_note = ('<p class="muted small kid-note">档案和诊断记录默认保存在当前浏览器中，不上传，也没有账号；'
                    '可在上方主动开启「保存到 NAS 本地」，按当前飞牛账号保存一份副本到 NAS 应用数据目录，'
                    '未开启时不会向服务器读写。清除浏览器数据或更换设备前，建议先导出备份。</p>')
        t = patch(t, re.escape(old_note), lambda m: new_note, 'children 底部说明', 1)
        ck.write_text(t, encoding='utf-8', newline='\n')

    # 7.2 顶层导航注入「试卷」入口：锚点用全站统一的「关于」外链（7 页逐字一致），
    #     在其前面插一条本地链接。命中 1 次，FAIL-LOUD。paper/index.html 自带导航不注入。
    nav_anchor = r'(<a class="nav-link" href="https://github\.com/xiaoyang111222/cn-math-taxonomy")'
    for rel in HTML_PAGES:
        p = out / rel
        if not p.is_file():
            continue
        t = p.read_text(encoding='utf-8')
        prefix = '' if '/' not in rel else '../'
        t = patch(t, nav_anchor,
                  '<a class="nav-link" href="%spaper/">试卷</a>\n      \\1' % prefix,
                  rel + ' 试卷导航', 1)
        p.write_text(t, encoding='utf-8', newline='\n')

    # 7.3 反馈中心 SDK（用户主动点击提交，非自动外发；端点由 data-endpoint 提供，
    #     fetch(url 变量形式，不触发 check_c1 的字面量扫描）。复制 SDK 到产物，并给
    #     全部功能页注入 script 标签。锚点 </body> 逐页命中 1 次，FAIL-LOUD。
    #     注意：必须写进构建链，而非裸改 app/www —— 后者每次 build.sh 清场会被抹掉。
    fb_src = overlay / 'assets/feedback-sdk.js'
    need(fb_src.is_file(), 'overlay/assets/feedback-sdk.js 缺失（反馈接入）')
    if fb_src.is_file():
        shutil.copy2(fb_src, out / 'assets/feedback-sdk.js')
    # 静态 JS 走 max-age=3600，改了内容浏览器也拿不到新版（升级后仍跑缓存里的旧文件）。
    # 给 URL 挂内容指纹改缓存键：文件一变指纹就变，升级后必然重新拉取。
    # check_refs 解析前会剥掉 ?query，CGI 也按 REQUEST_URI 去 query 找文件，两边都安全。
    fb_hash = hashlib.sha256(fb_src.read_bytes()).hexdigest()[:8]
    fb_pages = HTML_PAGES + ['paper/index.html']
    fb_tag = ('<!-- feedback-sdk -->\n'
              '<script src="{p}assets/feedback-sdk.js?v=' + fb_hash + '"\n'
              '        data-endpoint="https://issue.imin.cc"\n'
              '        data-plugin="cn-math-taxonomy"\n'
              '        data-version="{v}"\n'
              '        data-privacy="反馈会提交到开发者服务器。请勿填写孩子姓名、学校、成绩等任何个人信息。"></script>\n')
    mv = re.search(r'^version=([^\s]+)', (root / 'manifest').read_text(encoding='utf-8'), re.M)
    fb_ver = mv.group(1).strip() if mv else ''
    for rel in fb_pages:
        p = out / rel
        if not p.is_file():
            continue
        t = p.read_text(encoding='utf-8')
        prefix = '' if '/' not in rel else '../'
        tag = fb_tag.format(p=prefix, v=fb_ver)
        t = patch(t, r'</body>', tag + '</body>', rel + ' 反馈SDK', 1)
        p.write_text(t, encoding='utf-8', newline='\n')

    # 7.5 关于页版本戳：应用版本 / 测试构建号 / 上游快照 / 构建日期，构建时自动打戳。
    # 占位符不许流入产物（verify_grant 断言 {{ 已清零），源页缺占位同样 FAIL。
    mf = (root / 'manifest').read_text(encoding='utf-8')
    mv = re.search(r'^version=(.+)$', mf, re.M)
    need(bool(mv), 'manifest 缺少 version=')
    about = out / 'ABOUT-NAS.html'
    at = about.read_text(encoding='utf-8')

    # 关于页「本版更新内容」：从 CHANGES.html 抽当前版本小节的条目，构建时生成。
    # 同源，不靠手抄 —— 否则每版要改两处，忘一处就是用户眼里「更新说明里什么都没写」。
    # 版本小节找不到直接 FAIL，不让空的更新说明随包发出去。
    ver = mv.group(1).strip() if mv else ''
    changes = (out / 'CHANGES.html').read_text(encoding='utf-8')
    sec = None
    # 测试迭代不升 manifest 版本号（用户规矩），只按 ver 抽会一直命中已发布的正式
    # 小节，测试改动在弹窗/关于页永远看不到。故测试构建优先按 BUILD_ID（0.1.5.1）
    # 找独立小节，找不到再回落 main-v{ver} / {ver}（正式发布走此路，行为不变）。
    pats = []
    bid = args.build_id.strip()
    if bid and not bid.startswith('main-v'):
        # 测试序号按需递增（0.1.5.1 → 0.1.5.2…），CHANGES 只有一条系列小节，
        # 按「ver.N」模式匹配而非精确 bid——否则重打包序号一变就静默回落到
        # 已发布的正式小节，测试改动在弹窗/关于页消失（0.1.5.2 实测踩中）。
        pats.append(r'<h2[^>]*>\s*' + re.escape(ver) + r'\.\d+(?![0-9.])[^<]*</h2>')
    pats += [r'<h2[^>]*>\s*main-v' + re.escape(ver) + r'(?![0-9.])[^<]*</h2>',
             r'<h2[^>]*>\s*' + re.escape(ver) + r'(?![0-9.])[^<]*</h2>']
    for pat in pats:
        m2 = re.search(pat, changes)
        if m2:
            sec = m2
            break
    need(sec is not None, 'CHANGES.html 找不到当前版本 %s / 构建 %s 的小节标题'
         % (ver, args.build_id))
    mc = re.search(r'<div class="card">(.*?)</div>', changes[sec.end():], re.S)
    need(mc is not None, 'CHANGES.html 版本 %s 小节缺少 card 内容' % ver)
    latest_lis = re.findall(r'<li>(.*?)</li>', mc.group(1), re.S)
    need(bool(latest_lis), 'CHANGES.html 版本 %s 小节没有任何 <li> 条目' % ver)
    latest_html = '\n'.join('      <li>%s</li>' % x.strip() for x in latest_lis)

    # 「最近更新」段（更新信息规范：凡界面显示更新内容必须尾附）。取 CHANGES.html
    # 顶部最近更新卡片的 <li>，与 whatsnew.js 弹窗共用同一抽取结果，不同源不手抄。
    m3 = re.search(r'<p><strong>最近更新</strong></p>\s*<ul>(.*?)</ul>', changes, re.S)
    need(m3 is not None, 'CHANGES.html 顶部缺少「最近更新」卡片')
    recent_lis = re.findall(r'<li>(.*?)</li>', m3.group(1), re.S) if m3 else []
    need(bool(recent_lis), '「最近更新」卡片没有任何 <li> 条目')

    for token, value in {
        '{{VER}}': ver,
        '{{LATEST_CHANGES}}': latest_html,
        '{{BUILD_ID}}': args.build_id,
        '{{BUILD_LABEL}}': args.build_label,
        '{{UPSTREAM7}}': commit[:7],
        '{{DATA_UPSTREAM7}}': data_commit[:7],
        '{{BUILD_DATE}}': time.strftime('%Y-%m-%d'),
    }.items():
        need(token in at, 'ABOUT-NAS.html 缺少版本戳占位 %s' % token)
        at = at.replace(token, value)
    about.write_text(at, encoding='utf-8', newline='\n')

    # 7.6 版本更新检查：把当前版本烧进 update-check.js（{{VER}} 占位符同款纪律，
    #     占位符不许流入产物）。
    uc = out / 'assets/update-check.js'
    ut = uc.read_text(encoding='utf-8')
    need('__CNM_VERSION__' in ut, 'update-check.js 缺少 __CNM_VERSION__ 占位')
    uc.write_text(ut.replace('__CNM_VERSION__', mv.group(1).strip() if mv else ''),
                  encoding='utf-8', newline='\n')

    # 7.7 升级弹窗 whatsnew.js：版本/构建号/更新条目构建时烧入，运行期零联网。
    #     内容与关于页「本版更新内容」同源（复用 latest_lis / recent_lis 同一抽取
    #     结果，不同源不手抄）。localStorage 版本戳去重：同「版本|构建号」只弹一次。
    #     注入全部功能页（与 7.3 反馈 SDK 同一批页面），URL 挂内容指纹防缓存。
    wn_src = overlay / 'assets/whatsnew.js'
    need(wn_src.is_file(), 'overlay/assets/whatsnew.js 缺失（升级弹窗）')
    if wn_src.is_file():
        wt = wn_src.read_text(encoding='utf-8')
        for ph in ('__CNM_VERSION__', '__CNM_BUILD_ID__', '__CNM_DATA__'):
            need(ph in wt, 'whatsnew.js 缺少 %s 占位' % ph)
        payload = json.dumps({'items': latest_lis, 'recent': recent_lis},
                             ensure_ascii=False, separators=(',', ':'))
        wt = wt.replace('__CNM_VERSION__', ver)
        wt = wt.replace('__CNM_BUILD_ID__', args.build_id)
        wt = wt.replace('__CNM_DATA__', payload)
        need('__CNM_' not in wt, 'whatsnew.js 占位符未清零，流入产物')
        wn_out = out / 'assets/whatsnew.js'
        wn_out.write_text(wt, encoding='utf-8', newline='\n')
        wn_hash = hashlib.sha256(wt.encode('utf-8')).hexdigest()[:8]
        for rel in fb_pages:
            p = out / rel
            if not p.is_file():
                continue
            t = p.read_text(encoding='utf-8')
            prefix = '' if '/' not in rel else '../'
            tag = ('<!-- whatsnew -->\n'
                   '<script src="%sassets/whatsnew.js?v=%s" data-base="%s"></script>\n'
                   % (prefix, wn_hash, prefix))
            t = patch(t, r'</body>', tag + '</body>', rel + ' 升级弹窗', 1)
            p.write_text(t, encoding='utf-8', newline='\n')

    # 7.8 升级时机的更新内容展示（2026-12-23 需求：点「更新」开始安装时就弹，
    #     不是打开页面时才弹）。两路同源输出，内容全部复用 latest_lis /
    #     recent_lis 同一抽取结果，不同源不手抄：
    #     a) wizard/upgrade —— fnOS 升级向导页（升级流程中展示，纯 tips 步骤）；
    #     b) .build/changelog.txt —— 打包时替换 manifest 的 changelog= 行
    #        （应用中心点「更新」时展示的更新日志字段）。
    #     两者均为构建生成物（wizard/upgrade 入 .gitignore），每次构建覆盖。
    def _plain(h):
        return html.unescape(re.sub(r'<[^>]+>', '', h)).strip()

    up_items = []
    plain_latest = []
    for x in latest_lis:
        t = _plain(x)
        need(t, 'CHANGES 版本小节存在剥标签后为空的条目')
        plain_latest.append(t)
        up_items.append({'type': 'tips', 'helpText': t})
    up_items.append({'type': 'tips', 'helpText': '最近更新'})
    plain_recent = []
    for x in recent_lis:
        t = _plain(x)
        need(t, '「最近更新」卡片存在剥标签后为空的条目')
        plain_recent.append(t)
        up_items.append({'type': 'tips', 'helpText': t})
    up_doc = [{'stepTitle': '更新内容', 'items': up_items}]
    up_text = json.dumps(up_doc, ensure_ascii=False, indent=2) + '\n'
    need(len(up_items) == len(latest_lis) + len(recent_lis) + 1,
         'wizard/upgrade 条目数与 CHANGES 抽取不一致')
    need('<' not in up_text and '__CNM_' not in up_text,
         'wizard/upgrade 含残留 HTML 标签或占位符')
    (root / 'wizard').mkdir(exist_ok=True)
    (root / 'wizard/upgrade').write_text(up_text, encoding='utf-8', newline='\n')

    # manifest changelog：动态段同源 + 固定合规尾注（声明性文本，不随版本变）。
    # 合规尾注与 verify_grant 对 manifest 的要求呼应：免费声明、原作者改编声明、
    # 统计默认关闭——升级展示时也要传达，不能只靠安装向导。
    CL_TAIL = ('永久免费，无商业推广、无内购。基于开源项目 cn-math-taxonomy'
               '（CC BY-NC 4.0）改编，原作者署名、原仓库与原站点链接、许可全文'
               '见应用内「关于 / 数据来源」页；本应用由第三方独立改编维护，'
               '与原项目无任何关联或背书关系。匿名使用统计为独立可插拔模块，'
               '默认关闭，仅上报三类匿名事件，可随时关闭。')
    cl_bid = (args.build_id[len('main-v'):]
              if args.build_id.startswith('main-v') else args.build_id)
    cl_text = ('本版更新（%s）：%s最近更新：%s%s' % (
        cl_bid,
        ''.join(t if t.endswith('。') else t + '。' for t in plain_latest),
        '；'.join(plain_recent) + '。',
        CL_TAIL))
    need('<' not in cl_text, 'changelog 含残留 HTML 标签')
    (root / '.build').mkdir(exist_ok=True)
    (root / '.build/changelog.txt').write_text(cl_text + '\n',
                                               encoding='utf-8', newline='\n')

    if args.stats_config:
        sc = Path(args.stats_config)
        need(sc.is_file(), '指定的统计配置不存在: %s' % sc)
        if sc.is_file():
            shutil.copy2(sc, out / 'assets/stats-endpoint.js')
            # 关于页（统计开关所在页）必须先加载端点配置，否则 configured=false
            # 会把开关禁用成「当前构建未配置统计服务」。按 overlay/ABOUT-NAS.html
            # 锚点注释的约定，在注释行之前注入（0.1.0.9 修复：此前 4.4 只注入上游页）。
            about = out / 'ABOUT-NAS.html'
            t = about.read_text(encoding='utf-8')
            t = patch(t, r'(<!-- 构建脚本须在本行之前注入 stats-endpoint\.js)',
                      '\n<script src="assets/stats-endpoint.js"></script>\\1',
                      'ABOUT-NAS 注入端点', 1)
            about.write_text(t, encoding='utf-8', newline='\n')
    shutil.copy2(src / 'LICENSE', out / 'LICENSE-upstream.txt')

    # 8. 全量 LF：文本类按 UTF-8 可解码判定，二进制跳过
    for p in out.rglob('*'):
        if not p.is_file():
            continue
        b = p.read_bytes()
        if b'\r\n' not in b:
            continue
        try:
            b.decode('utf-8')
        except UnicodeDecodeError:
            continue
        p.write_bytes(b.replace(b'\r\n', b'\n'))

    print('[site] 产物文件 %d 个，体积 %.2f MB' % (
        sum(1 for p in out.rglob('*') if p.is_file()),
        sum(p.stat().st_size for p in out.rglob('*') if p.is_file()) / 1024 / 1024))
    return report()


def report():
    if errors:
        print('[site] RESULT=FAIL')
        for e in errors:
            print('  - ' + e)
        return 1
    print('[site] RESULT=PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
