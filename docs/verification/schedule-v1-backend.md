# Phase 1 个性化日程表后端验收

## 交付范围与契约

基于交接提交 `e30b333`，本轮仅修改后端、文档和相关测试；`android/`、原 Excel、原版产品说明归档及交接主表不变。主表副本保持逐字节一致：37 项（25 个旧 ID + 12 个新 ID），16 项打星；A15/C16/N05 仅兼容历史社区读取，不能新绑定。

新增 `GET /v2/me/schedule`、`GET /v2/me/schedule/{contest_id}`，复用当前会话，字段以 [spec C.2](../handoff/schedule-v1/gpt-implementation-spec.md) 为准。省略 categories 使用 Q4，未答则三类全选；显式空字符串是空子集；临时筛选不写回问卷。详情在列表项上增加 observed_history、related_notices、archive_guide，关联通知最多 5 条且按当前用户可见性过滤。社区帖子数使用一次 GROUP BY 查询。

迁移 `0013_schedule_live` 创建两张日程表。同赛事/届次/赛道/阶段类型只保留一个有效节点，人工/校内/官网/正则优先级为 40/30/20/10，同级较新公告覆盖；同一原文/判定换版后旧证据立即失效，重合并仍有效的其他来源。来源被撤销、改为非竞赛或对当前学生不可见时，读取可立即恢复已核验的可见备选；同步空队列也会清理全局失效来源。未尝试任务优先于到期重试。仅有未来开始时间的节点仍展示，不虚构结束或截止，也不生成火焰。定时同步与 GET 分离；GET 不重判、不调用模型。所有历史字段仅归档，不产生实时节点或火焰。

## 来源真实试抓

2026-12-08 使用原 PublicHTTPClient 与域名白名单试抓，单响应上限 2 MiB、同域间隔至少 2 秒；未下载附件或大文件。默认来源同步保留全部 87 个校内源，另外登记下表 8 个官网源。4 个已启用，4 个因实际可抓取条件不符而停用降级，未新增 SPA/API 或反爬绕过路线。官网按 6 小时轮询，沿用普通 GET；ETag/Last-Modified 条件请求尚未实现。

| 来源 ID / 赛事 | 本次证据 | 现行状态 |
|---|---|---|
| contest-official-fwwb / C10、C11 | [公告栏](https://www.fwwb.org.cn/public/index) 解析 5 条，[参赛手册](https://www.fwwb.org.cn/news/show/660) 有 HTML 正文 | 启用；当前样例早于采集日期下限，不据此冒充本轮实时采入 |
| contest-official-mcm / C01 | [首页](https://www.mcm.edu.cn/) 解析 10 条，[公告](https://www.mcm.edu.cn/html_cn/node/362b9afd0de8a8baa12bc4080a6926f1.html) 有正文 | 启用 |
| contest-official-csp / A16 | [首页](https://www.cspro.org/) 的同域 frame 解析 5 条；[第44次认证公告](https://www.cspro.org/cms/show.action?code=publish_8ac21fad9d27f22a019f7e5a821c0129&siteid=100000&newsid=966abeebc8964b74b59b8fa331155999&channelid=0000000103) 可直接读取 | 启用；固定 CMS 地址模板来自该站公开链接，不执行 JS |
| contest-official-icpc / A02 | [北京总部公告](https://icpc.pku.edu.cn/tzgg/) 解析 20 条，[南昌站邀请函](https://icpc.pku.edu.cn/tzgg/bd2cec641fa04d9884104c6509261186.htm) 可解析正文及 PDF 链接 | 启用 |
| contest-official-swcontest / A09 | [首页](https://www.swcontest.com.cn/) 返回 Vue 页面壳，无静态公告 | 停用，使用校内通知与往届参考 |
| contest-official-ciscn / A11、A12 | [公告入口](https://www.ciscn.cn/announcement) 返回网络错误 | 停用，保留配置待复核 |
| contest-official-ccsp / A17 | [栏目](https://www.ccf.org.cn/ccsp/) 返回阿里云 WAF 验证页 | 停止抓取并停用 |
| contest-official-ccpc / A18 | [首页](https://ccpc.io/) 返回 Umi 页面壳，无静态公告 | 停用，使用校内通知与往届参考 |

## 后端链路与测试证据

- 初始基线：旧目录/订阅/来源 271 项通过。
- 整合验证：25 个受影响测试文件 **965 项通过**；最后补齐撤销来源回退后，日程 API、存储、同步及采集闭环 **35 项针对性回归通过**；文档路由/原件哈希守卫 **8 项通过**。这些回归有重叠，不相加为独立用例总数。
- 独立审查发现的原文版本失效、同版本纠赛、重试公平性、官网附件访问限制、仅有开始时间节点和来源撤销回退均已修复并复核通过。撤销、改非竞赛和仅对当前学生不可见三种回退使用真实纠错入口验证；无需再次调用模型。
- 抽取器仅替换外部 HTTP：空赛事 ID 联合总通知、四重防幻觉校验、学院报送排除、校/国赛不同届次、同日双时分、日期精度、无配置/超时/非200等均有用例；不将这些模拟响应的测试结果解释为真实模型准确率。
- 服创闭环：存储文档和 eligible/competition/null Decision → 按原文拆分 C10/C11 → 两个 GET 返回各自截止与火焰；同版本重复同步不调用提取器，原 Decision 不改。
- CSP 闭环：真实网页缩略样本 → 原采集和文档 worker → 真实 rules 判定 A16 → 模拟 CSU 响应 → 真实抽取与同步 → GET。保存报名 `2026-11-16 09:00` 至 `2026-12-06 23:59` 和考试 `2026-12-13 13:30` 至 `17:30`，考试当天 14:00 标为进行中。通知流与关联摘要均有赛事官网标记。HTML 样本见 `backend/tests/fixtures/contest_official/`。
- 三级降级：无官方配置时保留有证据的唯一正则截止；无法确认或当届全部结束时，回到主表历史基线且 flame_level=none。
- 数据库：迁移升级/降级、现行 metadata 一致性、优先级、CSP 同年多场次、延期不抹掉其他阶段、任务租约与持久幂等均有回归。

复验使用现有 Python 3.12 环境，无新建环境或安装依赖。仓库根目录执行：

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_contest_whitelist.py backend/tests/test_module3_components.py \
  backend/tests/test_subscription_contests.py backend/tests/test_admission_gate.py \
  backend/tests/test_community_associations.py backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py backend/tests/test_source_visibility.py \
  backend/tests/test_subscriptions.py backend/tests/test_collection.py \
  backend/tests/test_collector_cli.py backend/tests/test_collector_worker.py \
  backend/tests/test_notice_v2_api.py backend/tests/test_notice_v2_boundaries.py \
  backend/tests/test_notice_corrected_visibility.py backend/tests/test_notice_student_scope.py \
  backend/tests/test_notice_rejudge.py backend/tests/test_architecture.py \
  backend/tests/test_module_handoff_materials.py backend/tests/test_schedule_api.py \
  backend/tests/test_schedule_storage.py backend/tests/test_schedule_sync.py \
  backend/tests/test_schedule_extractor.py backend/tests/test_contest_official_visibility.py \
  backend/tests/test_schedule_collector.py
PYTHONPATH=backend/src:backend/notice_classifier python -m unittest tools/test_project_docs.py
```

## 本地读取耗时

临时 SQLite 测试库有 200 条竞赛通知，包含一个需按当前学生可见性恢复官网备选的阶段。已登录用户，先预热再各请求 25 次，包含 TestClient/认证/序列化开销；非公网或并发压力测试。GET 无外部网络请求。列表共 10 次 SQL，其中 1 次批量读取备选证据。

| 路径 | 中位数 | P95 | 最大值 |
|---|---:|---:|---:|
| /v2/me/schedule | 7.09 ms | 25.49 ms | 26.60 ms |
| /v2/me/schedule/{contest_id} | 6.63 ms | 24.29 ms | 25.35 ms |

本机样本满足 80 ms 目标，生产规模与硬件需另测。唯一既有测试警告来自 Starlette 的 AnyIO 弃用别名。

## 运行与联调

已配置数据库环境后，从仓库根目录执行（或使用已安装的 `campus-backend`）：

```sh
export PYTHONPATH=backend/src:backend/notice_classifier
python -m campus_backend init-db
python -m campus_backend sources-sync
python -m campus_backend collect-once --max-jobs 20
python -m campus_backend schedule-sync --limit 100
```

将 schedule-sync 接在现有采集定时任务完成后运行；本轮没有修改用户系统定时任务，也没有运行用户真实数据库迁移。官方模型配置只使用 `CSU_LLM_BASE_URL`、`CSU_LLM_API_KEY`、`CSU_LLM_MODEL`、`CSU_LLM_TIMEOUT_SECONDS`、`CSU_LLM_BATCH_TIMEOUT_SECONDS`，不写入任何密钥值。

真实 CSU 模型的提取效果尚未验证，Android 代码/构建/真机不在本窗口范围。历史混载保留原样，不声称已清洗。当前环境缺少 wheel 构建工具 setuptools，未安装依赖或完成 wheel 构建；打包配置及主表一致性已由相应测试检查。动态官网扩展、完整 24 源、人工日程管理接口和 .ics 导出均不属于本轮。

## 本次提交文件清单

- `backend/migrations/versions/0013_schedule_live.py`
- `backend/pyproject.toml`
- `backend/src/campus_backend/app.py`
- `backend/src/campus_backend/classification/data/competitions.json`
- `backend/src/campus_backend/cli.py`
- `backend/src/campus_backend/collection/cli.py`
- `backend/src/campus_backend/collection/html.py`
- `backend/src/campus_backend/collection/http.py`
- `backend/src/campus_backend/collection/persistence/repository.py`
- `backend/src/campus_backend/collection/service.py`
- `backend/src/campus_backend/collection/worker.py`
- `backend/src/campus_backend/community/associations.py`
- `backend/src/campus_backend/community/service.py`
- `backend/src/campus_backend/metadata.py`
- `backend/src/campus_backend/notice_decisions/contests.py`
- `backend/src/campus_backend/providers.py`
- `backend/src/campus_backend/schedule/__init__.py`
- `backend/src/campus_backend/schedule/catalog.py`
- `backend/src/campus_backend/schedule/cli.py`
- `backend/src/campus_backend/schedule/data/competitions_master.json`
- `backend/src/campus_backend/schedule/extraction_api.py`
- `backend/src/campus_backend/schedule/extraction_identity.py`
- `backend/src/campus_backend/schedule/extractor.py`
- `backend/src/campus_backend/schedule/flame.py`
- `backend/src/campus_backend/schedule/models.py`
- `backend/src/campus_backend/schedule/repository.py`
- `backend/src/campus_backend/schedule/router.py`
- `backend/src/campus_backend/schedule/schemas.py`
- `backend/src/campus_backend/schedule/service.py`
- `backend/src/campus_backend/schedule/sync.py`
- `backend/src/campus_backend/sources/data/contest_sources_registry.json`
- `backend/src/campus_backend/sources/persistence/repository.py`
- `backend/src/campus_backend/sources/service.py`
- `backend/src/campus_backend/sources/visibility.py`
- `backend/src/campus_backend/subscriptions/contests.py`
- `backend/src/campus_backend/subscriptions/query.py`
- `backend/tests/fixtures/contest_official/csp-list.html`
- `backend/tests/fixtures/contest_official/csp-notice.html`
- `backend/tests/test_admission_gate.py`
- `backend/tests/test_collection.py`
- `backend/tests/test_collector_cli.py`
- `backend/tests/test_collector_worker.py`
- `backend/tests/test_community_associations.py`
- `backend/tests/test_contest_official_visibility.py`
- `backend/tests/test_contest_whitelist.py`
- `backend/tests/test_module3_components.py`
- `backend/tests/test_module_handoff_materials.py`
- `backend/tests/test_schedule_api.py`
- `backend/tests/test_schedule_collector.py`
- `backend/tests/test_schedule_extractor.py`
- `backend/tests/test_schedule_storage.py`
- `backend/tests/test_schedule_sync.py`
- `backend/tests/test_subscription_contests.py`
- `backend/tools/build_competitions.py`
- `docs/materials/通知分类与竞赛匹配.md`
- `docs/superpowers/plans/2026-12-08-schedule-v1-backend.md`
- `docs/verification/schedule-v1-backend.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `tools/test_project_docs.py`
- `产品说明-2026-11-28.md`
- `工程各模块交付要求.md`
- `项目板块划分简要.md`
