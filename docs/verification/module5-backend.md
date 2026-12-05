# 模块 5 后端验收记录

本轮从 `d3aabe5` 接续，范围为 v2 通知列表、详情、幂等已读，以及旧 v1 可见性与关注同态兼容。安卓下一轮接入；当前运行数据库未迁移，未部署。

## 验收结果

- 基线相关检查 78 项通过。
- 新 v2 路由初次测试 25 项失败，已读 API 初次测试 9 项失败，均因接口尚未实现；实现后首轮 91 项通过。
- 独立补充 25 项 HTTP 边界测试通过；独立审查的 4 项问题由 11 个回归用例确认先失败后通过，修复后相关组合 121 项通过。
- 最终上述范围共 **304 项通过，0 失败**（11.32 秒）；仅一项既有 Starlette/AnyIO 弃用提示。
- 存储测试覆盖同账号同通知并发首次写、相反状态按提交顺序保存、失败回滚；迁移覆盖从 0010 升级、回退仅移除已读表、旧账号/通知/关注完整保留、模型结构比对。
- 文档检查保留归档与工作簿 SHA-256 和既有规则，真实注册接口及接口表一致，共 27 条。
- 一项现有 Starlette/AnyIO 弃用提示；没有新增依赖或测试失败。

## 运行方法

从仓库根目录使用已有后端 Python 环境；测试通过 PYTHONPATH 指向主仓代码。测试使用临时 SQLite，不访问运行库，不调用外部模型 API。

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_notice_v2_api.py \
  backend/tests/test_notice_v2_boundaries.py \
  backend/tests/test_notice_consistency.py \
  backend/tests/test_notice_read_api.py \
  backend/tests/test_notice_read_storage.py \
  backend/tests/test_notice_read_migration.py \
  backend/tests/test_follow_idempotence.py \
  backend/tests/test_subscriptions.py \
  backend/tests/test_subscription_contests.py \
  backend/tests/test_notice_api.py \
  backend/tests/test_notice_audience.py \
  backend/tests/test_notice_decision_migration.py \
  backend/tests/test_module3_components.py \
  backend/tests/test_architecture.py \
  backend/tests/test_integration.py::test_clean_migration_is_repeatable_and_seed_complete \
  backend/tests/test_module_handoff_materials.py \
  tools/test_project_docs.py
```

## 验收对应关系

| 要求 | 实测覆盖 |
|---|---|
| 三视图与筛选 | 默认订阅、Q2 门禁、101 条中筛出日常、关注先过滤再分页、关闭订阅仍能浏览 |
| 身份一致性 | 未建学籍时 csu 默认和未知身份、未知入学届次放行、明确学院不符/无人适用/待核/排除隐藏；v1/v2 详情与关注统一 |
| 分页 | 同日期按编号、空日期末尾、首屏固定可用批次、新采入留待刷新、变更条件/账号/视图冲突、非法游标 |
| 卡片和详情 | 示例 F 全字段、明确/空截止、完整/部分/仅标题正文、旧可用版本 updating、只输出公开附件字段 |
| 已读 | 无版本/幂等键要求、严格布尔、CSRF、重传/反向切换、登录持久化、账号隔离、不改关注、不可见 404 |
| 关注兼容 | 初始 false 保持 v0 不建行；同态不加版本；陈旧版本仍 409；取消后状态持久化 |
| 迁移与文档 | 0010→0011→0010、空库重复升级、模型一致、27 条路由真实比对、归档及工作簿不变 |

## 独立审查及修复

审查在临时数据上复现以下 4 项问题，均已加回归并修复：

1. 非公开附件：明确 blocked_url、本机/私网及非法端口附件不再列出；正常公开附件下载失败仍显示 unavailable。
2. 关注页两次读取：v1/v2 以同一次关注状态快照同时决定入选与卡片字段，避免返回 starred=false 的关注卡片。
3. 关注写入时序：取得 SQLite 写事务后复核可见性，改判先提交时返回 404，不留下隐藏关注。
4. 首屏重选：订阅交接后需补位时保留首次成员集合，不让新采入通知挤入原批次。

新增复现用例 11 项均观察到 RED→GREEN；修复保持接口与已确认业务范围。补充的 25 项边界用例还通过进程内故障注入验证，账号/Q4 游标绑定、换版重选和学校范围回归会被捕获。

## 边界与后续

- `q4_match` 查询仅接受 `true`，省略表示不限；`contest_badge` 为 confirmed/unverified，两个主动筛选取交集。
- 已读保存到通知编号，原文换版不自动清零。相反请求以服务端最后成功提交为准。
- v1 关注允许省略 expected_version 的历史兼容继续保留；传入版本时先验证，不用已读的无锁口径替代关注版本锁。
- 读取接口不会下载模型或触发模型 API；沿用已有判定/规则兼容路径。部署前需在目标库执行既有 init-db 入口；本轮没有执行运行库升级。
- 安卓接入及真机、部署、设备推送不属于此次后端验收。

## 本次提交文件清单

共 29 个文件；以下均为仓库相对路径。

- `backend/migrations/versions/0011_notice_reads.py`
- `backend/src/campus_backend/app.py`
- `backend/src/campus_backend/follows/persistence/repository.py`
- `backend/src/campus_backend/follows/ports.py`
- `backend/src/campus_backend/follows/router.py`
- `backend/src/campus_backend/notices/persistence/models.py`
- `backend/src/campus_backend/notices/persistence/read_repository.py`
- `backend/src/campus_backend/notices/ports.py`
- `backend/src/campus_backend/notices/router.py`
- `backend/src/campus_backend/notices/schemas.py`
- `backend/src/campus_backend/notices/service.py`
- `backend/src/campus_backend/notices/v2_router.py`
- `backend/src/campus_backend/notices/v2_service.py`
- `backend/src/campus_backend/providers.py`
- `backend/src/campus_backend/subscriptions/query.py`
- `backend/src/campus_backend/subscriptions/service.py`
- `backend/tests/test_follow_idempotence.py`
- `backend/tests/test_integration.py`
- `backend/tests/test_notice_consistency.py`
- `backend/tests/test_notice_read_api.py`
- `backend/tests/test_notice_read_migration.py`
- `backend/tests/test_notice_read_storage.py`
- `backend/tests/test_notice_v2_api.py`
- `backend/tests/test_notice_v2_boundaries.py`
- `docs/verification/module5-backend.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `tools/test_project_docs.py`
- `产品说明-2026-11-28.md`
