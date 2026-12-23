/* 试卷导出 / 结果回录：纯本地模块，零外部请求。
 * 依赖 window.DiagEngine（diagnose/engine.js）与站点数据文件。
 * 设计：
 *  - 只读 engine 公共 API，不改引擎、不改 app.js；
 *  - 通过 localStorage 会话键与诊断页双向衔接（同格式 v2）；
 *  - 所有导出 JSON 带 schema/dataCommit/seed，回录前强校验 qid 归属。
 */
(function (global) {
  'use strict';
  var E = global.DiagEngine;
  var SCHEMA = 'cnmath-paper-v1';
  var SETTINGS_KEY = 'cnmPaper.settings.v1';
  var PER_MIN = 1, PER_MAX = 5, PER_DEFAULT = 2;

  var SUBJECT_LS = {
    english: 'cneDiagnose.session.v2', physics: 'cnpDiagnose.session.v2',
    chinese: 'cncDiagnose.session.v2', science: 'cnsDiagnose.session.v1',
    morality: 'cndDiagnose.session.v1', history: 'cnhDiagnose.session.v1',
    geography: 'cngDiagnose.session.v1', biology: 'cnbDiagnose.session.v1',
    chemistry: 'cnkDiagnose.session.v1', math: 'cnmDiagnose.session.v2'
  };
  // 与 app.js sessionKey() 常量逐字一致（化学 cnk/v1，数学 cnm/v2，勿合并）
  function sessionKey(subject) { return SUBJECT_LS[subject] || SUBJECT_LS.math; }

  function lsGet(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } }

  function getSettings() {
    var s = lsGet(SETTINGS_KEY) || {};
    var n = parseInt(s.perTopic, 10);
    if (!(n >= PER_MIN && n <= PER_MAX)) n = PER_DEFAULT;
    return { perTopic: n };
  }
  function setPerTopic(n) {
    n = parseInt(n, 10);
    if (!(n >= PER_MIN && n <= PER_MAX)) return false;
    return lsSet(SETTINGS_KEY, { perTopic: n });
  }

  function loadData(subject) {
    if (!E) return Promise.reject(new Error('引擎未加载：请先引入 diagnose/engine.js'));
    // 题库按学科分文件（data/questions/<学科>.json），与诊断页同口径；404/损坏时
    // 回退空数组，buildGraph 自动落 diagnostic_question 出题（不会空卷炸页）。
    var urls = ['../data/topics.json', '../data/dependencies.json'];
    return Promise.all(urls.map(function (u) { return fetch(u); })).then(function (rs) {
      rs.forEach(function (r, i) { if (!r.ok) throw new Error(urls[i] + ' → HTTP ' + r.status); });
      return Promise.all(rs.map(function (r) { return r.json(); }));
    }).then(function (js) {
      var topics = js[0].filter(function (t) { return E.subjectOf(t) === subject; });
      var allow = Object.create(null);
      topics.forEach(function (t) { allow[t.id] = true; });
      var deps = js[1].filter(function (d) { return allow[d.topicId] && allow[d.prerequisiteId]; });
      return fetch('../data/questions/' + subject + '.json')
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; })
        .then(function (rows) {
          var questions = (Array.isArray(rows) ? rows : []).filter(function (q) { return allow[q.topicId]; });
          return { graph: E.buildGraph(topics, deps, questions), topics: topics, deps: deps, questions: questions };
        });
    });
  }

  /* 章节分组：与诊断页 buildTree 同口径，复用 E.parseChapter。 */
  function buildChapters(graph) {
    var vols = [];
    var byVolume = Object.create(null);
    graph.topics.forEach(function (t) {
      var c = E.parseChapter(t.chapter || '');
      var key = [c.volume, c.chapterNo, c.chapterName].filter(Boolean).join(' ');
      if (!byVolume[key]) {
        var v = { volume: c.volume || '其它', key: key, label: [c.chapterNo, c.chapterName].filter(Boolean).join(' '), topics: [] };
        byVolume[key] = v; vols.push(v);
      }
      byVolume[key].topics.push({ id: t.id, name: t.name, section: c.section || '' });
    });
    return vols;
  }

  function hashSeed(str) { return E.mulberry32(String(str).split('').reduce(function (a, c) { return (a * 31 + c.charCodeAt(0)) | 0; }, 7)); }

  /* 抽题：对选中的知识点，每个按 seed 确定性抽 perTopic 道（同点内不重复）。 */
  function pickPaper(graph, opts) {
    var targets = (opts.targets || []).filter(function (id) { return !!graph.byId[id]; });
    if (!targets.length) throw new Error('请先选择至少一个章节');
    var per = parseInt(opts.perTopic, 10);
    if (!(per >= PER_MIN && per <= PER_MAX)) per = PER_DEFAULT;
    var seed = String(opts.seed || Math.random().toString(36).slice(2, 10));
    var mode = opts.mode === 'target' ? 'target' : 'screen';
    var session = E.createSession(graph, targets, {
      mode: mode, limit: Math.max(targets.length * per, 8), confirm: E.DEFAULT_CONFIRM, seed: seed, avoid: []
    });
    var questions = [];
    targets.forEach(function (id) {
      for (var i = 1; i <= per; i++) {
        var q = E.pickQuestion(graph, session, id, i);
        if (!q) break;
        questions.push({
          qid: q.id, topicId: id, topicName: graph.byId[id].name,
          prompt: q.prompt, type: q.type || 'choice', difficulty: q.difficulty || 'standard',
          choices: q.choices ? q.choices.map(function (c) { return { key: c.key, text: c.text || '', figure: c.figure || null }; }) : null,
          figure: q.figure || null,
          hideChoiceText: !!q.hideChoiceText,
          answer: q.answer || '', explanation: q.explanation || ''
        });
        session.attempts[id] = (session.attempts[id] || []).concat([{ qid: q.id, result: 'correct' }]);
      }
    });
    return {
      schema: SCHEMA, subject: opts.subject, seed: seed, perTopic: per, mode: mode,
      dataCommit: opts.dataCommit || '', label: opts.label || '', chapters: opts.chapters || [],
      targets: targets, questions: questions, createdAt: new Date().toISOString()
    };
  }

  /* 回录前校验：schema / 数据版本 / qid 归属，任一失败即列出，绝不静默跳过。 */
  function validatePaper(graph, paper, liveDataCommit) {
    var errors = [];
    if (!paper || typeof paper !== 'object') return ['不是有效的试卷对象'];
    if (paper.schema !== SCHEMA) errors.push('试卷 schema 不匹配（需要 ' + SCHEMA + '）');
    if (!Array.isArray(paper.questions) || !paper.questions.length) errors.push('试卷没有题目');
    if (!Array.isArray(paper.targets) || !paper.targets.length) errors.push('试卷没有目标知识点');
    if (liveDataCommit && paper.dataCommit && paper.dataCommit !== liveDataCommit) {
      errors.push('数据版本不符：试卷基于 ' + paper.dataCommit.slice(0, 8) + '，当前为 ' + liveDataCommit.slice(0, 8));
    }
    (paper.questions || []).forEach(function (q, i) {
      if (!q || !q.qid) { errors.push('第 ' + (i + 1) + ' 题缺 qid'); return; }
      var live = E.questionById(graph, q.qid);
      if (!live) { errors.push('第 ' + (i + 1) + ' 题 ' + q.qid + ' 在当前题库中不存在'); return; }
      if (live.topicId !== q.topicId) errors.push('第 ' + (i + 1) + ' 题 ' + q.qid + ' 归属已变化（' + q.topicId + ' → ' + live.topicId + '）');
    });
    return errors;
  }

  /* 结果 → 会话：所有带 qid 的答案由 replay 自动 pin 到原题。 */
  function replayResults(graph, paper, results) {
    var answers = (paper.questions || []).map(function (q) {
      var r = results && results[q.qid];
      var result = (r === 'correct' || r === 'wrong' || r === 'skip') ? r : 'skip';
      return { id: q.topicId, qid: q.qid, result: result };
    });
    var session = E.replay(graph, paper.targets, answers, {
      mode: paper.mode, limit: Math.max(answers.length, 8), confirm: E.DEFAULT_CONFIRM,
      seed: paper.seed, avoid: []
    });
    return session;
  }

  /* 写回诊断页会话（同 app.js save() 的 v2 格式），随后跳转诊断页即自动联动报告/档案/盲区。 */
  function writeSession(subject, paper, session) {
    var payload = {
      v: 2, mode: session.mode, targets: session.targets, limit: session.limit, confirm: session.confirm,
      label: (paper.label || '试卷回录') + '（试卷回录）', answers: session.answers,
      excluded: [], seed: session.seed, avoid: session.avoid || [], savedAt: new Date().toISOString()
    };
    return lsSet(sessionKey(subject), payload);
  }

  /* 错题本联动：collectWrong 只在 app.js commit() 里走，回录路径需补记。 */
  function recordWrong(subject, paper, results) {
    var cur = global.CnmChildren ? global.CnmChildren.current() : null;
    var childId = cur ? cur.id : 'guest';
    (paper.questions || []).forEach(function (q) {
      var r = results && results[q.qid];
      if (r !== 'wrong' && r !== 'skip') return;
      if (!global.CnmWrong) return;
      global.CnmWrong.record({
        childId: childId, qid: q.qid, topicId: q.topicId, topic: q.topicName || q.topicId,
        subject: subject, prompt: q.prompt,
        choices: q.type === 'choice' && q.choices ? q.choices : null,
        answer: q.answer || '', explanation: q.explanation || '',
        chosen: r === 'skip' ? '' : '试卷回录：判错',
        kind: r === 'skip' ? 'skip' : 'wrong'
      });
    });
  }

  /* 从 CHANGES.html 读当前数据 commit（同源本地文件，零外部请求）。 */
  function readLiveDataCommit() {
    return fetch('../CHANGES.html').then(function (r) {
      if (!r.ok) return '';
      return r.text();
    }).then(function (t) {
      var m = /data-data-commit="([^"]+)"/.exec(t || '');
      return m ? m[1] : '';
    }).catch(function () { return ''; });
  }

  function download(name, text, mime) {
    var blob = new Blob([text], { type: mime || 'application/json;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  global.CnmPaper = {
    SCHEMA: SCHEMA, PER_MIN: PER_MIN, PER_MAX: PER_MAX, PER_DEFAULT: PER_DEFAULT,
    getSettings: getSettings, setPerTopic: setPerTopic,
    loadData: loadData, buildChapters: buildChapters, pickPaper: pickPaper,
    validatePaper: validatePaper, replayResults: replayResults, writeSession: writeSession,
    recordWrong: recordWrong, readLiveDataCommit: readLiveDataCommit, download: download
  };
})(window);
