# Phase 1 后端个性化日程表实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. 按已获用户确认的范围实施，不重复请求开工批准。

**Goal:** 交付 37 项竞赛目录、8 个官网源、可靠日程同步和两个严格契约查询接口。
**Architecture:** 主表统一生成兼容目录；隔离官网来源复用现有采集与学生可见性；离线同步抽取并保存节点，GET 仅读取。保持通知 Decision 契约。
**Tech Stack:** 现有 Python / FastAPI / SQLAlchemy / Alembic / httpx / pytest；无新增依赖。
**Spec:** `docs/handoff/schedule-v1/gpt-implementation-spec.md`、`official-sources-audit.md`、`competitions-master.json`（同目录）。

## Global Constraints

- 只修改后端及相关文档/测试，严禁修改 `android/`；不修改原 Excel 和原版产品说明归档。
- 使用现有环境，不创建虚拟环境、不引入新依赖、不下载大文件或模型；所有凭据只从现有环境配置读取。
- 用户明确批准联合通知即使 `decision.contest_id` 为空仍可按官网绑定/姊妹赛白名单候选触发，但须 eligible、competition、赛程关键词且非事后公告，每条节点必须有明确原文证据。
- 多赛事、多赛道在日程内部拆分；保持通知 Decision 不变。`observed_history` 原样仅作档案，绝不成为实时节点。
- 通知 Q4 采用新主表 categories，运行时政策依据校验保留。
- API 字段按 spec C.2；不增加第三个 HTTP 接口；只运行相关测试与边界回归。
- 每次提交显式暂存任务文件并记录清单；仅主代理提交，避免并行 Git 索引冲突。

## Review Focus

- 联合通知 contest_id=null 仍能抽取姐妹赛；仅源绑定不构成日期/赛道证据。
- 新增官网不得使校内源同步被禁用，不得泄漏非竞赛与对当前用户不可见的节点/通知。
- API 失败、重复 JSON 键、伪造引文/月日/时区/反向区间均安全降级。
- 跨年、同年多次 CSP、优先级与延期只更新相应节点，版本重复不同步调用。
- 读取无网络/LLM，历史资料不会点燃火焰；严格字段、问卷默认、显式筛选、社区聚合及归档形状。

### Task 1: 主表与旧模块迁移

**Files:** `schedule/__init__.py`, `schedule/catalog.py`, `schedule/data/competitions_master.json`, `classification/data/competitions.json`, `backend/tools/build_competitions.py`, `notice_decisions/contests.py`, `subscriptions/contests.py`, `community/associations.py`, `community/service.py` 及相关测试。`backend/pyproject.toml` 由主代理统一调整。
**Interfaces:** `load_master() -> dict`, `competitions() -> tuple[dict,...]`, `entries_by_id() -> dict[str,dict]`, `legacy_names() -> dict[str,str]`，均在 `schedule.catalog`；维持原 contests 公开签名。
- [x] 补 37 项、12 新赛、8 组消歧、删除赛事禁止新绑定/历史可读用例，观察失败。
- [x] 从主表加载并生成兼容目录，Q4 与 categories 一致；仅 A08 默认 confirmed。
- [x] 跑主表、白名单、订阅和社区关联相关测试，通过后独立复核。

### Task 2: 官网源隔离与采集接入

**Files:** `sources/service.py`, `sources/visibility.py`, `sources/data/contest_sources_registry.json`, `subscriptions/query.py`, `collection/cli.py`, 相关来源测试。必要时最小调整 `collection/http.py` / `worker.py`，不得引入依赖。
**Interfaces:** `load_all_registries() -> dict` 合并校内/官网；`publication_contest_official_ids(payload) -> set[str]` 仅受信注册来源；默认同步保留所有校内源。
- [x] 补独立 8 源、默认同步、竞赛放行/非竞赛拦截与故障隔离测试并观察失败。
- [x] 用已核验主页配置 8 源，复用安全客户端/白名单/频控；有限真实 HTML 试抓确认选择器，有阻断如实降级。
- [x] 跑来源与通知可见性针对性回归；给主代理源 ID 和有效 HTML 样例。

### Task 3: 多节点时间提取

**Files:** `schedule/extractor.py`（必要时同目录辅助模块）、`backend/tests/test_schedule_extractor.py`。
**Interfaces:** `extract_schedule(payload, decision, *, official_ids=(), now=None, transport=None) -> list[dict]`，每组含 `contest_id, edition_key, edition_label, track_key, data_source, nodes`；nodes 含 spec 结构及 `priority_rank,source_origin,source_notice_id,source_url,evidence_quote,published_at,extracted_at`。空列表表示无可靠节点。外部 HTTP 可用 httpx transport 注入测试。提取器不访问数据库，幂等由同步层负责。
- [x] 先补联合公告空ID、窄触发排除、四重校验、无配置/超时/非200/恶意响应、正则降级测试。
- [x] 复用 cascade `_config/_passages/_json` 的安全能力，不改变分类调用边界；为每个有明确证据的赛事/赛道分别抽取验证。
- [x] 仅 LLM 有效节点或原文正则能证明的截止生成实时记录；无证据返回空，不使用 observed_history。
- [x] 运行提取器测试并报告配置/响应校验及失败边界。

### Task 4: 持久化、同步、查询接口

**Files:** `schedule/models.py`, `repository.py`, `service.py`, `schemas.py`, `router.py`, `flame.py`, `sync.py`, `cli.py`；`migrations/versions/0013_schedule_live.py`；`app.py`, `providers.py`, `metadata.py`, 全局 `cli.py`, `pyproject.toml`；日程 API/存储/同步测试。
**Interfaces:** `ScheduleRepository` 保存两张 spec 表；`ScheduleService` 使用现有 NoticeReader 校验可见性；同步消费成功原文与有效判定，GET 不触发重新分类/LLM；`campus-backend schedule-sync` 可被现有采集定时任务顺序调用。
- [x] 补 API 认证/默认Q4/显式筛选/全部字段/404/通知可见性/火焰边界/档案/社区聚合失败测试。
- [x] 实现优先级与同级按发布时间合并、每版本幂等、CSP 届次隔离和数据迁移；新增两个 GET 与 CLI。
- [x] 验证采集存证→同步→列表/详情闭环、重复同步、当届结束回基线及 API 无网络；测量本地读取耗时。

### Task 5: 文档、复核与交付

**Files:** `产品说明-2026-11-28.md`, `项目板块划分简要.md`, `工程各模块交付要求.md`, `docs/项目进度简报.md`, `docs/技术实现记录.md`, `docs/materials/通知分类与竞赛匹配.md`, `docs/verification/schedule-v1-backend.md`, `tools/test_project_docs.py`。
- [x] 更新现行状态、命令和精确路由表，42→44；保留归档与 Excel 哈希守卫。
- [x] 运行相关模块/公共边界及文档测试，复核完整 diff；修复实质发现并复测受影响用例。
- [x] 将真实官网试抓、合成接口回放与真实 LLM 验证分开记载，不把未执行项写成已通过。
- [x] 显式暂存并提交后端、文档与测试，交付 commit、文件清单、结果及剩余联调项。
