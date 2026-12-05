# 模块 1 微调与模块 4 订阅服务 Implementation Plan

> **For agentic workers:** 使用已批准方案分工实施，先写针对性失败测试，统一集成审查和提交。

**Goal:** 修正问卷和身份交接，交付可调用的个人订阅服务及截止时间契约。
**Architecture:** 复用画像、问卷、NoticeStore、DecisionStore 与 PolicyRow；新增 subscriptions 服务负责资格、展示信息和签名时间游标。模块 5 HTTP 与安卓留到下一轮。
**Tech Stack:** 已有 Python 3.12、SQLAlchemy、Pydantic、pytest；无新增依赖。
**Spec:** 工程各模块交付要求.md 第 1、3、4、5 节，加本次用户确认的截止透传、随机游标签名兜底和政策权威来源约定。

## Global Constraints
- 仅 users.nickname 新增可空字段及迁移，不提供昵称编辑接口。
- 密钥只读环境变量或显式注入，未配置时用进程内随机值；不硬编码。
- 赛事复用 notice_decisions/contests.py 和 PolicyRow，不读旧目录 policy、不特判 B01。
- 不动安卓、不更换模型、不新增依赖、不联网下载；仅相关测试。
- 统一显式暂存文件并提交独立 commit。

## Review Focus
- 首屏之后新增通知（包括较早发布日期）不能混入后页。
- 缺失入学年份不能掩盖其他明确身份不符。
- 政策待核不能抹掉 Q4 方向命中；学院隔离。
- 保存签名的学籍门禁和失败原子性不能被内部调用绕过。
- 政策修改、撤下、截止须以当前有效状态判断，游标不得固化过期资格。

### Task 1: 模块 1
**Files:** questionnaire/、profile/service.py、auth/、migrations/versions/0010_user_nickname.py、test_questionnaire.py、昵称迁移测试。
**Interfaces:** require_complete_profile(profile) -> profile；project(...)[for_notices]含admission_year；public_author读取公开昵称。
- [x] 新增失败测试：q6_5、q5_3、Unicode边界、四项缺失、昵称兜底和升级保留用户。
- [x] 最小实现并运行相关问卷、画像和迁移测试。

### Task 2: 身份口径
**Files:** notice_decisions/{eligibility,validation,audience}.py、classification/audience_scope.py 和对应测试。
**Interfaces:** audience_match(audience,identity) -> match|mismatch|unknown；normalize_audience(audience,payload)。
- [x] 新增失败测试：年级与入学年份独立、毕业届次、旧数据、组内排除优先。
- [x] 实现并验证真实判定入口与旧分类路径。

### Task 3: 订阅服务
**Files:** subscriptions/{service,cursor,contests}.py、providers.py、必要通知/判定存储读取接口、test_subscriptions.py。
**Interfaces:** SubscriptionService.subscribed(user_id,cursor=None,limit=20,category=None,q4_match=None,contest_badge=None) -> dict Page<NoticeRef>。
- [x] 写服务资格、Q4/角标、稳定分页和游标错误测试并确认失败。
- [x] 实现温和黑名单、当前判定读取、按学院计算Q4、环境签名及进程随机兜底。
- [x] 验证超过100条、空日期、同时间、新采入、筛选交集、撤下、旧版本及政策更新。

### Task 4: 契约与交付
**Files:** 工程各模块交付要求.md、test_module_handoff_materials.py、双共用文档、docs/verification/module14-backend.md。
- [x] E/F、NoticeRef/Card增加必传open_state和可空closes_at，断言D→E→F一致。
- [x] 运行四组相关验证，独立审查，修复发现；记录实际证据。
- [x] 原地更新共用快照，显式git add本次文件，独立提交并列出完整清单。

## 执行结果
四组验证共301项通过；独立审查的两项问题均修复并补回归。最终范围和命令见 ../../verification/module14-backend.md。游标补充签名的可用版本集合，以保证同版本重处理及延迟发布不扰动后页。
