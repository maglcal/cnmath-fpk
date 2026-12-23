# 中小学知识图谱（本地版）

把中小学知识图谱与自适应诊断搬进飞牛 fnOS 的本地应用：本地静态站点 + 可选开启的本机档案存储服务（只监听飞牛统一网关转发的 Unix Socket，不开放 TCP 端口；默认关闭），断网也能用。永久免费，无商业推广、无内购、无付费版本。

## 声明与署名

- 本仓库是「把开源项目 [cn-math-taxonomy](https://github.com/xiaoyang111222/cn-math-taxonomy) 静态站打包为飞牛 fnOS 应用」的壳工程，含其改编内容。原项目作者 **xiaoyang111222（@hassanyehiaa）**，原项目站点 [math.pansgo.com](https://math.pansgo.com/)，采用 [CC BY-NC 4.0（署名-非商业性使用 4.0 国际）](https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans) 许可。
- 原作者是所含知识图谱、题库、自适应前置诊断与站点页面的开发者；飞牛 fnOS 版本由 **许诺** 独立改编打包并发布，与原项目及其作者相互独立、无任何关联或背书关系；原项目与原作者不为本应用提供任何支持、服务或承诺。
- 禁止任何商业用途（付费课程、付费 App、机构收费服务、售卖题库等）。
- 原项目注明：先修关系、题库与册次目录的大量内容仍待一线教师审核，高中题与英语题未做盲解复核，请勿作为权威教学结论。

## 功能

- **知识图谱**：小学到高中 13 个学科（数学、语文、英语、物理、化学、生物、历史、地理、科学、道德与法治、思想政治、人工智能素养、编程）的知识点与先修关系，按学段 / 年级 / 册次 / 章节筛选。
- **自适应前置诊断**：从目标知识点沿先修关系往回追溯出题，定位薄弱根因，输出按学习顺序排列的补学路径。
- **错题本与盲区再测**、**孩子档案**、**结果导出**（分享图 / JSON / PDF）。
- **可选「保存到 NAS 本地」**（默认关闭，须在档案页主动开启）：将孩子档案与诊断记录按当前飞牛账号隔离写入 NAS 应用自己的数据目录（`TRIM_PKGVAR/archive/children-<uid>.json`，文件 0600、目录 0700，原子写入）。只经飞牛统一网关注入的 `X-Trim-Userid` 识别用户，服务只监听本机 Unix Socket、不开 TCP 端口、不出网、不做自有账号；关闭或卸载时提供删除入口并清理副本。错题本、盲区、冲刺计划与试卷设置不落盘。该形态变化已于 2026-12-16 取得原作者书面同意（见 `AUTHORIZATION-GRANTED-SERVER-STORAGE.md`）。
- **匿名使用统计**（独立可插拔模块，默认关闭）：仅首次安装、每次打开、版本升级三类匿名事件，可随时一键关闭；不采集答题内容与任何可识别个人信息。

## 目录结构

| 路径 | 内容 |
|---|---|
| `manifest` | 应用清单（名称 / 版本 / 开发者与发布者 / 运行控制） |
| `app/ui/` | 桌面入口配置、本机档案服务 `server.py`（统一网关 Unix Socket）与旧版 `index.cgi` 静态分发器 |
| `cmd/`、`config/`、`wizard/` | 生命周期脚本、运行配置、安装向导 |
| `overlay/` | 原创页面（关于 / 数据来源、改动清单）与统计适配层 |
| `tools/` | 构建、引用检查与合规校验脚本 |
| `build.sh` | 构建入口（组装 → 校验 → 打包） |
| `store-listing/` | 应用中心上架材料（截图与描述） |

## 构建

```bash
bash build.sh --release   # 正式版，产出 dist/cnmath-main-vX.Y.Z.fpk
bash build.sh             # 分支测试版，产出 dist/cnmath-vX.Y.Z.x.fpk
```

- 依赖 `fnpack`（放 `.tools/fnpack.exe`，见[飞牛开发者文档](https://developer.fnnas.com/docs/cli/fnpack/)）。
- 上游站点源码钉死在 `UPSTREAM_COMMIT`（2026-11-25 上游把网站源码迁出公开仓后**冻结**，不再跟随）；数据经 `python tools/sync_data.py --apply` 从上游 `origin/main` 同步（钉在 `UPSTREAM_DATA_COMMIT`，同步前先 `--list` 人审提交清单）。构建时校验快照仓 HEAD 包含双基线、工作树干净；裁剪与覆盖均绑定锚点，锚点不命中即失败。
- `overlay/assets/stats-endpoint.js` 为私有配置，不随仓库分发；缺失时构建产物为零统计版本（`--no-stats` 亦可显式指定）。
- 只有合规校验全部通过才允许产出 `.fpk`。

## 许可

双层适用，详见 [LICENSE](LICENSE)：

- 自研壳工程（manifest、cmd、config、ui、wizard、overlay、tools、build.sh、图标）：MIT License，Copyright © 2026 许诺。
- 上游站点内容与改编部分：CC BY-NC 4.0，Copyright © xiaoyang111222。
