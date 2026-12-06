# 模块 6 后端验收与安卓联调契约

## 验收范围与结果

本轮基于 `92d3065` 仅修复四项：移除分页隐藏内容摘要、空编辑不增版、举报审核版本契约、大小写不敏感搜索；安卓仍由另一协作者接入。只在临时 SQLite 验证，未升级或写入运行数据库。没有新增依赖、虚拟环境、模型或图片上传设施。

最终定向验收 **191 项通过**（9.43 秒）：模块 6 的接口、边界、规则、存储与迁移测试，以及架构/ORM 一致性、模块交接文档和项目文档检查。仅有现有 Starlette/AnyIO 弃用警告。独立复核已完成，无遗留阻断项。

新增回归覆盖 removed/pending 隐藏帖位于分页边界内外的情形、关注/收藏页中的无关编辑和软删、空编辑与规范化同值编辑、审核版本冲突与结案重放、Unicode 大小写搜索和两种排序的偏好绑定。边界内隐藏帖用例在基线 `92d3065` 均因错误返回 409 而失败，修复后两例均通过，首屏与同一游标续页响应保持一致。

已验证 `0011 → 0012 → 0011`：在外键开启且七张社区表均有数据时回退，既有表数据逐表保持一致。`test_migrated_schema_matches_current_models` 通过；产品接口表与全部 42 个已注册操作一致（本轮未新增 HTTP 操作）。并发相同发帖请求只创建一帖；相同版本的并发编辑仅一个成功；两连接快照保证评论计数和预览一致。

## 固定口径

- 所有接口要求登录，所有写接口要求 `X-CSRF-Token`。发帖、评论和举报还要求 8–128 字符的 `Idempotency-Key`；同账号、同操作路径、同键重放复用创建结果，不同内容返回 `409 key_payload_conflict`。重放前重新检查学籍门禁与目标当前可见性，不返还已移除内容。
- 发帖和评论必须具有学校、学院、专业、年级，缺失返回 `422 profile_incomplete`。浏览、点赞、收藏、关注和举报不要求填写学籍。
- `GET/PATCH /v2/me/public-profile` 返回原始可空昵称、头像与全部 12 个预设头像 ID；PATCH 省略保留，null 清空，昵称纯空白也清空。昵称按指定 25 个 Unicode White_Space 去首尾后最多 24 码点；发帖 1–2000、评论 1–500、举报理由 5–200，均去首尾空白，不归一化。`topic_tags` 保序去重后须为 1–3 个现有有效话题。非空请求标识符字段长度为 1–128；未知通知返回 404，非法赛事返回 422。
- 完整 Post、PostCard、PostDetail、Comment 的作者只有嵌套 `author`，不会额外重复顶层作者字段；昵称未设展示“校园同学”。`grade/education_stage/region_name` 来自学籍资料，未填为 null。邮箱和问卷答案永不进入社区响应；签名只在公开主页展示。
- PostCard 的 `preview_comments` 是专用简项，按契约保留扁平 `author_id/nickname`，与完整 Comment 区分。只取 visible 评论，最多 2 条，按 `created_at` **倒序**、同时间 `comment_id` **升序**。Comment 列表按时间升序、同时间 ID 升序，默认 10、最大 50；帖子默认 20、最大 50。PostDetail 不嵌入整页评论，客户端单独分页请求。
- 推荐排序为帖型偏好命中、话题任一命中、发布时间倒序、ID 升序；latest 只按时间倒序、ID 升序。不读取 Q2 做社区过滤；签名不参与推荐。竞赛合法性直接调用 `notice_decisions/contests.py:is_known_contest`，通知挂靠复用 `NoticeReader.visible_context`。
- 游标签名载荷仅含 `v/query/boundary/last`，当前格式为 v3：query 绑定账号、排序、社区偏好及全部筛选，boundary 是首屏可见候选最大 sequence，last 是末项排序键。列表只读取 visible 帖子，不读取或哈希 removed/pending 正文。新帖不插入旧批次；无关编辑和软删不产生 409，也不使关注/收藏续页重复。只有绑定条件改变才返回 `409 list_changed`；旧版带摘要、伪造或损坏游标返回 `422 invalid_cursor`。客户端重新读取首屏即可。limit 可调整，关注/收藏状态实时读取。
- 改帖先在写事务内校验 `expected_version`，不匹配返回 `409 version_conflict`；空编辑或经规范化后与当前值完全一致的编辑返回当前视图，不增加版本。
- 关键词 `q` 先按原规则去首尾空白并校验最多 50 码点，再用 `casefold()` 做正文子串匹配和游标绑定。`icpc` 命中 `ICPC`，`python` 命中 `Python`，仅切换关键词大小写不重置分页。
- 可见帖上的非作者修改或删除返回 403；他人不可见内容统一 404，作者重复撤回自身内容为 204。评论回复只存同帖可见评论的一个指向；原被回复评论撤回后 `reply_to_nickname=null`，不会嵌套返回评论树。
- 点赞、收藏和关注是幂等目标状态写入。评论数从 visible 评论实时统计；一次读取使用同一数据库快照，避免并发评论使数量和预览矛盾。本人关注自己返回 422。
- 帖子/评论撤回为软删除。模块 7 调用 `CommunityService.moderate_report(report_id, action="remove"|"keep", moderator_id=..., reason=..., expected_version=...)`；调用方负责管理员鉴权，本轮未增加公开审核 HTTP 接口。举报初始 `version=1/change_id=null`；审核理由用 `clean_text(reason, 1, 200)` 校验，旧版本一律返回 `409 version_conflict`。结案在同一事务写入 `version=2`、新 UUID `change_id`、操作人、规范化理由和时间；提交当前结案版本重复同动作复用原记录，不再增版或产生新 change_id。keep 不会恢复已撤回内容。移除原帖后所有所属评论、互动、回复、举报目标均从公开入口隐藏。
- v2 响应携带 `Cache-Control: no-store`；允许来源可预检 PUT/DELETE，实际写入继续检查 Origin 和 CSRF。

## 配置、迁移与复验

使用已有 Python 3.12+ 后端环境，从仓库根目录运行。数据库连接变量为 `CAMPUS_DATABASE_URL`；`CAMPUS_COMMUNITY_CURSOR_KEY` 是可选游标签名密钥，多进程部署配置相同环境值，不把值写入仓库。未配置时使用进程随机密钥，进程重启须从首屏重新读。

迁移 `0012_community` 接在 `0011_notice_reads` 后，新增七张 `community_*` 表和可空 `users.avatar_key`。因 0012 尚未应用运行库，本轮直接在该迁移和 ORM 增补 `community_reports.version`（非空整数，服务端默认 1）与 `change_id`（可空字符串），没有新建迁移或独立审计表。回退删除本迁移新增的社区数据和头像列，保留原有账号、会话、画像、问卷、通知等表及数据；部署前应按既有备份策略保留副本。本轮运行库保持原状。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py \
  backend/tests/test_community_rules.py \
  backend/tests/test_community_store.py \
  backend/tests/test_community_migration.py \
  backend/tests/test_architecture.py \
  backend/tests/test_module_handoff_materials.py \
  tools/test_project_docs.py
```

P2 技术债：当前仍在服务层筛选、排序可见候选，作者与预览存在逐项查询（N+1）；本轮仅记录，未进行查询重构。未交付安卓联调、管理端身份授权/UI、图床、复杂推荐、消息中心或设备推送。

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

### GET /v2/community/posts?sort=latest&limit=1（v3 游标，本轮独立测试库）

HTTP 200

```json
{
  "items": [
    {
      "post_id": "0b8a726a-dcf3-47ae-be55-30530aaba007",
      "author": {
        "author_id": "7b92c639-e5b5-4c68-8517-be3e125fd4f5",
        "nickname": "校园同学",
        "avatar_key": null,
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "ICPC 备赛经验",
      "topic_tags": [
        "competition"
      ],
      "post_type": "answer",
      "notice_id": null,
      "contest_id": null,
      "status": "visible",
      "created_at": "2026-12-06T05:23:14.643270Z",
      "version": 1,
      "liked": false,
      "like_count": 0,
      "bookmarked": false,
      "bookmark_count": 0,
      "comment_count": 0,
      "preview_comments": []
    }
  ],
  "next_cursor": "eyJib3VuZGFyeSI6MiwibGFzdCI6Wy0xNzk2NTM0NTk0LjY0MzI3LCIwYjhhNzI2YS1kY2YzLTQ3YWUtYmU1NS0zMDUzMGFhYmEwMDciXSwicXVlcnkiOiIxNWI2Y2E1NDZmNzIyYjc3OWIwNzRhMjI0ZGQyMzljZWU3MjE1MjU3YTg4OGQ1ZmQ1NjlmNDVjYWZkMmQxY2E2IiwidiI6M30.Euiagiw-cchohpOWWSKyUmGK5h2V4yJ_-jt_ELmrTFM"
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

## 四项修复的实际响应补充

以下来自本轮完整迁移至修订后 0012 的独立临时库。公共举报 POST 仍返回 report_id/status；审核记录通过可信内部服务交给模块 7。

### 空编辑 PATCH：仅传 expected_version=1，返回版本仍为 1

```json
{
  "post_id": "ccb7ba2d-19a2-469e-b3e4-5ce47d36eaf2",
  "author": {
    "author_id": "7b92c639-e5b5-4c68-8517-be3e125fd4f5",
    "nickname": "校园同学",
    "avatar_key": null,
    "grade": 2,
    "education_stage": "undergraduate",
    "region_name": "湖南长沙"
  },
  "body": "ICPC 与 Python 学习交流",
  "topic_tags": [
    "competition"
  ],
  "post_type": "answer",
  "notice_id": null,
  "contest_id": null,
  "status": "visible",
  "created_at": "2026-12-06T05:23:14.637888Z",
  "version": 1,
  "liked": false,
  "like_count": 0,
  "bookmarked": false,
  "bookmark_count": 0,
  "comment_count": 0
}
```

### GET posts?q=python：匹配正文 Python

```json
{
  "items": [
    {
      "post_id": "ccb7ba2d-19a2-469e-b3e4-5ce47d36eaf2",
      "author": {
        "author_id": "7b92c639-e5b5-4c68-8517-be3e125fd4f5",
        "nickname": "校园同学",
        "avatar_key": null,
        "grade": 2,
        "education_stage": "undergraduate",
        "region_name": "湖南长沙"
      },
      "body": "ICPC 与 Python 学习交流",
      "topic_tags": [
        "competition"
      ],
      "post_type": "answer",
      "notice_id": null,
      "contest_id": null,
      "status": "visible",
      "created_at": "2026-12-06T05:23:14.637888Z",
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

### 内部审核：expected_version=1，keep 结案返回版本 2 和 change_id

```json
{
  "report_id": "4c0a69ec-6554-44be-9162-0c9b2ad5c5af",
  "reporter_id": "7b92c639-e5b5-4c68-8517-be3e125fd4f5",
  "target_type": "post",
  "target_id": "ccb7ba2d-19a2-469e-b3e4-5ce47d36eaf2",
  "reason": "请核查本帖内容",
  "status": "resolved",
  "created_at": 1796534594.655684,
  "action": "keep",
  "moderator_id": "test-maintainer",
  "resolution_reason": "已核对，保留讨论。",
  "resolved_at": 1796534594.657141,
  "version": 2,
  "change_id": "5ba4f398-4481-4330-9b51-b84f6b6164f3"
}
```

## 本次提交文件清单

- `backend/migrations/versions/0012_community.py`
- `backend/src/campus_backend/community/cursor.py`
- `backend/src/campus_backend/community/persistence/models.py`
- `backend/src/campus_backend/community/persistence/repository.py`
- `backend/src/campus_backend/community/ports.py`
- `backend/src/campus_backend/community/service.py`
- `backend/tests/test_community_api.py`
- `backend/tests/test_community_boundaries.py`
- `backend/tests/test_community_migration.py`
- `backend/tests/test_community_rules.py`
- `backend/tests/test_community_store.py`
- `docs/verification/module6-backend.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `产品说明-2026-11-28.md`
- `工程各模块交付要求.md`
