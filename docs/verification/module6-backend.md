# 模块 6 后端验收与安卓联调契约

## 验收范围与结果

本轮交付社区后端、`0012_community` 数据库迁移和接口契约；安卓页面由另一协作者后续接入。只在临时 SQLite 验证，未升级或写入运行数据库。没有新增依赖、虚拟环境、模型或图片上传设施。

**结果：495 项测试全部通过**，耗时 34.03 秒；只有一条既有 Starlette/AnyIO 弃用提示。包含 75 项新增社区规则、HTTP、存储、迁移与审查回归，以及相关认证、画像、问卷、通知、架构和文档检查。独立代码审查未留交付阻断项。

已验证 `0011 → 0012 → 0011`：在外键开启且七张社区表均有数据时回退，既有表数据逐表保持一致。`test_migrated_schema_matches_current_models` 通过；产品接口表与全部 42 个已注册操作一致（本轮新增 15 个）。并发相同发帖请求只创建一帖；相同版本的并发编辑仅一个成功；两连接快照保证评论计数和预览一致。

## 固定口径

- 所有接口要求登录，所有写接口要求 `X-CSRF-Token`。发帖、评论和举报还要求 8–128 字符的 `Idempotency-Key`；同账号、同操作路径、同键重放复用创建结果，不同内容返回 `409 key_payload_conflict`。重放前重新检查学籍门禁与目标当前可见性，不返还已移除内容。
- 发帖和评论必须具有学校、学院、专业、年级，缺失返回 `422 profile_incomplete`。浏览、点赞、收藏、关注和举报不要求填写学籍。
- `GET/PATCH /v2/me/public-profile` 返回原始可空昵称、头像与全部 12 个预设头像 ID；PATCH 省略保留，null 清空，昵称纯空白也清空。昵称按指定 25 个 Unicode White_Space 去首尾后最多 24 码点；发帖 1–2000、评论 1–500、举报理由 5–200，均去首尾空白，不归一化。`topic_tags` 保序去重后须为 1–3 个现有有效话题。非空请求标识符字段长度为 1–128；未知通知返回 404，非法赛事返回 422。
- 完整 Post、PostCard、PostDetail、Comment 的作者只有嵌套 `author`，不会额外重复顶层作者字段；昵称未设展示“校园同学”。`grade/education_stage/region_name` 来自学籍资料，未填为 null。邮箱和问卷答案永不进入社区响应；签名只在公开主页展示。
- PostCard 的 `preview_comments` 是专用简项，按契约保留扁平 `author_id/nickname`，与完整 Comment 区分。只取 visible 评论，最多 2 条，按 `created_at` **倒序**、同时间 `comment_id` **升序**。Comment 列表按时间升序、同时间 ID 升序，默认 10、最大 50；帖子默认 20、最大 50。PostDetail 不嵌入整页评论，客户端单独分页请求。
- 推荐排序为帖型偏好命中、话题任一命中、发布时间倒序、ID 升序；latest 只按时间倒序、ID 升序。不读取 Q2 做社区过滤；签名不参与推荐。竞赛合法性直接调用 `notice_decisions/contests.py:is_known_contest`，通知挂靠复用 `NoticeReader.visible_context`。
- 签名游标包含首屏最大序号、末项排序键及定长匹配摘要；长度不随帖子数量增长。绑定账号、排序及全部筛选条件，推荐模式还绑定社区画像。新建内容不插入旧批次；撤回、待审和移除立即跳过。活跃排序/筛选匹配组被编辑改变时返回 `409 list_changed`；不影响交集与排序组的正文修改不重置分页。伪造、损坏游标返回 `422 invalid_cursor`，调整 limit 可继续分页。关注/收藏状态实时读取。
- 可见帖上的非作者修改或删除返回 403；他人不可见内容统一 404，作者重复撤回自身内容为 204。评论回复只存同帖可见评论的一个指向；原被回复评论撤回后 `reply_to_nickname=null`，不会嵌套返回评论树。
- 点赞、收藏和关注是幂等目标状态写入。评论数从 visible 评论实时统计；一次读取使用同一数据库快照，避免并发评论使数量和预览矛盾。本人关注自己返回 422。
- 帖子/评论撤回为软删除。模块 7 调用 `CommunityService.moderate_report(report_id, action="remove"|"keep", moderator_id=..., reason=...)`；调用方负责管理员鉴权，本轮未增加公开审核 HTTP 接口。审核记录保留操作人、理由、时间；keep 关闭举报但不会恢复已撤回内容。移除原帖后所有所属评论、互动、回复、举报目标均从公开入口隐藏。
- v2 响应携带 `Cache-Control: no-store`；允许来源可预检 PUT/DELETE，实际写入继续检查 Origin 和 CSRF。

## 配置、迁移与复验

使用已有 Python 3.12+ 后端环境，从仓库根目录运行。数据库连接变量为 `CAMPUS_DATABASE_URL`；`CAMPUS_COMMUNITY_CURSOR_KEY` 是可选游标签名密钥，多进程部署配置相同环境值，不把值写入仓库。未配置时使用进程随机密钥，进程重启须从首屏重新读。

迁移 `0012_community` 接在 `0011_notice_reads` 后，新增七张 `community_*` 表和可空 `users.avatar_key`。回退删除本迁移新增的社区数据和头像列，保留原有账号、会话、画像、问卷、通知等表及数据；部署前应按既有备份策略保留副本。本轮运行库保持原状。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py \
  backend/tests/test_community_rules.py \
  backend/tests/test_community_store.py \
  backend/tests/test_community_migration.py \
  backend/tests/test_architecture.py \
  backend/tests/test_core.py \
  backend/tests/test_auth.py \
  backend/tests/test_auth_service.py \
  backend/tests/test_auth_unicode.py \
  backend/tests/test_profile.py \
  backend/tests/test_profile_service.py \
  backend/tests/test_profile_region.py \
  backend/tests/test_questionnaire.py \
  backend/tests/test_questionnaire_rules.py \
  backend/tests/test_notice_v2_api.py \
  backend/tests/test_notice_v2_boundaries.py \
  backend/tests/test_subscriptions.py \
  backend/tests/test_subscription_contests.py \
  backend/tests/test_notice_read_migration.py \
  backend/tests/test_user_nickname_migration.py \
  backend/tests/test_profile_migration.py \
  backend/tests/test_preferences_migration.py \
  backend/tests/test_notice_decision_migration.py \
  backend/tests/test_integration.py \
  backend/tests/test_module_handoff_materials.py \
  tools/test_project_docs.py
```

当前实现针对首版 SQLite 规模；帖子候选及定长匹配摘要仍在服务内扫描计算，数据量增长后可将筛选、聚合与分页下推存储层。未交付安卓联调、管理端身份授权/UI、图床、复杂推荐、消息中心或设备推送。

## 核心接口真实 JSON 响应

以下均由真实 FastAPI 路由、服务与数据库返回：临时库先完整迁移到 0012，再创建两个测试学生和一条通知，依次执行操作。ID、时间、计数和游标保留原响应；用户凭据、请求 Cookie 和 CSRF 值未记录。示例随操作执行时点变化，例如列表读取在互动后，发帖响应在互动前；用于安卓按字段与类型对齐。204 表示响应体为空。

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
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "author": {
    "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
  "status": "visible",
  "created_at": "2026-12-06T04:46:11.694266Z",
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
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "author": {
    "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
  "status": "visible",
  "created_at": "2026-12-06T04:46:11.694266Z",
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
  "comment_id": "dfa614ca-bf92-4801-9476-dd4732363d0f",
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "author": {
    "author_id": "f215039e-268e-4752-9555-47fe544ff0f4",
    "nickname": "小周",
    "avatar_key": null,
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "建议先看校赛通知，再确认报名要求。",
  "status": "visible",
  "created_at": "2026-12-06T04:46:11.701904Z",
  "reply_to_comment_id": null,
  "reply_to_nickname": null
}
```

### POST /v2/community/posts/{post_id}/comments（单层回复）

HTTP 201

```json
{
  "comment_id": "3cd6f65a-5623-4885-a3ad-41c38009c5db",
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "author": {
    "author_id": "65a16184-521a-412f-948b-c3d49651137a",
    "nickname": "校园小林",
    "avatar_key": "campus_03",
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "谢谢，我再核对一下通知。",
  "status": "visible",
  "created_at": "2026-12-06T04:46:11.705651Z",
  "reply_to_comment_id": "dfa614ca-bf92-4801-9476-dd4732363d0f",
  "reply_to_nickname": "小周"
}
```

### PUT /v2/community/posts/{post_id}/like

HTTP 200

```json
{
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "liked": true,
  "like_count": 1
}
```

### PUT /v2/community/posts/{post_id}/bookmark

HTTP 200

```json
{
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "bookmarked": true,
  "bookmark_count": 1
}
```

### PUT /v2/community/users/{user_id}/follow

HTTP 200

```json
{
  "user_id": "65a16184-521a-412f-948b-c3d49651137a",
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
      "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
      "author": {
        "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
      "status": "visible",
      "created_at": "2026-12-06T04:46:11.694266Z",
      "version": 2,
      "liked": true,
      "like_count": 1,
      "bookmarked": true,
      "bookmark_count": 1,
      "comment_count": 2,
      "preview_comments": [
        {
          "comment_id": "3cd6f65a-5623-4885-a3ad-41c38009c5db",
          "author_id": "65a16184-521a-412f-948b-c3d49651137a",
          "nickname": "校园小林",
          "body": "谢谢，我再核对一下通知。",
          "created_at": "2026-12-06T04:46:11.705651Z"
        },
        {
          "comment_id": "dfa614ca-bf92-4801-9476-dd4732363d0f",
          "author_id": "f215039e-268e-4752-9555-47fe544ff0f4",
          "nickname": "小周",
          "body": "建议先看校赛通知，再确认报名要求。",
          "created_at": "2026-12-06T04:46:11.701904Z"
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
  "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
  "author": {
    "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
  "status": "visible",
  "created_at": "2026-12-06T04:46:11.694266Z",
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
      "comment_id": "dfa614ca-bf92-4801-9476-dd4732363d0f",
      "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
      "author": {
        "author_id": "f215039e-268e-4752-9555-47fe544ff0f4",
        "nickname": "小周",
        "avatar_key": null,
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "建议先看校赛通知，再确认报名要求。",
      "status": "visible",
      "created_at": "2026-12-06T04:46:11.701904Z",
      "reply_to_comment_id": null,
      "reply_to_nickname": null
    },
    {
      "comment_id": "3cd6f65a-5623-4885-a3ad-41c38009c5db",
      "post_id": "52dc9d6d-3664-40c9-a706-55eec7afc37f",
      "author": {
        "author_id": "65a16184-521a-412f-948b-c3d49651137a",
        "nickname": "校园小林",
        "avatar_key": "campus_03",
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "谢谢，我再核对一下通知。",
      "status": "visible",
      "created_at": "2026-12-06T04:46:11.705651Z",
      "reply_to_comment_id": "dfa614ca-bf92-4801-9476-dd4732363d0f",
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
  "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
  "report_id": "cac2cca3-5e4f-4ce0-a0cf-2a78a2b943e9",
  "status": "open"
}
```

### PATCH 他人帖子 → 403

HTTP 403

```json
{
  "error": {
    "code": "not_author",
    "message": "只能修改或撤回自己发布的内容",
    "request_id": "da78014899ee4431a1f8fc8e914e3682"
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
    "request_id": "9d0a812107fd4cd0a6da7cd798e0be83"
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
    "request_id": "cbe2354bf11e41158f5e0e956802b053"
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
    "request_id": "ba8c53f0f4854eb0b1b71bca50f6a0ea"
  }
}
```

### GET /v2/community/posts?sort=latest&limit=1（带游标）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "f3cf1b36-ea2b-45d2-bc73-844677eb9003",
      "author": {
        "author_id": "65a16184-521a-412f-948b-c3d49651137a",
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
      "status": "visible",
      "created_at": "2026-12-06T04:46:11.778422Z",
      "version": 1,
      "liked": false,
      "like_count": 0,
      "bookmarked": false,
      "bookmark_count": 0,
      "comment_count": 0,
      "preview_comments": []
    }
  ],
  "next_cursor": "eyJib3VuZGFyeSI6MiwibGFzdCI6Wy0xNzk2NTMyMzcxLjc3ODQyMiwiZjNjZjFiMzYtZWEyYi00NWQyLWJjNzMtODQ0Njc3ZWI5MDAzIl0sInF1ZXJ5IjoiNWU3NTQ4MWM3MjJhNjliMTc5NjBjNmJhMDhkZjViNjAxOWI0ODY3ZTUyZDcxOTQ5YjUyNjk3YTZkYmQ3OWQzMSIsInJldmlzaW9uIjoiNzQyMzRlOThhZmU3NDk4ZmI1ZGFmMWYzNmFjMmQ3OGFjYzMzOTQ2NGY5NTA3MDNiOGMwMTk4OTJmOTgyYjkwYiIsInYiOjJ9.tKGgIMclsIJ86WCsp7D4LeOC9dbS9dcMcP74jfBCrUg"
}
```

### GET 改变游标排序条件 → 409

HTTP 409

```json
{
  "error": {
    "code": "list_changed",
    "message": "账号、排序偏好或筛选条件已变化，请重新读取首屏",
    "request_id": "44bbda237e4843278fd763035cc490fd"
  }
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
    "request_id": "040a9bd1d7a441aa9492c1a746dce4f2"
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
    "request_id": "9e93f9dc03404a51aa7da3988e268379"
  }
}
```

## 本次提交文件清单

- `backend/migrations/versions/0012_community.py`
- `backend/src/campus_backend/app.py`
- `backend/src/campus_backend/auth/persistence/models.py`
- `backend/src/campus_backend/community/__init__.py`
- `backend/src/campus_backend/community/cursor.py`
- `backend/src/campus_backend/community/persistence/__init__.py`
- `backend/src/campus_backend/community/persistence/models.py`
- `backend/src/campus_backend/community/persistence/repository.py`
- `backend/src/campus_backend/community/ports.py`
- `backend/src/campus_backend/community/ranking.py`
- `backend/src/campus_backend/community/router.py`
- `backend/src/campus_backend/community/schemas.py`
- `backend/src/campus_backend/community/service.py`
- `backend/src/campus_backend/core/http.py`
- `backend/src/campus_backend/metadata.py`
- `backend/src/campus_backend/profile/v2_router.py`
- `backend/src/campus_backend/providers.py`
- `backend/src/campus_backend/questionnaire/service.py`
- `backend/tests/test_architecture.py`
- `backend/tests/test_community_api.py`
- `backend/tests/test_community_boundaries.py`
- `backend/tests/test_community_migration.py`
- `backend/tests/test_community_rules.py`
- `backend/tests/test_community_store.py`
- `backend/tests/test_integration.py`
- `backend/tests/test_module_handoff_materials.py`
- `backend/tests/test_notice_read_migration.py`
- `docs/verification/module6-backend.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `tools/test_project_docs.py`
- `产品说明-2026-11-28.md`
- `工程各模块交付要求.md`
- `项目板块划分简要.md`
