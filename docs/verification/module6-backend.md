# 模块 6 后端验收与安卓联调契约

## 验收范围与结果

本轮基于 `298640d` 完成推荐排序与关联名称展示两项收官增强。只修改社区代码、相关测试和文档；不新增表、不改迁移、不新增依赖、不修改安卓。所有数据库验证及响应采集均使用临时 SQLite，运行库未升级或写入。

最终联合验收 **234 项通过**（10.71 秒），覆盖全部社区测试、架构/ORM 一致性、迁移往返、模块交接样例与项目文档检查。仅有现有 Starlette/AnyIO 弃用警告。独立代码复核未发现需修复的问题；下方 31 份实际响应和游标解码样例已与本轮采集结果逐项核对。

推荐测试覆盖新鲜度衰减、3–5 天优质帖留存、30 天老热帖退让、显式话题封顶、解惑偏好、点赞/收藏隐式兴趣及帖龄衰减、收藏高于评论高于点赞、关注/年级/学院加分与同作者降权。HTTP 测试覆盖首屏时间锁定、边界外新帖不改变旧批次作者折扣、筛选之外的可见互动来源、关联标题可见性、新旧幂等重放与两个字段只读。保留既有隐藏帖侧信道、学籍门禁、幂等、软删除和审核版本回归。

`test_migrated_schema_matches_current_models` 与 `0011 → 0012 → 0011` 在临时库复验；本轮没有迁移改动。产品接口表仍与全部 42 个已注册操作一致。并发创建与编辑、评论计数/预览一致性仍由既有测试覆盖。

## 固定口径

- 所有接口要求登录，所有写接口要求 `X-CSRF-Token`。发帖、评论和举报还要求 8–128 字符的 `Idempotency-Key`；同账号、同操作路径、同键重放复用创建结果，不同内容返回 `409 key_payload_conflict`。重放前重新检查学籍门禁与目标当前可见性，不返还已移除内容。
- 发帖和评论必须具有学校、学院、专业、年级，缺失返回 `422 profile_incomplete`。浏览、点赞、收藏、关注和举报不要求填写学籍。
- `GET/PATCH /v2/me/public-profile` 返回原始可空昵称、头像与全部 12 个预设头像 ID；PATCH 省略保留，null 清空，昵称纯空白也清空。昵称按指定 25 个 Unicode White_Space 去首尾后最多 24 码点；发帖 1–2000、评论 1–500、举报理由 5–200，均去首尾空白，不归一化。`topic_tags` 保序去重后须为 1–3 个现有有效话题。非空请求标识符字段长度为 1–128；未知通知返回 404，非法赛事返回 422。
- 完整 Post、PostCard、PostDetail、Comment 的作者只有嵌套 `author`，不会额外重复顶层作者字段；昵称未设展示“校园同学”。`grade/education_stage/region_name` 来自学籍资料，未填为 null。邮箱和问卷答案永不进入社区响应；签名只在公开主页展示。
- Post、PostCard、PostDetail 均新增只读 `notice_title: str | null` 和 `contest_name: str | null`。通知标题通过 `NoticeReader.visible_context` 按当前读者校验，不存在、撤下或无权限时返回 null，帖子本身仍可读取；创建幂等重放也重新解析，兼容旧 JSON 缺字段，避免旧标题泄露。赛事合法性继续调用 `notice_decisions/contests.py:is_known_contest`，展示名直接取现有 `classification.competitions.entries_by_id()` 的 `base_name`；不回传匹配正则，不复制名称表。同学院仅作为内部评分信号，公开 author 不新增学院字段。
- PostCard 的 `preview_comments` 是专用简项，按契约保留扁平 `author_id/nickname`，与完整 Comment 区分。只取 visible 评论，最多 2 条，按 `created_at` **倒序**、同时间 `comment_id` **升序**。Comment 列表按时间升序、同时间 ID 升序，默认 10、最大 50；帖子默认 20、最大 50。PostDetail 不嵌入整页评论，客户端单独分页请求。
- recommended 按下表综合评分降序，再按发布时间倒序、ID 升序；latest 只按后两项排序。只用 `for_community` 显式偏好，不读取 Q2 做社区过滤，签名不参与推荐。隐式兴趣来自当前全部可见帖中的点赞/收藏，不受当前正文或话题筛选截断；按所互动帖子的帖龄衰减，不代表互动发生时间。
- 游标签名载荷仅含 `v/query/as_of/boundary/last`，当前为 v4。`as_of` 是首屏整数秒，续页复用；query 绑定账号、排序、显式社区偏好及全部筛选；boundary 是首屏可见候选最大 sequence；last 是末项排序键。先按 boundary 截断完整候选再计算作者折扣，最后按 last 续页。列表只读 visible，不读取或哈希 removed/pending 正文。评分输入不变时跨时间续页严格不重不漏；互动、关注、资料、内容或可见性变化可能自然偏移，已明确接受此口径。新帖不插入旧批次，撤下内容立即隐藏；不引入内存排序快照。只有绑定查询条件改变返回 `409 list_changed`，实时评分变化不触发 409；旧 v3、伪造或损坏游标返回 `422 invalid_cursor`。limit 可调整。
- 改帖先在写事务内校验 `expected_version`，不匹配返回 `409 version_conflict`；空编辑或经规范化后与当前值完全一致的编辑返回当前视图，不增加版本。
- 关键词 `q` 先按原规则去首尾空白并校验最多 50 码点，再用 `casefold()` 做正文子串匹配和游标绑定。`icpc` 命中 `ICPC`，`python` 命中 `Python`，仅切换关键词大小写不重置分页。
- 可见帖上的非作者修改或删除返回 403；他人不可见内容统一 404，作者重复撤回自身内容为 204。评论回复只存同帖可见评论的一个指向；原被回复评论撤回后 `reply_to_nickname=null`，不会嵌套返回评论树。
- 点赞、收藏和关注是幂等目标状态写入。评论数从 visible 评论实时统计；一次读取使用同一数据库快照，避免并发评论使数量和预览矛盾。本人关注自己返回 422。
- 帖子/评论撤回为软删除。模块 7 调用 `CommunityService.moderate_report(report_id, action="remove"|"keep", moderator_id=..., reason=..., expected_version=...)`；调用方负责管理员鉴权，本轮未增加公开审核 HTTP 接口。举报初始 `version=1/change_id=null`；审核理由用 `clean_text(reason, 1, 200)` 校验，旧版本一律返回 `409 version_conflict`。结案在同一事务写入 `version=2`、新 UUID `change_id`、操作人、规范化理由和时间；提交当前结案版本重复同动作复用原记录，不再增版或产生新 change_id。keep 不会恢复已撤回内容。移除原帖后所有所属评论、互动、回复、举报目标均从公开入口隐藏。
- v2 响应携带 `Cache-Control: no-store`；允许来源可预检 PUT/DELETE，实际写入继续检查 Origin 和 CSRF。

## 推荐公式与参数

所有评分常数集中在 `backend/src/campus_backend/community/ranking.py` 顶部。`RankingStrategy.key/order` 方法签名保留；服务通过存储端口取得普通记录，构建一次当前候选的评分上下文，评分层不读取数据库和当前时钟。

`新鲜度 = (1 + max(0, as_of - created_at) / 86400) ** -1.3`。

`最终分 = (基础分 + 兴趣 + 质量 + 实用性 + 校园亲近度) × 新鲜度 ÷ (1 + 0.35 × 同作者序号)`。

| 因素 | 当前参数与约束 |
|---|---|
| 新鲜度 | 0/24/72/120 小时系数约 1/0.406/0.165/0.097；所有加分一起衰减 |
| 基础与显式兴趣 | 基础 2；命中去重话题每项 0.8，最多 2 项；命中偏好帖型加 2（Q1 前两项对应 answer） |
| 隐式兴趣 | 互动源点赞 0.2、收藏 0.45，乘该源帖新鲜度后按话题累积；单话题最多 0.6，候选总隐式加分最多 0.9；未互动为 0，隐藏源不参与 |
| 质量 | `min(2.4, 0.6 × log1p(赞 + 2 × 可见评论 + 3 × 收藏))` |
| 实用性 | 当前可见通知标题或有效赛事名任一存在，加 0.7；同时关联不叠加 |
| 校园亲近度 | 关注作者加 0.9；同年级加 0.22；同学院加 0.28；双方字段非空才匹配 |
| 同作者降权 | 先按未折扣分、时间和 ID 确定作者内从 0 开始的序号，第二帖起依次打折；序号覆盖完整边界内候选，不因翻到后页重新归零 |

本次只冻结时间与候选上界，实时互动不做历史快照。无显式偏好时也可按质量、隐式兴趣和校园关系推荐，不再承诺 recommended 与 latest 相同。

## 配置、迁移与复验

使用已有 Python 3.12+ 后端环境，从仓库根目录运行。数据库连接变量为 `CAMPUS_DATABASE_URL`；`CAMPUS_COMMUNITY_CURSOR_KEY` 是可选游标签名密钥，多进程部署配置相同环境值，不把值写入仓库。未配置时使用进程随机密钥，进程重启须从首屏重新读。

现有迁移 `0012_community` 接在 `0011_notice_reads` 后，包含七张 `community_*` 表、可空 `users.avatar_key`，举报表具有 `version/change_id`。本轮复用这些表和学籍资料，仅新增查询投影及响应字段，不修改 ORM 表结构或已有迁移。回退删除 0012 的社区数据和头像列，保留原有账号、会话、画像、问卷、通知等表及数据；此项仅在临时库复验。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py \
  backend/tests/test_community_rules.py \
  backend/tests/test_community_store.py \
  backend/tests/test_community_migration.py \
  backend/tests/test_community_ranking.py \
  backend/tests/test_community_associations.py \
  backend/tests/test_community_recommendations.py \
  backend/tests/test_architecture.py \
  backend/tests/test_module_handoff_materials.py \
  tools/test_project_docs.py
```

P2 技术债：仍在服务层筛选、评分和排序可见候选，作者、关联标题与预览存在逐项查询（N+1）；本轮未进行查询下推重构。未交付安卓联调、管理端身份授权/UI、图床、复杂推荐、消息中心或设备推送。


## 核心接口真实 JSON 响应

以下样例在本轮从全新、完整迁移到 0012 的临时库采集，经过真实路由、服务与数据库。学生和关联通知是测试资料。ID、时间、计数与游标保留原响应；不记录凭据、请求 Cookie 或 CSRF。接口样例随操作推进，创建与后续互动的计数可能不同。审核记录通过可信内部服务读取，游标解码仅供解释，其余均为 HTTP 响应；客户端应原样传回完整 token。204 无响应体。

### GET /v2/me/public-profile（未设置）

HTTP 200

```json
{
  "nickname": null,
  "avatar_key": null,
  "available_avatar_keys": [
    "campus_01",
    "campus_02",
    "campus_03",
    "campus_04",
    "campus_05",
    "campus_06",
    "campus_07",
    "campus_08",
    "campus_09",
    "campus_10",
    "campus_11",
    "campus_12"
  ]
}
```

### PATCH /v2/me/public-profile

HTTP 200

```json
{
  "nickname": "校园小林",
  "avatar_key": "campus_03",
  "available_avatar_keys": [
    "campus_01",
    "campus_02",
    "campus_03",
    "campus_04",
    "campus_05",
    "campus_06",
    "campus_07",
    "campus_08",
    "campus_09",
    "campus_10",
    "campus_11",
    "campus_12"
  ]
}
```

### POST /v2/community/posts

HTTP 201

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": "全国大学生数学建模竞赛校赛报名通知",
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 1,
  "liked": false,
  "like_count": 0,
  "bookmarked": false,
  "bookmark_count": 0,
  "comment_count": 0
}
```

### PATCH /v2/community/posts/{post_id}

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": "全国大学生数学建模竞赛校赛报名通知",
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 2,
  "liked": false,
  "like_count": 0,
  "bookmarked": false,
  "bookmark_count": 0,
  "comment_count": 0
}
```

### POST /v2/community/posts/{post_id}/comments

HTTP 201

```json
{
  "comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "468364a4-22c0-4a94-975c-669929a50833",
    "nickname": "小周",
    "avatar_key": null,
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "建议先看校赛通知，再确认报名要求。",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.616088Z",
  "reply_to_comment_id": null,
  "reply_to_nickname": null
}
```

### POST /v2/community/posts/{post_id}/comments（单层回复）

HTTP 201

```json
{
  "comment_id": "ef8f62d8-dac5-472e-aade-1c7e5c6292eb",
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "谢谢，我再核对一下通知。",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.620455Z",
  "reply_to_comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
  "reply_to_nickname": "小周"
}
```

### PUT /v2/community/posts/{post_id}/like

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "liked": true,
  "like_count": 1
}
```

### PUT /v2/community/posts/{post_id}/bookmark

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "bookmarked": true,
  "bookmark_count": 1
}
```

### PUT /v2/community/users/{user_id}/follow

HTTP 200

```json
{
  "user_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
  "following": true,
  "follower_count": 1
}
```

### GET /v2/community/posts（读者视角、两条预览）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
      "author": {
        "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
      "topic_tags": [
        "competition"
      ],
      "post_type": "help",
      "notice_id": "module6-sample-notice",
      "contest_id": "C01",
      "notice_title": "全国大学生数学建模竞赛校赛报名通知",
      "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.604603Z",
      "version": 2,
      "liked": true,
      "like_count": 1,
      "bookmarked": true,
      "bookmark_count": 1,
      "comment_count": 2,
      "preview_comments": [
        {
          "comment_id": "ef8f62d8-dac5-472e-aade-1c7e5c6292eb",
          "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
          "nickname": "校园小林",
          "body": "谢谢，我再核对一下通知。",
          "created_at": "2026-12-06T07:43:35.620455Z"
        },
        {
          "comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
          "author_id": "468364a4-22c0-4a94-975c-669929a50833",
          "nickname": "小周",
          "body": "建议先看校赛通知，再确认报名要求。",
          "created_at": "2026-12-06T07:43:35.616088Z"
        }
      ]
    }
  ],
  "next_cursor": null
}
```

### GET /v2/community/posts/{post_id}

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": "全国大学生数学建模竞赛校赛报名通知",
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 2,
  "liked": true,
  "like_count": 1,
  "bookmarked": true,
  "bookmark_count": 1,
  "comment_count": 2
}
```

### GET /v2/community/posts/{post_id}/comments

HTTP 200

```json
{
  "items": [
    {
      "comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
      "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
      "author": {
        "author_id": "468364a4-22c0-4a94-975c-669929a50833",
        "nickname": "小周",
        "avatar_key": null,
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "建议先看校赛通知，再确认报名要求。",
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.616088Z",
      "reply_to_comment_id": null,
      "reply_to_nickname": null
    },
    {
      "comment_id": "ef8f62d8-dac5-472e-aade-1c7e5c6292eb",
      "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
      "author": {
        "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "谢谢，我再核对一下通知。",
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.620455Z",
      "reply_to_comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
      "reply_to_nickname": "小周"
    }
  ],
  "next_cursor": null
}
```

### GET /v2/community/users/{user_id}

HTTP 200

```json
{
  "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
  "nickname": "校园小林",
  "avatar_key": "campus_03",
  "grade": 2,
  "education_stage": "undergraduate",
  "region_name": "湖南长沙",
  "signature": "愿意一起讨论竞赛和课程。",
  "post_count": 1,
  "follower_count": 1,
  "following_count": 0,
  "is_following": true,
  "is_self": false
}
```

### POST /v2/community/reports

HTTP 201

```json
{
  "report_id": "51743456-71bc-4723-932f-43548c57720b",
  "status": "open"
}
```

### 内部审核 moderate_report（keep, expected_version=1）

```json
{
  "report_id": "51743456-71bc-4723-932f-43548c57720b",
  "reporter_id": "468364a4-22c0-4a94-975c-669929a50833",
  "target_type": "post",
  "target_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "reason": "请核对帖子中的报名信息。",
  "status": "resolved",
  "created_at": 1796543015.645081,
  "action": "keep",
  "moderator_id": "maintainer",
  "resolution_reason": "本次审核处理",
  "resolved_at": 1796543015.646509,
  "version": 2,
  "change_id": "6043488e-c7f6-4e78-ad53-ac177b4c9059"
}
```

### PATCH 他人帖子 → 403

HTTP 403

```json
{
  "error": {
    "code": "not_author",
    "message": "只能修改或撤回自己发布的内容",
    "request_id": "2f6de0e3c082407989ede40f13336a9a"
  }
}
```

### PATCH 过期版本 → 409

HTTP 409

```json
{
  "error": {
    "code": "version_conflict",
    "message": "帖子已更新，请重新读取后再保存",
    "request_id": "dd4365d2b0234a3b8e5553e929c3f50c"
  }
}
```

### GET 非法游标 → 422

HTTP 422

```json
{
  "error": {
    "code": "invalid_cursor",
    "message": "分页标识无效，请重新读取首屏",
    "request_id": "62a6bb013afe4901b1ef5d13c9653ee5"
  }
}
```

### POST 学籍未完善 → 422

HTTP 422

```json
{
  "error": {
    "code": "profile_incomplete",
    "message": "请先完善学校、学院、专业和在读年级",
    "request_id": "049052b089d544c7813c10cd75c1a0fd"
  }
}
```

### GET /v2/community/posts?sort=latest&limit=1（带游标）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "35b20d99-5ddd-4520-bb7f-13122ce64654",
      "author": {
        "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "欢迎分享校赛准备经验。",
      "topic_tags": [
        "competition"
      ],
      "post_type": "answer",
      "notice_id": null,
      "contest_id": null,
      "notice_title": null,
      "contest_name": null,
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.693054Z",
      "version": 1,
      "liked": false,
      "like_count": 0,
      "bookmarked": false,
      "bookmark_count": 0,
      "comment_count": 0,
      "preview_comments": []
    }
  ],
  "next_cursor": "eyJhc19vZiI6MTc5NjU0MzAxNSwiYm91bmRhcnkiOjIsImxhc3QiOlstMTc5NjU0MzAxNS42OTMwNTQsIjM1YjIwZDk5LTVkZGQtNDUyMC1iYjdmLTEzMTIyY2U2NDY1NCJdLCJxdWVyeSI6ImYxYWY4OGMwYzJiMzczMzg2ODBmYzliOGM4OWRkODBmNTc4ZGJhMWJmNzlhZWM0ZjAwZDA0YmNiN2M5ZmI3NDEiLCJ2Ijo0fQ.S8ZXTpl2uafUmAcTXhMc6mKPa2tISKGHVn_StyUhk5Y"
}
```

### GET 改变游标排序条件 → 409

HTTP 409

```json
{
  "error": {
    "code": "list_changed",
    "message": "账号、排序偏好或筛选条件已变化，请重新读取首屏",
    "request_id": "05e36b92bca94fa9ad32e9ae1e9d7d7c"
  }
}
```

### GET /v2/community/posts?sort=recommended&limit=1（锁定 as_of）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
      "author": {
        "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
      "topic_tags": [
        "competition"
      ],
      "post_type": "help",
      "notice_id": "module6-sample-notice",
      "contest_id": "C01",
      "notice_title": "全国大学生数学建模竞赛校赛报名通知",
      "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.604603Z",
      "version": 2,
      "liked": true,
      "like_count": 1,
      "bookmarked": true,
      "bookmark_count": 1,
      "comment_count": 2,
      "preview_comments": [
        {
          "comment_id": "ef8f62d8-dac5-472e-aade-1c7e5c6292eb",
          "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
          "nickname": "校园小林",
          "body": "谢谢，我再核对一下通知。",
          "created_at": "2026-12-06T07:43:35.620455Z"
        },
        {
          "comment_id": "fe463c0e-e1c9-4619-9a61-c40e6ceafe61",
          "author_id": "468364a4-22c0-4a94-975c-669929a50833",
          "nickname": "小周",
          "body": "建议先看校赛通知，再确认报名要求。",
          "created_at": "2026-12-06T07:43:35.616088Z"
        }
      ]
    }
  ],
  "next_cursor": "eyJhc19vZiI6MTc5NjU0MzAxNSwiYm91bmRhcnkiOjIsImxhc3QiOlstNi4wMTgzMzQ3NDY0MDE3MzIsLTE3OTY1NDMwMTUuNjA0NjAzLCJhOWY4NmMyMC01MDE4LTQ0N2QtYTgzNy05NmUxOGFjNjExMGUiXSwicXVlcnkiOiJhMmUzODZkOWNmYmI1MGQ0NDVlOGQwYjg4ODUwMGQyY2M0MTAzMDk4M2Q1ZmE2N2U5NzY3MWM5YzRjNzM4ZDQ3IiwidiI6NH0.Co6YtCCxcMHHEFbeh7hDK01vN1k1YqQkXq4n-yuuHrA"
}
```

### 上例推荐游标签名载荷解码（仅为解释，客户端仍原样传 token）

```json
{
  "as_of": 1796543015,
  "boundary": 2,
  "last": [
    -6.018334746401732,
    -1796543015.604603,
    "a9f86c20-5018-447d-a837-96e18ac6110e"
  ],
  "query": "a2e386d9cfbb50d445e8d0b888500d2cc41030983d5fa67e97671c9c4c738d47",
  "v": 4
}
```

### GET /v2/community/posts（同一推荐游标续页）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "35b20d99-5ddd-4520-bb7f-13122ce64654",
      "author": {
        "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "欢迎分享校赛准备经验。",
      "topic_tags": [
        "competition"
      ],
      "post_type": "answer",
      "notice_id": null,
      "contest_id": null,
      "notice_title": null,
      "contest_name": null,
      "status": "visible",
      "created_at": "2026-12-06T07:43:35.693054Z",
      "version": 1,
      "liked": false,
      "like_count": 0,
      "bookmarked": false,
      "bookmark_count": 0,
      "comment_count": 0,
      "preview_comments": []
    }
  ],
  "next_cursor": null
}
```

### PATCH /v2/community/posts/{post_id}（空编辑，版本仍为 2）

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": "全国大学生数学建模竞赛校赛报名通知",
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 2,
  "liked": false,
  "like_count": 1,
  "bookmarked": false,
  "bookmark_count": 1,
  "comment_count": 2
}
```

### GET /v2/community/posts/{post_id}（关联通知撤下，标题为 null）

HTTP 200

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？希望有同学分享经验。",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": null,
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 2,
  "liked": true,
  "like_count": 1,
  "bookmarked": true,
  "bookmark_count": 1,
  "comment_count": 2
}
```

### POST /v2/community/posts（原幂等键重放，通知标题仍为 null）

HTTP 201

```json
{
  "post_id": "a9f86c20-5018-447d-a837-96e18ac6110e",
  "author": {
    "author_id": "dc8e29f1-40c6-4cca-8c2c-97df85e59a7e",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "数学建模校赛报名需要提前组队吗？",
  "topic_tags": [
    "competition"
  ],
  "post_type": "help",
  "notice_id": "module6-sample-notice",
  "contest_id": "C01",
  "notice_title": null,
  "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
  "status": "visible",
  "created_at": "2026-12-06T07:43:35.604603Z",
  "version": 1,
  "liked": false,
  "like_count": 0,
  "bookmarked": false,
  "bookmark_count": 0,
  "comment_count": 0
}
```

### DELETE /v2/community/comments/{comment_id}

HTTP 204

响应体为空。

### DELETE /v2/community/posts/{post_id}

HTTP 204

响应体为空。

### GET 已撤回帖子 → 404

HTTP 404

```json
{
  "error": {
    "code": "community_not_found",
    "message": "内容或用户不存在，或当前不可见",
    "request_id": "9a4ae1ea06b04a088f09c21a42738205"
  }
}
```

### GET 已撤回原帖的评论 → 404

HTTP 404

```json
{
  "error": {
    "code": "community_not_found",
    "message": "内容或用户不存在，或当前不可见",
    "request_id": "bd165b2ec2f14ae795323d36c758c756"
  }
}
```

## 本次提交文件清单

- `backend/src/campus_backend/community/associations.py`
- `backend/src/campus_backend/community/cursor.py`
- `backend/src/campus_backend/community/persistence/repository.py`
- `backend/src/campus_backend/community/ranking.py`
- `backend/src/campus_backend/community/schemas.py`
- `backend/src/campus_backend/community/service.py`
- `backend/tests/test_community_api.py`
- `backend/tests/test_community_associations.py`
- `backend/tests/test_community_boundaries.py`
- `backend/tests/test_community_ranking.py`
- `backend/tests/test_community_recommendations.py`
- `backend/tests/test_community_rules.py`
- `backend/tests/test_community_store.py`
- `docs/verification/module6-backend.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `产品说明-2026-11-28.md`
- `工程各模块交付要求.md`
