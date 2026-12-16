# 上架合规约束（授权条件 1–7）

来源：原作者 2026-11-16 书面确认，全文见 `AUTHORIZATION-GRANTED.md`。
**这不是建议清单，是分发资格的前提。违反任一条件，授权自动失效并须即时下架。**
构建脚本必须跑 `tools/verify_grant.py`，只有 `RESULT=PASS` 才允许产出 `.fpk`。

## 逐条硬约束

### 条件 1 · 永久免费，零收益
- 应用永久免费；无商业推广、无内购、无付费版本。
- **不得通过应用本身或附带服务取得任何直接或间接收益**。统计服务只用于排障与活跃度观察，不得变现、不得挂任何推广、不得导流。
- 构建裁剪清单（每次构建强制执行）：
  - 删 `goods/`（商品推广页）
  - 删 `kp/` 知识点索引页与所有入口（生成产物，含根绝对路径，NAS 子路径下会跳错）
  - 删首页 `.iq-card`（第三方智商测试导流）
  - 删 `diagnose/app.js` 里的网盘搜索导流
  - 删 `share.js` 里的二维码外链（改为本地关于页或移除）
  - 清空 Cloudflare 信标 token、原站统计端点
  - 不生成 `sw.js` / `manifest.webmanifest` / `pwa.js` 的引用
- 产物断言：**零外部请求**（唯一的例外是用户在关于页主动开启统计后，向配置的单一统计端点发送三类事件）。

### 条件 2 · 署名与许可
随包必须存在且与上游一致：
- `app/www/ABOUT-NAS.html`：原作者署名 `xiaoyang111222 (@hassanyehiaa)`、原仓库链接、原在线站点链接、CC BY-NC 4.0 声明、「基于原项目改编」字样、改动清单链接。
- `app/www/LICENSE-upstream.txt`：上游 LICENSE 全文（408 行），字节一致。
- `app/www/CHANGES.html`：逐版本改动清单，含本版版本号与上游 commit。
- `app/www/assets/vendor/LICENSE-*.txt` 与 `VENDOR.md`：MIT 许可原样保留，不改成 BY-NC。

### 条件 3 · 不暗示背书
- 显示名固定 `中小学知识图谱（本地版）`（已获原作者明确同意）。
- `display_name`、图标、`desc`、向导、关于页均不得出现「官方」「授权」「合作」等字样，不得暗示合作/代理/背书。
- `appname=cn-math-taxonomy` 与 CGI 路径只是技术标识，不用于对外展示（来函已向原作者说明并获同意）。

### 条件 4 · 统计默认关闭（代码级锁死）
- `overlay/assets/stats-config.js` 的 `enabled()` 优先级：`localStorage['cnmath.stats.enabled']` 显式 `'1'` 开 / 显式 `'0'` 关 → 否则回落安装向导选择（`INSTALL_DEFAULT`，出厂恒 `false`）。不读配置默认值、不读 URL、不读环境变量。
- 开启只有两条**用户显式动作**入口：① 安装向导统计选择（`wizard_stats_consent`，默认选项「不开启」；`cmd/install_callback` 据此把 `INSTALL_DEFAULT` 烧写为 `true` 并持久化到 `TRIM_PKGVAR/cnmath-stats-consent`，`cmd/upgrade_callback` 升级后按持久化恢复）；② 关于页勾选（写 localStorage）。除此之外任何路径都不能开启。
- 配置模板 `stats-endpoint.js.example` 不含 `defaultEnabled` 字段；`stats-endpoint.js` 无权读写 `INSTALL_DEFAULT`。
- 事件类型只允许 `install` / `open` / `update`；不传 `path`、不传任何 props、不采集答题内容/孩子档案/错题数据/可识别个人信息。
- 安装向导明确告知并提供选择（默认不开启），关于页提供主动开启与一键关闭，页面开关优先于安装向导选择。
- **改默认态、加事件类型、换上报方式 = 应用形态或统计方式变化 → 按条件 5 须事先重新取得书面确认。**

### 条件 5 · 每版同步清单 + 变化需重新确认
- `CHANGES.html` 内嵌 `data-version`、`data-upstream-commit`（站点基线）与 `data-data-commit`（数据同步点）；构建脚本比对 `manifest.version` 与双 commit，不一致直接拒绝出包。
- 同步上游新版本无需逐版确认，但每版必须更新清单并继续满足全部 7 条。
- 以下变化须**事先**重新书面确认：应用形态（如加后端、加账号、加同步、加多端）、统计方式（默认态/事件类型/上报目标/采集字段）、收益模式（任何直接或间接收益）。

**2026-11-25 · 上游仓库拆分（知会留档）**：原作者把网站源码迁出至私有仓，公开仓 `cn-math-taxonomy` 只保留数据与数据工具链（拆分前完整状态在 tag `pre-split-2026-11-25`）。本工程自 main-v0.1.2 起改为**双轨**：站点源码冻结在拆分前快照 `UPSTREAM_COMMIT=f4721bb9`（不再跟随上游），数据经 `tools/sync_data.py` 从 `origin/main` 同步白名单文件并钉在 `UPSTREAM_DATA_COMMIT`。统计契约与应用形态不变，属维护方式调整。已知限制：站点功能与首页学科入口随站点源码冻结（上游新增学科的入口不会出现，数据经诊断页直达可用）。

**2026-11-16 · 统计开启入口扩展（知会留档）**：应维护者要求，统计开启入口由「仅关于页」扩展为「安装向导选择 + 关于页开关」双入口（安装向导默认选项仍为「不开启」）。经核对，统计**契约未变**：默认关闭（出厂 `INSTALL_DEFAULT=false`、向导默认不开启）、仍仅 install/open/update 三类匿名事件、采集字段与上报目的地不变——不属于上表须重新确认的变化（默认态/事件类型/上报目标/采集字段均未变）。为稳妥起见，仍应向原作者发一封简短知会信存档，避免「统计方式变化」的解释分歧。



**2026-12-16 · 形态变化获书面同意（NAS 本地档案存储）**：负责人去信 `NOTICE-TO-AUTHOR-SERVER-STORAGE.md` 请求按条件 5 确认；原作者回信**同意**新增「可选开启的本机常驻服务 + NAS 本地档案存储」，范围限于：孩子档案 + 诊断记录、默认关闭、只写应用数据目录（`TRIM_PKGVAR`）、不出网、不做自有账号、永久免费无广告无内购，条件 1–7 继续全部适用；并附 4 项附加条件（按 NAS 用户隔离 + 最小权限 + 关闭/卸载可删除不留残留；`X-Trim-Userid` 仅信任统一网关转发、不接受其他来源身份头、不开 TCP 端口；扩大落盘范围须另行来信确认；发现泄露/越权风险先停用并告知）。全文与逐条工程落点见 `AUTHORIZATION-GRANTED-SERVER-STORAGE.md`。

本次改动同时将访问入口从官方已移除的 `index.cgi` 方案迁至统一网关（`gatewayPrefix=/app/cn-math-taxonomy`、`gatewaySocket=app.sock`），manifest/README/关于页中「纯静态、零后端、零端口、零常驻进程」等表述须同步改写为「默认关闭的可选本机档案存储服务（仅 Unix Socket，无 TCP 端口）」。**未授权**：`data-share` 目录落盘、错题本/盲区/冲刺计划等其它数据落盘、任何出网或自有账号。

### 条件 6 · 不冒名提供支持
- 关于页与向导写明：本应用由第三方改编者维护，原项目与原作者不提供任何支持、服务或承诺。
- 使用问题不得引导至原作者；数据与题目问题引导到上游仓库 Issue。

### 条件 7 · 范围与失效
- 确认仅覆盖「飞牛官方应用中心的免费非商业分发」。**未授权**其他渠道：GitHub Release、自建仓库、网盘、镜像站、其他应用市场、随其他产品捆绑。
- 不构成合作、代理、背书。
- 违反任一条件 → 确认自动失效 → 即时下架。构建闸门 FAIL 时禁止产出任何可分发包。

**渠道口径修订留档（2026-11-21）**：上条「未授权其他渠道」的表述与后续实践已不一致，此处统一修订口径（原表述保留作历史）：
- 2026-11-17 负责人书面确认（聊天消息，开源决策流程留档）：项目开源上 GitHub 公开仓库 `maglcal/cnmath-fpk`（范围=全仓源码与合规留档；stats-endpoint.js 私有配置、dist 产物、.build 上游快照不入库），main-v0.1.0 当日发 GitHub Release（fpk+sha256）。
- 2026-11-21 负责人拍板：main-v0.1.1 照发 GitHub Release。
- **合规判断**：GitHub Release 渠道为免费、带署名、标注 CC BY-NC 4.0 的非商业再分发——原作者回信开篇已确认「非商业、带署名的再分发本就在 CC BY-NC 4.0 范围内」，该渠道分发属基础许可覆盖；条件 7 的「本确认仅针对上述非商业分发」理解为对本次确认（针对飞牛上架的额外同意）**效力范围的限定**，而非对其他渠道分发的禁令。7 条件的行为要求（永久免费/署名与许可/不背书/统计默认关闭/每版清单/不冒名）在 GitHub 渠道同样全部落实。
- **残余风险**：原作者如对条件 7 采严格解读（主张分发仅限飞牛应用中心）存在解释分歧，后果面为「确认失效 → 飞牛应用中心即时下架」。已配套补发知会原作者信（`NOTICE-TO-AUTHOR.md`）主动说明并请其确认；如其来函异议，按其意见调整渠道安排。

## 上架前人工检查（自动化查不了的部分）
1. 原始邮件（含发件人、时间、邮件头）已归档，可随时作为权利证明。**目前只有转贴正文，证明力不足**。
2. 真机安装 fpk，HTTP / HTTPS 两种访问域名都验过；桌面唯一入口（iframe）验过（图标显示 + 打开正常）。
3. 浏览器 Network 面板确认零外部请求（统计关闭态）。
4. 截图为真实界面与核心流程，无占位图（平台明确禁止占位图）。
5. 应用中心描述文案与包内 manifest / 向导 / 关于页三处一致，且不含「官方/授权/合作」。
6. **maintainer_url 目前是 `https://example.com` 占位**（遵守「公开物不出现自建域名」规则）。提交前换成真实可访问、且不含自建服务域名的公开主页；不换就删掉该行（非必填）。
7. **appname 目前是 `cn-math-taxonomy`，与原仓库同名**。来函已向原作者说明「包名与访问路径仅作技术定位、不用于展示」并获同意，但应用中心会展示该标识。若要更稳妥地避开条件 3，改成 `cnmath-local` 之类；一旦发布不可更改，须在上架前定死。
8. 真机验证 `cmd/main` 的 `status` 返回值（官方框架页：0=运行中、3=未运行；本包 `ctl_stop=true`、返回 0）。**注意 `ctl_stop=false` 会把应用注册为不可启动类型、状态停在 `nostart`、桌面整体过滤入口（图标不显示、打开无反应）——0.1.0.3–0.1.0.7 已踩坑修复，勿回退。**

## 统计端点注入的授权判断（重要）
- 条件 4 明确允许「统计模块存在，默认关闭，用户主动开启后上报三类匿名事件」。
  因此**注入真实端点只是让已获准的模块工作，属于配置落地，不是「统计方式变化」**，
  不触发条件 5 的重新确认义务。
- 但以下情况必须重新书面确认：改默认态、加事件类型、增加采集字段、换上报机制、
  把统计数据用于任何收益或导流。
- **上报通路缺陷修复（2026-11-17，同「配置落地」性质）**：实测发现 sendBeacon 的 JSON
  跨域信标被浏览器静默丢弃（返回成功但 POST 不发）、http 访问下 crypto.subtle 缺席致哈希
  算不出，两者叠加=开启后仍零上报。修复为 fetch 上报（同端点、同载荷、同三类事件）与
  纯 JS SHA-256 兜底（与 WebCrypto 逐位一致，哈希规则不变）。默认关闭、事件类型、字段集、
  上报去向均无任何变化，属「让已获准模块工作」的缺陷修复，不触发条件 5 重新确认义务。
- ~~本测试包未注入 stats-endpoint.js~~ **2026-11-17 已完成接入**：在 appstats 的 apps.yaml
  注册独立 app_id 与专属盐 → 填 `overlay/assets/stats-endpoint.js`（已 gitignore，真实端点/盐
  不入库）→ `bash build.sh --stats-config <该文件>` 重构建。统计仍默认关闭，用户须在关于页
  主动开启后才上报；未开启 = 零请求。
  盐永不更换；查询看板的 Bearer Token 绝不写进前端。

**2026-12-16 · 实现落位（0.1.4 测试版工作树，未打包）**：
- 服务 `app/ui/server.py`：仅 `UnixStreamServer` 监听 `${TRIM_APPDEST}/app.sock`（socket 0600），无 TCP 监听；只认 `X-Trim-Userid`（缺失/非法/重复头一律 401，不读其他身份头）；落盘 `TRIM_PKGVAR/archive/children-<uid>.json`（目录 0700、文件 0600、临时文件 + fsync + `os.replace` 原子写）；API 仅 `GET/PUT/DELETE /api/children`，写操作校验 `X-CNM-Request` 与同源 `Origin`，请求体拒绝多余字段与原型污染键，单档 10 MB 上限；服务不写数据目录外位置、不出网。
- 前端 `overlay/assets/children-sync.js`：默认关闭（localStorage `cnmChildren.server.v1='1'` 才发请求）；开启后仅通过相对路径 `/api/children` 同步「孩子档案 + 诊断记录」，复用既有合并语义；档案页提供开关与「删除 NAS 上的档案副本」入口，关闭开关时提示是否同时删除，删除会同时关闭同步。
- 生命周期：`cmd/main` 变为 start/stop/status/restart；`cmd/uninstall_init` 停服务；`cmd/uninstall_callback` 清 `archive/` 下档案与临时文件、pid、日志、socket。入口配置迁至统一网关 `/app/cn-math-taxonomy` + `app.sock`；manifest 增加 `install_dep_apps=python312`，移除「零后端零常驻进程」旧文案；`wizard/install`、`ABOUT-NAS.html`、`CHANGES.html`、`README.md` 与 `tools/verify_grant.py` 同步更新。
- 验证：`tools/test_server.py` 在飞牛 NAS（Linux）43 项全过（身份/隔离/权限/冲突/超限/删除/穿越等）；`tools/main` 生命周期脚本在 NAS 临时目录实测 start/status/stop 与 uninstall 清理通过；Node 模拟浏览器同步层 13 项通过（关闭零请求、开启上传、合并拉取、变更推送、409 冲突合并重试、关闭后零请求）；`bash build.sh --test` 合规闸门 `RESULT=PASS`。真机网关联调待出测试包安装后验证（打包需用户明确同意）。
