# 模块 1 微调与模块 4 后端服务验收

实现基线为 `847f1e6`。本轮交付模块 1 微调、年级/届次衔接、模块 4 订阅服务，以及 NoticeRef/Card 的截止字段契约；模块 5 HTTP、幂等已读、安卓和设备提醒未实现。本轮未修改或升级运行中的数据库，迁移仅在测试副本验证。

## 模块 1 与迁移

149 项通过：Q5/Q6 覆盖、精确 Unicode White_Space、60/61 码点及原子拒绝、补充平面与组合字符、四项学籍门禁、幂等重放门禁、真实公开昵称读取和占位；同时回归认证与画像边界。唯一新增迁移 `0010_user_nickname` 增加可空字段，旧账号原字段保持、昵称默认 null，支持降级后重升。

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q backend/tests/test_questionnaire.py backend/tests/test_questionnaire_rules.py backend/tests/test_user_nickname_migration.py backend/tests/test_profile_migration.py backend/tests/test_profile_service.py backend/tests/test_profile.py backend/tests/test_auth.py backend/tests/test_auth_service.py backend/tests/test_auth_unicode.py
```

## 模块 3/4 身份衔接

63 项通过：在读年级和入学年份独立；旧缺字段和旧年份证据兼容；毕业届次不换算；组内 AND、组间 OR，未知不覆盖明确排除；真实发布到 DecisionStore 的判定链路。公开 Decision 形状不增加内部未知标记。

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q backend/tests/test_notice_audience.py backend/tests/test_module3_components.py backend/tests/test_notice_decision_migration.py
```

## 模块 4 订阅、分页与相邻入口

70 项通过：温和黑名单、截止透传与边界瞬间；本院角标、待核赛事独立 Q4、必要技术赛道证据及政策更新/撤回；筛选交集；103 条通知连续翻页、同时间与空日期、新采入、版本更新、同版本重处理、延迟发布回填旧时间；错条件409、非法游标422、配置/注入/进程随机密钥及轮换；学籍门禁和真实问卷→采集→订阅服务装配。既有 v1 列表/详情保持回归通过。

首屏单次查询记录当前已提交可用版本集合（内部 SQLite rowid 按区间压缩放入签名游标），后续使用这些原文版本的稳定发布时间与末项键分页；当前有效判定、截止、政策和撤下另行检查。没有新增分页表。`CAMPUS_NOTICE_CURSOR_KEY` 未配置不影响应用启动；开发进程重启后旧游标签名失效，重新取首屏。多个服务进程若要互通游标需配置同一环境密钥。

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q backend/tests/test_subscriptions.py backend/tests/test_subscription_contests.py backend/tests/test_notice_api.py
```

## 截止契约与文档

19 项通过：D→E→F 的 open_state/closes_at 一致，NoticeRef 与 Card 必传字段、可空截止约定，及已有交接/目录/文档检查。没有增加模块 5 路由。

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q backend/tests/test_module_handoff_materials.py tools/test_project_docs.py
```

## 审查、限制与复验

- 独立审查发现两项问题，均先复现失败再修复：未知毕业届次丢掉明确学院限制；按 processed_at 重建分页导致同版本重处理漏项或延迟发布插入后页。
- 四组总计 301 项通过。只有既存 Starlette/AnyIO 弃用提示，没有新增依赖；复用本机已有 Python 3.12，主仓源码加载，不新建环境、不下载模型、不访问真实模型 API。
- `git diff --check` 通过。竞赛工作簿、旧 competitions.json、安卓源码均未修改；未特判 B01，管理员后续通过 PolicyRow 补录同届有效政策即可生效。
- 模块 4 仅服务层交付：模块 5 下一轮从会话取得 user_id，调用 `get_subscription_service`，补齐 Card 与同口径详情及幂等已读；前端再按非空 closes_at 显示截止日期。
- `subscription_eligible(strict=True)` 只是身份/时效子判定，设备提醒还须独立核对开关、竞赛认定与 Q4、投递幂等和回执。当前无发送任务。
- 当前查询适配项目已有 SQLite，规模扩大后可优化批量读取；恢复或重建数据库后重新取首屏。

完整提交范围见[实际改动文件清单](module14-changed-files.txt)，共 37 个文件。
