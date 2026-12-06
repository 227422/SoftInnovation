# 通知来源、竞赛名单与学生准入验收

## 当前实现

- `runtime_registry.json` 保留原 60 个单位记录和 87 个启用栏目；这些栏目覆盖 46 个单位。湘雅医学院与国际教育学院改为 education 后，在用单位为 33 院级、13 校级。
- 13 个校级单位为本科生院、研究生院、研招办、学工部、校团委、创新创业学院、图书馆、后勤保障部、校医院、党委保卫部、信息与网络中心、国际合作与交流处、教育基金会。
- `sources/visibility.py` 区分发布归属和通知受众。轻合金、电气、人工智能、邓迪国际、国家卓越工程师、国际教育六个目录外教学单位保留独立 unit_id，未知来源不视为校级。
- `student_visible` 共用门禁覆盖 v2 三视图、详情、已读，及 v1 列表、详情、关注与社区关联通知。仓储读取副本补齐全部 notice_sources.source_id，不修改采集原件或 HTTP 字段。
- 非竞赛来源为本院或校级即可；已配置名单学院的竞赛只接受本院发布或本院人工名单主名/别名命中，校级发布不享豁免。首版计算机学院使用 28 项记录。仅历史背景或明确否定关联的赛事提及不构成本次匹配；缺赛道、地区、届次核验不阻止宽松匹配。严格 `match_contest`、认定角标和 Q4 保持原规则。
- 明确学院、年级、入学届次限制先于来源/名单判断；相对“本院”绑定发布学院。无人工名单学院保留原竞赛温和准入。无学院时非竞赛只展示确定校级来源，竞赛不借用计算机名单；browse/following/详情不新增 422，订阅仍保留学籍门禁。
- 默认 rules 需要正向学生对象或专属事务证据，正文够长不是准入证据；行政、教工和纯新闻排除，不确定为 review。本科生可以接收研究生通知。

## 存量重判

来源和名单过滤在读取时生效。旧 `DecisionRow.topic/decision` 准入快照需要通过本机维护命令更新；本轮仅在测试数据库验证，未重写运行库。

从主仓根目录，在已有 Python 3.12 环境配置 `CAMPUS_DATABASE_URL` 后执行：

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m campus_backend.notice_decisions rejudge --dry-run
PYTHONPATH=backend/src:backend/notice_classifier python -m campus_backend.notice_decisions rejudge
```

可重复传 `--notice-id NOTICE_ID` 限定通知，`--at` 接受带时区时间。输出 `scanned/changed/unchanged/skipped_corrected/skipped_stale` 及各准入状态计数；预览不写库。命令固定使用 rules，不因环境配置 cascade 而调用模型或网络。

只重算当前可读版本，明确重新 infer_topics，同步旧分析中的准入、证据与生命周期。人工纠错默认跳过，赛事政策、历史原文、已读和关注均保留。计算继承原始 admitted_at，避免误缩短历史保留期；提交前复查原文、分析、收录时间与人工纠错状态，变化则跳过。判定内容未变不递增版本；相同结果重复运行不写新快照。无数据库迁移。

## 离线演示

快照共 5 条：2 条真实本院升学通知、1 条真实本院竞赛、1 条真实本院研究生奖励金公示，以及 1 条标题和正文明确标注“离线演示”的就业样例。真实样本复用已保存的公开原文；模拟就业无官网原文链接，不代表真实招聘。移除外院无关样本、纯行政报送样本及孤立详情；附件只保留公开字段。

后端测试按计算机学院身份重新判定每条样本，并校验四类齐全、来源归属、列表/详情配对和数量一致。安卓 `OfflineSnapshotTest` 同步验证数量与四类映射；本轮未修改安卓业务页面。

## 验证与限制

**最终定向回归 672 passed**，仅 1 条既有 Starlette/AnyIO 弃用警告。文档检查 `/usr/bin/python3 -m unittest tools/test_project_docs.py -v` **8/8 通过**；`git diff --check` 通过；改动 Python/JSON 完成解析检查，安卓测试改动完成静态核查。测试使用已有环境，没有下载依赖或新建虚拟环境。

独立复审确认必修项闭合：学生参与的否定句不会成为正向证据；明确研究生对象能够准入；六个目录外学院的完整名称与“本院或计算机学院”分别正确处理；全日制等修饰词不遮盖年级/届次；被否定关联的赛事名不能放行无关赛事，另一项真正肯定的赛事仍可命中。重判保留原始收录时间，避免错误缩短竞赛历史保留期。

本轮命令（已有 Python 3.12 环境，主仓根目录执行）：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_source_visibility.py backend/tests/test_subscriptions.py \
  backend/tests/test_notice_v2_api.py backend/tests/test_notice_v2_boundaries.py \
  backend/tests/test_notice_api.py backend/tests/test_notice_read_api.py \
  backend/tests/test_community_api.py backend/tests/test_notice_consistency.py \
  backend/tests/test_notice_read_migration.py backend/tests/test_notice_decision_migration.py \
  backend/tests/test_collection.py backend/tests/test_source_remediation.py \
  backend/tests/test_subscription_contests.py backend/tests/test_contest_whitelist.py \
  backend/tests/test_notice_audience.py backend/tests/test_admission_gate.py \
  backend/tests/test_notice_student_scope.py backend/tests/test_notice_rejudge.py \
  backend/tests/test_offline_notice_visibility.py backend/tests/test_module3_components.py \
  backend/tests/test_architecture.py
/usr/bin/python3 -m unittest tools/test_project_docs.py -v
git diff --check
```

额外尝试的旧 `test_source_audit.py` 有 8 个基线失败，均因基线缺失 `scripts/quality/audit_sources.py`，未恢复旧的一次性脚本。涉及归档恢复、空结果/未知/鉴权区分（三例）、登录跳转白名单、入口导航、来源计划覆盖与重试检查点。

安卓本机没有可用 JDK/Android SDK，Gradle 编译与 Kotlin 单测未运行。具备仓库指定 JVM 工具链及 Android SDK 后，可从 `android/` 执行：

```sh
./gradlew :app:testDevDebugUnitTest --tests campus.app.core.data.OfflineSnapshotTest
./gradlew :app:testDemoDebugUnitTest --tests campus.app.core.data.OfflineSnapshotTest
```

## 本次文件清单

共 51 个文件；详情快照删除表示移除不符合新口径的旧样本。

- 修改：`android/app/src/main/assets/offline/details/14f2a1248fc0806753768f7103ab315849b7861d.json`
- 新增：`android/app/src/main/assets/offline/details/1a9e1f0baec1240a70d21c10d7eedb094f0b200b.json`
- 删除：`android/app/src/main/assets/offline/details/1cc118a161ee1e612eb37fe14f19876a11d34cfe.json`
- 新增：`android/app/src/main/assets/offline/details/2a3f6473e4b903038056989816f0d6e4f7f58700.json`
- 删除：`android/app/src/main/assets/offline/details/2d49ed0c3e06ed0c1ffa048c3a815298fafac7f2.json`
- 删除：`android/app/src/main/assets/offline/details/6b8689812136e6075c6e688328ff952dd03eca72.json`
- 删除：`android/app/src/main/assets/offline/details/7230990796f1d0a73bc1f3e74c1dcb508c338528.json`
- 删除：`android/app/src/main/assets/offline/details/7d30641362d8cfc5b8a553bcd8529f896cb46343.json`
- 删除：`android/app/src/main/assets/offline/details/8408534ae45fb8418c0b136781645ee7270df246.json`
- 修改：`android/app/src/main/assets/offline/details/85ed7e60523cf37e7a8baef209715558c044e122.json`
- 删除：`android/app/src/main/assets/offline/details/8a9cff07080bdb2ee8ff63193eaa39cf67df42e1.json`
- 删除：`android/app/src/main/assets/offline/details/8cfcf391768837349480444d9dfd4ae936c570e9.json`
- 删除：`android/app/src/main/assets/offline/details/9de68345b27e9118bb16271b6ef303fccf31478f.json`
- 删除：`android/app/src/main/assets/offline/details/a380605bb277f5ab416921067b7cc5b61e526beb.json`
- 删除：`android/app/src/main/assets/offline/details/aed020f3c5899eb431b4161cb8ddb71784be2b27.json`
- 删除：`android/app/src/main/assets/offline/details/c5e4e7bdaef72ac2f6b41adba17086bff8719cfc.json`
- 删除：`android/app/src/main/assets/offline/details/dddd4aa2ea0c4508eef904cc297d026a14ade252.json`
- 新增：`android/app/src/main/assets/offline/details/demo-cse-employment.json`
- 删除：`android/app/src/main/assets/offline/details/ee9b6cf9d4ba5c67ed636ef992a20ce56184abc4.json`
- 删除：`android/app/src/main/assets/offline/details/f0df8a18b71b345d539c1b684fb8f3703d20c037.json`
- 修改：`android/app/src/main/assets/offline/feed.json`
- 修改：`android/app/src/test/java/campus/app/core/data/OfflineSnapshotTest.kt`
- 修改：`backend/src/campus_backend/classification/admission.py`
- 修改：`backend/src/campus_backend/classification/student_scope.py`
- 修改：`backend/src/campus_backend/notice_decisions/__main__.py`
- 修改：`backend/src/campus_backend/notice_decisions/contests.py`
- 修改：`backend/src/campus_backend/notice_decisions/eligibility.py`
- 新增：`backend/src/campus_backend/notice_decisions/persistence/rejudge.py`
- 修改：`backend/src/campus_backend/notice_decisions/persistence/repository.py`
- 修改：`backend/src/campus_backend/notices/persistence/repository.py`
- 新增：`backend/src/campus_backend/notices/persistence/source_context.py`
- 修改：`backend/src/campus_backend/notices/service.py`
- 修改：`backend/src/campus_backend/sources/data/runtime_registry.json`
- 新增：`backend/src/campus_backend/sources/visibility.py`
- 修改：`backend/src/campus_backend/subscriptions/query.py`
- 修改：`backend/tests/test_admission_gate.py`
- 新增：`backend/tests/test_contest_whitelist.py`
- 修改：`backend/tests/test_notice_api.py`
- 修改：`backend/tests/test_notice_audience.py`
- 新增：`backend/tests/test_notice_rejudge.py`
- 修改：`backend/tests/test_notice_student_scope.py`
- 修改：`backend/tests/test_notice_v2_api.py`
- 新增：`backend/tests/test_offline_notice_visibility.py`
- 新增：`backend/tests/test_source_visibility.py`
- 修改：`backend/tests/test_subscriptions.py`
- 新增：`docs/verification/notice-visibility.md`
- 修改：`docs/技术实现记录.md`
- 修改：`docs/项目进度简报.md`
- 修改：`产品说明-2026-11-28.md`
- 修改：`工程各模块交付要求.md`
- 修改：`项目板块划分简要.md`
