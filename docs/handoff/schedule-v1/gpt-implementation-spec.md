# 个性化日程表（Schedule v1）与 37 项竞赛主表升级——GPT 工程实施蓝图

> 交接版本：v1.0（2026-12-08）｜受众：负责全栈代码落地的实现 Agent（GPT）与项目开发团队
> 权威输入数据：
> - 37 项统一竞赛主表：[competitions-master.json](competitions-master.json)
> - 37 项官网与通知源核验：[official-sources-audit.md](official-sources-audit.md)
> - 视觉与交互参考原型（对话产物，仅供视觉对照）：`competition_schedule_demo.html`（已由用户确认简洁无拥挤布局）

---

## 0. 交接总览与绝对红线（开工前必读）

1. **本次需求范围**：
   - 将全仓竞赛主表从旧 28 项（`计算机学院--三类竞赛分类表单.xlsx`）迁移升级为用户终审确认的 **37 项**（保留旧表 25 项原 ID、移除 `A15`/`C16`/`N05`、新增 12 项统一编号）。
   - 扩展模块二采集范围，增加与校内院系隔离的**赛事官网源（`unit_type: "contest_official"`）**，实现**一次抓取双路同步**：同时进入「学生通知流（竞赛类，标“赛事官网”）」与「个性化日程表实时时间节点 + 火焰效果」。
   - 新增模块八 / 独立功能包 `schedule`（后端 `/v2/me/schedule`）及 Android 第 4 个主 Tab `ScheduleScreen`，严格按用户手绘稿实现**时间轴 / 日历双模式 + 三色偏好筛选 + 三档实时火焰 + 六字段展开卡 + 往届档案 + 一键跳转该赛事相关社区讨论**。
2. **必须严格遵守 `AGENTS.md` 硬约束**：
   - **严禁提交任何密钥/Cookie/Token**；LLM 接口地址、密钥和模型名仅通过已有环境变量 `CSU_LLM_BASE_URL`、`CSU_LLM_API_KEY`、`CSU_LLM_MODEL`、`CSU_LLM_TIMEOUT_SECONDS` 读取，且接口地址必须锁死为中南大学官方 `https://api.chat.csu.edu.cn/v1`（直接复用 `backend/src/campus_backend/notice_decisions/cascade.py` 现有实现）。
   - **严禁引入 >150M 本地大模型**，严禁绑定 GPU/MLX；时间提取采用**极窄触发条件 + 官网/校内通知文本 LLM 结构化提取 + 逐字引文防幻觉校验 + 三级优雅降级**。
   - **保留原 Excel 文件不动**：`tools/test_project_docs.py:100` 校验 `计算机学院--三类竞赛分类表单.xlsx` 的 SHA-256 哈希，**不要擅自修改该 `.xlsx` 文件**；改以 `competitions-master.json` 作为新单一真源（如需同步改 Excel，必须先停手请用户确认）。
   - **Git 与双文档规范**：每步显式 `git add` 改动文件（严禁 `git add .` / `git add -A`）；阶段交付后按现状快照制原地更新 `docs/项目进度简报.md` 与 `docs/技术实现记录.md`。

---

## Part A：全仓竞赛名单迁移清单（旧 28 项 → 新 37 项，单一真源）

### A.1 编号映射与兼容性总表

- **保留的 25 项（原 `contest_id` 100% 保持不变）**：
  `A02, A06, A08, A09, A11, A12, A13, AS01, AS05, C05, C06, C07, C10, C11, C14, C15, N03, N07, B01, B04, C08, C12, C01, C03, C04`
- **新增的 12 项（不复用已删 ID，全部兼容 `community/schemas.py` 的 `Identifier` 约束）**：
  - `A16`：CCF-CSP 计算机软件能力认证（5★，本专业能力/性价比）
  - `AS06`：中国高校计算机大赛—团体程序设计天梯赛（GPLT）（4★，本专业能力）
  - `AS07`：中国高校计算机大赛—网络技术 / 移动应用 / AIGC / AI 创意（未打星，本专业能力）
  - `N08`：全国大学生电子设计竞赛（含 TI 杯专题赛）（未打星，本专业能力/跨学科）
  - `N09`：全国大学生物联网设计竞赛（+ 校内物联网创意赛）（未打星，本专业能力）
  - `C17`：全国大学生机器人大赛 RoboMaster / RoboCon（未打星，跨学科）
  - `N10`：“大唐杯”全国大学生新一代信息通信技术大赛（未打星，本专业能力）
  - `B05`：“外研社·国才杯”全国大学生外语能力大赛（未打星，跨学科）
  - `C18`：中国创新创业大赛（未打星，本专业能力）
  - `A17`：CCF CCSP 大学生计算机系统与程序设计竞赛（4★，本专业能力）
  - `A18`：CCPC 中国大学生程序设计竞赛（5★，本专业能力）
  - `C19`：美国大学生数学建模竞赛（MCM / ICM）（2★，本专业能力）
- **从旧 28 项移除的 3 项（严禁复用 ID）**：`A15`（计算机设计大赛）、`C16`（工创赛）、`N05`（集创赛）。
  - 历史数据库兼容要求：不再允许新通知/新帖子绑定这 3 个 ID，但读取历史社区帖子时若遇到旧 `contest_id`，`community/associations.py` 应从 `removed_from_legacy_28` 兜底展示名称，不得抛 500。

### A.2 逐文件迁移触点清单

| 序号 | 文件路径 | 现状问题 | 具体改造要求 |
| :---: | --- | --- | --- |
| 1 | `backend/src/campus_backend/schedule/data/competitions_master.json`（新增）+ `backend/pyproject.toml` | 无打包后的 37 项统一主表 | 复制 `docs/handoff/schedule-v1/competitions-master.json` 到后端包数据目录，并在 `backend/pyproject.toml` 的 `[tool.setuptools.package-data]` 注册 `"campus_backend.schedule" = ["data/competitions_master.json"]`（或由单一真源构建脚本同步）。 |
| 2 | `backend/src/campus_backend/classification/data/competitions.json` + `backend/tools/build_competitions.py` | 旧 28 项从 Excel 生成；且 `B01` 仍保留已过期的 `confirmed` 状态（见 `docs/materials/通知分类与竞赛匹配.md:75`） | 改造构建脚本从 `competitions-master.json` 生成兼容结构的 `competitions.json`（保留 `id, name, base_name, stage, matches, policy, aliases, requirement` 字段，避免破坏 `classification/competitions.py` 调用方）；同步把 `B01` 修正为 `unverified`，仅 `A08` 保持 `confirmed`。 |
| 3 | `backend/src/campus_backend/notice_decisions/contests.py` | 硬编码 28 项 `CONTESTS` 与 `WHITELIST_ALIASES`（含已删除的 `A15/C16/N05`） | 改为从 `competitions-master.json` 加载生成 37 项 `CONTESTS` 与 `WHITELIST_ALIASES`（保留原有 `Contest` dataclass 结构、`_normalize`、`match_contest`、`match_contest_whitelist`、`is_known_contest` 公开签名不变）。**特别校验**：`q4` 三元组严格按 `categories` 生成（纳入/不纳入），不再手写双份列表防止漂移！ |
| 4 | `backend/src/campus_backend/subscriptions/contests.py` | `COLLEGE_CONTESTS = {'csu-college-70de3a80ef24d4d4': CONTESTS}` | 直接继承更新后的 37 项 `CONTESTS`，确认 `contest_features()` 对新增 12 项正确输出 `在册待核` 角标及 `q4_match`。 |
| 5 | `backend/src/campus_backend/community/associations.py` & `community/service.py` | 校验 `is_known_contest(contest_id)`，名称取 `competitions.entries_by_id().get(contest_id).get("base_name")` | 迁移后自动解锁全部 37 项发帖关联与 `GET /v2/community/posts?contest_id=...` 筛选；为已删旧 ID（`A15/C16/N05`）补充只读展示兜底（允许读旧帖、禁止新帖绑定）。 |
| 6 | `android/app/src/main/java/campus/app/core/data/CommunityRepository.kt`（L1204–L1208） | **已有线上 Bug**：Demo 静态映射 `defaultContestNames` 把 `"C08"` 错写成蓝桥杯、把 `"C11"` 错写成 CCSP！ | 立即修复该 Bug！将 `defaultContestNames` 替换为从 bundled `competitions_master.json` 解析的全部 37 项准确 `contest_id -> name` 映射。 |
| 7 | `backend/tests/test_contest_whitelist.py`、`test_module3_components.py`、`test_subscription_contests.py` | 测试夹具引用了已删 `A15/C16/N05` 且断言“美国大学生数学建模竞赛不匹配” | 移除 `A15/C16/N05` 用例，补充 12 项新竞赛的匹配测试 + 8 组消歧测试（见 `official-sources-audit.md` 第三节，含 `C19` 美赛命中、`A16` vs `A17`、`A02` vs `A18`、`C05` vs `C18`、单提“长城杯”不误判 `A12`）。 |
| 8 | `tools/test_project_docs.py` + `产品说明-2026-11-28.md` + `项目板块划分简要.md` + `工程各模块交付要求.md` | 断言 `len(actual) == 42` 路由且强断言 `"个性化日程表（预留）"` 与 `"目前与通知、社区没有依赖"` | 注册新 `/v2/me/schedule` 路由时，必须同步更新 `产品说明-2026-11-28.md` 接口表与板块描述，并同步更新 `tools/test_project_docs.py` 中对应路由数和预留断言（**不要改 SHA-256 基准与原版归档文件**）。 |

---

## Part B：赛事官网抓取与“通知 + 日程表”双路同步架构

```text
[校内 87 源 (runtime_registry.json)] ──┐
                                       ├──▶ Module 2 统一采集 & 文档存证 (documents 表)
[赛事官网源 (contest_sources_registry)] ┘          │
                                                   ▼
                                      Module 3 级联分类 + 37项竞赛匹配
                                                   │
                       ┌───────────────────────────┴───────────────────────────┐
                       ▼                                                       ▼
           【路径 1：学生通知流】                                   【路径 2：日程表实时节点】
     Module 4/5 竞赛类通知可见性放行                          窄触发多节点提取（仅报名/赛程类）
   （赛事官网标“赛事官网·<简称>”，严格限                    CSU LLM 结构化抽取 + 逐字引文防幻觉校验
     competition 类，不污染院级隔离）                               + 3 级优雅降级落库
                       │                                                       │
                       └──────────────────▶ 双向关联 ◀─────────────────────────┘
                                  notice_id ↔ contest_id
```

### B.1 隔离的官网来源模型（严守模块四院级边界）

1. **新增独立官网源配置**：`backend/src/campus_backend/sources/data/contest_sources_registry.json`（与 `runtime_registry.json` 的 87 个校内源分离，由 `sources/service.py` 提供 `load_all_registries()` 合并加载，确保现有校内源回归测试零破坏）。
2. **新增 `unit_type = "contest_official"`**：
   - 每个官网单位对象结构：
     ```json
     {
       "unit_id": "contest-official-fwwb",
       "name": "赛事官网 · 中国大学生服务外包大赛",
       "url": "https://www.fwwb.org.cn/",
       "unit_type": "contest_official",
       "bound_contest_ids": ["C10", "C11"],
       "status": "public_sources_audited"
     }
     ```
   - 对应来源条目的 `school_id` 设为 `"csu"`（表示由中南部署实例启用），复用现有 `allowed_hosts`、`article_selector`、`article_url_pattern`、`body_selector` 与 SSRF 防护。
3. **精准放行规则（改动仅限 `sources/visibility.py` 与 `subscriptions/query.py`）**：
   - `sources/visibility.py`：
     - `publication_matches(payload, identity)` 保持 `(own, school)` 语义不变：`unit_type == "contest_official"` 既不是 `education` 也不是 `department`，因此**永远不可能漏进非竞赛类通知**（`daily` / `employment` / `further_study` 100% 保持原隔离）。
     - 新增辅助函数 `publication_contest_official_ids(payload) -> set[str]`，汇总来源单位上绑定的 `bound_contest_ids`。
   - `subscriptions/query.py`（`student_visible()` 第 42–51 行）：
     - 若 `decision.get('category') != 'competition'`：保持 `return own or school_source` 不变。
     - 若 `decision.get('category') == 'competition'`：
       - 获取 `official_ids = publication_contest_official_ids(payload)`。
       - 命中条件改为：`own or match_contest_whitelist(payload, catalog) or bool(official_ids & set(catalog))`（当学生有学院目录 `catalog` 时，只放行**本院 37 项主表内的官网源**；无学院目录时若 `official_ids` 非空也可放行）。
       - **安全补丁**：官网源发出的非比赛水文（如合作企业新闻、领导视察）由模块三分类器判为 `excluded` 拦截，绝不因 `unit_type == "contest_official"` 而跳过模块三准入。
4. **通知卡片展示来源标识**：
   - `notices/v2_service.py` 组装卡片时，官网源的 `source_name` 天然显示 `"赛事官网 · 全国软创"`（零接口破坏即可在现有 Android 通知流直接呈现！）；若需显式角标样式，可在 `notices/schemas.py:Card` 追加可选字段 `source_scope: Literal['campus', 'contest_official'] = 'campus'`（同步更新 Android `Mappers.kt` 默认兜底 `'campus'`）。

### B.2 窄触发多节点时间提取与防幻觉校验

> 背景：`notice_decisions/eligibility.py:window_for` 在正文出现多组起止时间时会保守返回 `unknown, None`，而竞赛通知几乎总是包含“报名截止 + 初赛 + 复赛 + 决赛”多节点。因此日程表实时提取需采用专门的窄触发结构化提取器。

1. **极窄触发条件（每年仅约 20–60 篇，成本近乎为零）**：
   同时满足以下全部条件才触发 LLM 多节点提取：
   - `decision.admission == 'eligible'` 且 `decision.category == 'competition'` 且 `decision.contest_id in CONTESTS`；
   - 标题/正文命中赛程启动/报名关键词：`报名|征集|选拔|开赛|初赛|复赛|决赛|截稿|提交|赛程|时间安排|延期|调整`；
   - **排除事后公告**：标题不命中 `获奖名单|拟获奖|公示|喜报|总结|回顾|圆满落幕|颁奖典礼`（防止获奖公示覆盖有效赛程）；
   - `content_version` 未曾成功提取过（幂等去重，避免重复调用 API）。
2. **复用官方 LLM 配置与安全传输**：
   - 直接复用 `notice_decisions/cascade.py` 的 `_config()`（环境变量白名单、`https://api.chat.csu.edu.cn/v1` 强校验、敏感联系方式脱敏 `_CONTACT`、超时控制）。
   - **严禁写入密钥**；当环境变量未配置、请求超时或返回非 200 时，静默降级至 Level 2/3，**绝不阻塞入库与读取**。
3. **LLM 输出 JSON Schema（严格 `response_format` 或 JSON 校验）**：
   ```json
   {
     "edition_label": "2026年第16届",
     "edition_key": "第16届",
     "track_key": "default",
     "nodes": [
       {
         "stage": "初审材料提交截止",
         "stage_type": "registration",
         "start_at": null,
         "end_at": "2026-12-15T23:00:00+08:00",
         "precision": "minute",
         "passage_index": 1,
         "verbatim_quote": "请于2026年12月15日23:00前提交"
       }
     ]
   }
   ```
   - `stage_type` 枚举：`registration | school_round | preliminary | semifinal | final | exam | other`。
   - `track_key` 默认 `"default"`；对双轨/多赛道赛事（`C15` 室内/室外、`N09` 国赛/校创意赛、`AS07` 四个子赛道、`A16` 第 N 次场次）须填入规范化子轨名，防止不同赛道时间互相覆盖。
4. **确定性防幻觉核验（Python 代码强卡，0 容忍）**：
   每条 `node` 必须通过以下 4 条硬规则，否则整条丢弃（或整篇降级至正则）：
   1. **逐字引文校验**：`verbatim_quote.strip()` 必须是 `passages[passage_index][1]` 的**连续子串**（与 `cascade.py:158` 同等严格）。
   2. **日期合法与合理范围校验**：`start_at`/`end_at` 必须为合法带时区 ISO-8601（默认补 `+08:00`），且距 `published_at` 偏移不得超过 `[-60 天, +540 天]`（自动拦截 `swcontest.com.cn` 写错年份等异常！）。
   3. **引文数字对齐校验**：所提取日期的月/日数字（或中文月份）必须能在 `verbatim_quote` 中找到对应数字片段，杜绝模型凭空编造“15日”。
   4. **安全清洗**：拒绝包含 `api_key`、控制字符、重复 JSON 键的响应；`start_at` 和 `end_at` 均存在时必须满足 `start_at <= end_at`。
5. **多通知增量合并与优先级（Alembic 迁移 `0013_schedule_live.py`）**：
   - 新增两张表：
     - `contest_live_editions`：`(contest_id, edition_key, track_key)` 主键，存 `edition_label, data_source, updated_at, last_notice_id`
     - `contest_live_nodes`：`(contest_id, edition_key, track_key, stage_type)` 唯一键，存 `stage, start_at, end_at, precision, priority_rank, source_origin, source_notice_id, source_url, evidence_quote, published_at, extracted_at`
   - **合并优先级（由高到低）**：
     1. `priority_rank = 40`：`manual_override`（管理员/模块七人工修正）
     2. `priority_rank = 30`：`campus_official`（中南校内通知，例如中南 B 类校赛截止或中南考点截止优先于全国通稿）
     3. `priority_rank = 20`：`contest_official`（赛事官网公告）
     4. `priority_rank = 10`：`live_regex`（正则兜底单节点）
   - 同优先级下，仅当新通知 `published_at >= 旧记录 published_at` 时覆盖对应 `stage_type`（例如后续“报名延期通知”自动刷新 `registration` 节点，同时完好保留原通知提取出的 `final` 节点！）。
6. **三级优雅降级**：
   - **Level 1 (`live_llm`)**：LLM 抽取且通过防幻觉校验的完整多节点时间线。
   - **Level 2 (`live_regex`)**：LLM 未配置/超时/未通过核验时，自动回退到已有确定性正则（`eligibility.window_for`）提取出的单一 `closes_at` 截止时间。
   - **Level 3 (`historical_baseline`)**：无当届有效通知或当届已完结时，无缝展示 `competitions-master.json` 的往届规律时间段与典型节点，**火焰自动置 `none`**。

---

## Part C：个性化日程表后端 API 与数据契约

新增模块：`backend/src/campus_backend/schedule/`（包含 `catalog.py`, `flame.py`, `extractor.py`, `repository.py`, `service.py`, `schemas.py`, `router.py`），在 `app.py` 注册 `schedule_router`。

### C.1 火焰分级纯函数规约（`schedule/flame.py`）

仅当 `schedule_source != "historical_baseline"` 且存在未结束的有效节点（`end_at >= now`）时计算火焰，否则一律返回 `flame_level = "none"`：

| `flame_level` | 触发条件（相对北京时间 `now`） | 语义色值 Token | UI 含义 |
| --- | --- | :---: | --- |
| `intense` | `0 <= days_until_next_deadline <= 7` | `#DC2626`（深红） | 距下一关键截止 ≤ 7 天，进入顶部「近期紧迫」区 + 强火焰动效 |
| `medium` | `8 <= days_until_next_deadline <= 21` | `#EA580C`（橙红） | 距下一关键截止 8–21 天，进入顶部「近期紧迫」区 + 中火焰动效 |
| `mild` | `days_until_next_deadline > 21` 或处于已抓取的进行中窗口（`start_at <= now <= end_at`） | `#D97706`（琥珀） | 当届真实时间已抓取 / 正在进行中，微火焰提示 |
| `none` | 仅往届参考基线，或当届全部节点已结束 | `#64748B`（灰蓝） | 无火焰，纯往届经验参考 |

> 说明：火焰与紧迫度严格独占**暖色系**（琥珀 → 橙红 → 深红），与三色偏好分类的**冷/清爽色系**（性价比 `#10B981` 绿、本专业能力 `#1D4ED8` 蓝、跨学科 `#7C3AED` 紫）彻底解耦，视觉绝不冲突。

### C.2 HTTP 接口契约（认证复用 `require_user`）

#### 1. `GET /v2/me/schedule`
- **Query 参数**：
  - `categories`（可选，逗号分隔子集：`benefit,professional,broad`）：省略时自动读取用户模块一问卷 Q4 `competition_preferences`（若未填写则默认三类全选）；传入时仅作当次视图筛选，**不覆盖问卷设置**。
  - `starred_only: bool = false`：可选，仅返回 16 项打星主流赛事。
- **Response (`200 OK`)**：
  ```json
  {
    "as_of": "2026-12-08T13:00:00+08:00",
    "user_preferences": ["professional", "benefit"],
    "categories_applied": ["professional", "benefit"],
    "urgent_items": ["A08", "A12", "A09"],
    "items": [
      {
        "contest_id": "A08",
        "name": "中南大学大学生软件创新大赛（校赛）",
        "short_name": "中南软创（校赛）",
        "categories": ["professional", "benefit"],
        "stars": 5,
        "tier": "featured",
        "user_note": null,
        "overview": "...",
        "policy": {
          "status": "confirmed",
          "bonus_summary": "...",
          "disclaimer": "..."
        },
        "registration_and_team": {
          "team_size": "...",
          "registration_mode": "...",
          "prerequisites": "..."
        },
        "schedule_source": "live_llm",
        "edition_label": "2026年第16届",
        "flame_level": "intense",
        "next_deadline_at": "2026-12-15T23:00:00+08:00",
        "next_deadline_label": "初审材料提交截止",
        "days_until_deadline": 7,
        "primary_anchor_month": 12,
        "past_period_summary": "11 月初发通知 → 12 月中旬初审截止 → 12 月中下旬校赛现场答辩",
        "key_nodes_summary": "校内通知（11月初）→ 初审材料截止（12月中旬 23:00）→ 校赛现场答辩（12月中下旬）",
        "live_nodes": [
          {
            "stage": "初审材料提交截止",
            "stage_type": "registration",
            "track_key": "default",
            "start_at": null,
            "end_at": "2026-12-15T23:00:00+08:00",
            "is_active": true,
            "days_left": 7,
            "source_origin": "campus_official",
            "source_notice_id": "notice-xxx",
            "evidence_quote": "请于2026年12月15日23:00前提交"
          }
        ],
        "typical_spans": [
          {"label": "校赛报名与研发", "start_mmdd": "11-03", "end_mmdd": "12-15", "kind": "registration"}
        ],
        "homepage_url": "https://cse.csu.edu.cn/index/tzgg.htm",
        "notice_board_url": "https://cse.csu.edu.cn/index/tzgg.htm",
        "qq_groups": [{"name": "中南大学软件创新竞赛交流群", "qq": "303684690"}],
        "tips": ["..."],
        "related_notice_count": 2,
        "latest_notice_id": "notice-xxx",
        "related_post_count": 5
      }
    ]
  }
  ```
- **排序规则**：
  - 顶部 `urgent_items`：`flame_level in ('intense', 'medium')` 按 `next_deadline_at` 升序排列。
  - 月份分组内：先按 `flame_level`（`intense > medium > mild > none`），再按 `stars`（5★ → 2★ → `null`），最后按 `seq` 升序。
- **社区帖子计数查询性能**：后端单次 `SELECT contest_id, COUNT(*) FROM community_posts WHERE status = 'visible' AND contest_id IS NOT NULL GROUP BY contest_id` 聚合，杜绝 N+1 查询。

#### 2. `GET /v2/me/schedule/{contest_id}`
- 返回单赛事完整详情 + `observed_history`（2013–2026 实测表）+ 最近 1–5 条对当前学生可见的关联通知摘要（`notice_id, title, published_at, source_name, source_url`）+ 完整 `archive_guide`，供「查看往届比赛文件」档案页展示。未知 `contest_id` 返回 `404`。

#### 3. 后端 CLI 增量提取入口（无额外高危写接口）
- 新增 CLI 命令（如 `campus-backend schedule-sync`），由模块二采集完成后的定时任务调用，对新入库的竞赛通知执行 B.2 窄触发提取并刷新 `contest_live_editions` / `contest_live_nodes`；不把 LLM 调用放在 `GET /v2/me/schedule` 同步读路径上，确保接口延迟 < 80ms。

---

## Part D：Android Compose UI 与交互详细规约（严格忠于手绘稿）

> **视觉底线（用户明确强调）**：界面必须**清爽克制、层级分明**，严禁堆砌多余徽章、进度条、冗余二级 Tab（不要做“我的日程 / 冲突检测器 / 任务清单”之类的过度设计）。

### D.1 代码落点与导航改造

1. **替换占位页**：`android/app/src/main/java/campus/app/feature/main/MainScreen.kt:160` 将 `SchedulePlaceholder` 替换为 `ScheduleScreen(...)`。
2. **新增 UI 包**：`android/app/src/main/java/campus/app/feature/schedule/`：
   - `ScheduleScreen.kt`（顶栏三色筛选 + 时间轴/日历切换 + 主容器）
   - `ScheduleViewModel.kt`（加载 `/v2/me/schedule`，Demo 模式下读取 bundled `assets/competitions_master.json` + 2026-12 模拟实时节点）
   - `ScheduleTimelineView.kt`（左侧带向下箭头的竖向时间轴 + 「近期紧迫」区块 + 滚动 12 个月分组）
   - `ScheduleCalendarView.kt`（月历网格 + 同色连续半透明时间带 + 关键节点小圆点/防重叠胶囊 + 当月赛事清单）
   - `ContestExpandCard.kt`（点击平滑展开/收起的 6 字段详情卡，或由内向外展开的优雅弹窗卡片）
   - `ContestArchiveScreen.kt`（往届实测时间轴、官网直达、2024 指南提炼建议、计算机学院交流群号一键复制）
   - `FlameIndicator.kt`（Compose Canvas/Animation 实现三档轻动效火焰图标）
3. **跨模块社区一键跳转（零重复造轮子！）**：
   - 在 `android/app/src/main/java/campus/app/navigation/Screen.kt` 新增：
     ```kotlin
     data class ContestDiscussions(
         val contestId: String,
         val contestName: String,
     ) : Screen

     data class ContestArchive(
         val contestId: String,
     ) : Screen
     ```
   - 在 `android/app/src/main/java/campus/app/navigation/AppRoot.kt`（参考已有 `Screen.NoticeDiscussions` L263–L283）直接复用 `CommunityScreen`：
     ```kotlin
     is Screen.ContestDiscussions -> CommunityScreen(
         query = CommunityQuery(contestId = screen.contestId),
         onQueryChange = { /* 固定按当前赛事筛选 */ },
         onOpenPost = { postId -> pushScreen(Screen.CommunityPostDetail(postId)) },
         onOpenAuthor = { userId -> pushScreen(Screen.CommunityUser(userId)) },
         onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
         onCreatePost = {
             pushScreen(
                 Screen.CommunityComposer(
                     linkedContestId = screen.contestId,
                     initialTopicTag = "竞赛",
                 ),
             )
         },
         onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
         headerTitle = screen.contestName,
         headerSubtitle = "该赛事相关社区讨论",
         onBack = { popScreen() },
     )
     ```
   - 这样点击任意赛事展开卡的「查看相关社区讨论 (N)」，立刻展示**全社区所有绑定该 `contest_id` 的帖子**，且点击右下角发帖会自动带入 `linkedContestId`！

### D.2 界面结构与核心交互细则

1. **顶部紧凑控制区（两行即止）**：
   - 第 1 行：三色偏好开关胶囊（默认高亮用户的问卷 Q4 选择，点击即时切换本地筛选）：
     - `性价比`（`#10B981`）｜`本专业能力`（`#1D4ED8`）｜`跨学科`（`#7C3AED`）
   - 第 2 行：左侧分段切换 `时间轴` / `日历`；右侧单个轻筛选胶囊 `只看重点`（按需仅看 16 项打星赛，默认显示全部且打星项自动排在同月前面）。
2. **时间轴模式（默认）**：
   - 左侧贯穿一条细轴线（底部带柔和箭头指示时间向下流动）。
   - 若存在 `flame_level` 为 `intense` 或 `medium` 的赛事，置顶展示「近期紧迫」分组（暖色左标）；其下按当前月份起滚动排列 12 个月（如 `12月` → `次年1月` → ...）。
   - **收起态卡片严控信息密度（最多 2 行）**：
     - 左侧 3dp 竖向分类色条（双分类用上下双色拼接或主色+副色小圆点）；
     - 标题行：`short_name` + 若 `stars != null` 展示轻量 `5★`（**未打星项 `stars == null` 绝不显示空星或伪造星级**）+ 若 `flame_level != "none"` 展示对应档位火焰图标；
     - 右侧/副行：按紧迫度着色的单一日期胶囊（实时态如 `剩 7 天 · 12/15 截` 标深红/橙红；非实时态标灰蓝 `往届约 4 月`）。
3. **日历模式**：
   - 月份切换头（`< 2026年12月 >` + `今天`），下方 7 列月历网格。
   - **连续色带 + 防重叠**：当月赛事的活跃区间以低透明度连续色带横跨对应日期格，并在关键节点日渲染清晰小圆点/单行防重叠胶囊（参考已修复防重叠的 `competition_schedule_demo.html`）；点击任意日期高亮当日相关赛事并滚动下方精简列表。
4. **点击展开卡（严格 6 字段 + 2 操作按钮，平滑动画展开）**：
   1. **赛事简介**：`overview`（1–2 句）
   2. **加分参考**：`policy.bonus_summary` + 灰色小字 `policy.disclaimer`（确认态/待核态轻提示）
   3. **时间段**：优先展示实时 `live_nodes` 列表（每条可点原文通知跳转 `Screen.Detail(sourceNoticeId)`），无实时则展示 `past_period_summary`
   4. **关键节点**：`key_nodes_summary`
   5. **报名与组队**：`registration_and_team.team_size` + `registration_mode`
   6. **备赛提示与学院交流群**：如有 `user_note` 用轻提示呈现 + 1–2 条精选 `tips` + 官方 QQ 群号芯片（点击一键复制到剪贴板并 Toast）
   - 底部双操作按钮：
     - 次按钮：`查看往届比赛文件` → 跳转 `Screen.ContestArchive(contestId)`（查看 2013–2026 历年实测、全部提炼建议、官网链接与全部 QQ 群）
     - 主按钮：`查看相关社区讨论 (N)` → 跳转 `Screen.ContestDiscussions(contestId, shortName)`
5. **离线 / Demo 模式数据保底**：
   - 将 `competitions-master.json` 精简打包进 `android/app/src/main/assets/competitions_master.json`。
   - Demo 模式下（无远端后端时）由本地资产直接驱动完整 37 项日程表，并内置 2026-12 真实时间线演示数据（`A08` 12/15 强火焰、`A12` 12/19 强火焰、`A09` 1/15 中火焰、`C08` 1/20 弱火焰），保证现场答辩即使断网也能 100% 流畅演示。

---

## Part E：双阶段落地路线与验收清单（精准对齐校赛 & 国赛死线）

### Phase 1：中南大学第十六届软件创新大赛校赛版（2026-12-15 23:00 初审 / 12-19 答辩）

按最高演示价值排序，**务必先闭环主干再做增量**：

1. **Day 1（主表迁移 + Bug 修复）**：
   - 落库 `competitions-master.json` 单一真源，升级 `classification`、`notice_decisions/contests.py`、`subscriptions/contests.py`、`community/associations.py` 至 37 项；
   - 修复 Android `CommunityRepository.kt` 的 `defaultContestNames` 映射错乱 Bug；
   - 更新并跑通 `test_contest_whitelist.py`、`test_module3_components.py`、`test_subscription_contests.py`。
2. **Day 2（后端日程表服务 + 窄触发 LLM 提取器 + 8 源试跑）**：
   - 完成 Alembic `0013_schedule_live.py`、`schedule/` 包与 `/v2/me/schedule`、`/v2/me/schedule/{contest_id}`；
   - 完成 `contest_sources_registry.json`（先启用 Top 8 直抓 HTML 官网源：`A09, A11/A12, C10/C11, C01, A16, A17, A02, A18`）与 `sources/visibility.py` / `subscriptions/query.py` 竞赛官网双路同步；
   - 完成复用 `cascade.py` 官方 API 的多节点提取器 + 防幻觉 4 重校验 + 三级降级单测。
3. **Day 3–4（Android `ScheduleScreen` 全套 UI + 社区一键跳转）**：
   - 替换 `MainScreen.kt` 占位页，完成时间轴、日历、三色筛选、三档火焰动效、6 字段展开卡、往届档案页、`Screen.ContestDiscussions` 一键跳转及 Demo 资产兜底；
   - 更新 `产品说明-2026-11-28.md`、`项目板块划分简要.md`、`工程各模块交付要求.md` 及 `tools/test_project_docs.py`。
4. **Day 5（端到端联调 + 校赛答辩彩排）**：
   - 现场可演示黄金闭环：**① 官网+校内双源通知进入通知流（带“赛事官网”标识）→ ② 窄触发 AI 自动抽出多节点截止时间并经原文引文防幻觉核验 → ③ 日程表对应竞赛燃起红/橙火焰并自动置顶「近期紧迫」→ ④ 展开卡查看 6 字段/往届档案并一键跳转该赛事全部社区讨论帖**。

### Phase 2：第二十届全国大学生软件创新大赛国赛版（2027-01-15 18:00 初赛提交，主题：`AI赋能学习生产力`）

1. **官网源扩充**：将 `contest_sources_registry.json` 扩展至全部 24 个去重 `direct_html` 外部官网源，并按需补充 2–3 个公开只读 JSON 接口（`gplt.patest.cn`、`robomaster.com`、`dasai.lanqiao.cn`）。
2. **强化「AI 赋能学习生产力」技术叙事材料**：
   - 汇总真实端到端评测指标：本地 CPU ONNX 初筛 + 校内 API 兜底级联准确率与耗时 + 多节点时间提取防幻觉拦截率（零伪造日期保证）+ 官网/校内通知合并覆盖率。
3. **全国赛匿名规范全量自查（极高优先级）**：
   - 按第二十届全国软创官方匿名要求，在国赛提交版本（文档、演示视频、录屏 UI、截图与提交代码包说明）中核查并支持通过配置切换为通用高校示范命名，杜绝无意泄露“中南大学”校名与队员真实姓名（注意保留开发分支的中南真实配置不受影响）。
4. **可选锦上添花项（仅在核心 100% 稳定后考虑）**：单赛事一键导出 `.ics` 系统日历日程（放在展开卡或档案页次级操作中，不污染主界面）。

---

## Part F：精准验收测试命令清单（遵循 `AGENTS.md` 小范围精准验证原则）

GPT 每完成对应子模块后，按改动范围运行以下精准验证命令：

```bash
# 1. 竞赛主表迁移、白名单、消歧与院级隔离回归
PYTHONPATH=backend/src pytest backend/tests/test_contest_whitelist.py \
  backend/tests/test_module3_components.py \
  backend/tests/test_subscription_contests.py \
  backend/tests/test_notice_corrected_visibility.py

# 2. 新增日程表接口、官网隔离放行、多节点防幻觉校验与 3 级降级测试
PYTHONPATH=backend/src pytest backend/tests/test_schedule_api.py \
  backend/tests/test_schedule_extractor.py \
  backend/tests/test_contest_official_visibility.py

# 3. 项目文档与路由表一致性守卫
python3 -m unittest tools/test_project_docs.py

# 4. Android 单元测试与 Debug 包构建验证
cd android && ./gradlew :app:testDebugUnitTest :app:assembleDebug
```
