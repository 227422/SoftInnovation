# 通知来源、竞赛名单与学生准入验收

## 当前实现

本轮基于 `99af4fe` 定向修复 1 项 P0 与 6 项 P1。只改后端、对应测试与文档；没有修改安卓、数据库表结构、公共 HTTP 字段、赛事表或语料，没有新增依赖、下载文件或操作运行库。

- 两个仓储内部传递 `corrected`，共用 `student_visible` 对人工纠错只使用保存的 audience；null 保持未知，[] 保持无人适用，不从正文二次否决。自动判定仍结合明确正文身份限制；准入、来源、名单与订阅时效门禁不豁免。
- 所有类别都要求存在本校登记来源，空来源或仅未知来源关闭。非竞赛限本院或校级；多栏目读取全部 notice_sources.source_id，任一本院或校级来源即可通过相应检查。
- 竞赛按三种身份处理：未填学院只放校级发布；有名单学院只放本院发布或本院名单命中；无名单学院只放本院或校级发布。首版计算机学院仍为 28 项，其他学院不借用。
- 上述规则共用于 v1/v2 列表、详情、关注、已读和社区关联通知。browse/following/详情不新增 422；subscribed 保留四项学籍门禁。公开 Card/Decision 字段不增加 corrected。
- 白名单主名与别名合并、最长优先，长名后的否定不会被短称穿透。仅历史回顾不放行，当届赛事报名参考往届作品可以放行。严格 match_contest、角标与 Q4 不变。
- 学生准入规则版本 1.2：数字日期的“日前”不是新闻信号；当前学生报名、申请、评选不因背景成绩或获奖资格排除。教师技能/资格/教育名称不直接等于教职工，学生主语须紧邻限制词，不把“学生实习安全培训仅限教师参加”当学生邀请。
- 写卡、充值、补退选、退选、缓考、补考、体测、转专业及招募/招聘对象补入学生证据；真正教工专属、纯新闻、否定学生参与与正文不可读边界仍保留。

来源登记保持原 60 个单位记录与 87 个启用栏目，启用栏目覆盖 33 院级、13 校级。湘雅医学院和国际教育学院为 education；目录外六个教学单位继续保留独立 unit_id，不误作校级。

## 回归证据

人工受众回归通过真实 `DecisionStore.correct` 维护入口提交（当前没有纠错 HTTP 路由），再完整调用学生 HTTP 接口，覆盖自动受众不可见→人工允许→再次纠错排除。另测 null、空列表、review/excluded、来源和名单门禁，以及不注入 DecisionStore 的旧服务调用。

旧测试只调整受影响的样本设定：未填学院的通用阅读测试使用校级来源；需要检查自动正文限制的记录明确标记 corrected=False。人工纠错测试不伪造纠错结果。

指定语料保持原文、标签和行号，六条均验证为 eligible；这里只验证学生准入，不代表其他学校的通知能通过中南大学来源门禁。

| 语料行 | 标题 | 核查点 |
|---|---|---|
| 1974 | 关于举办第十七届全国大学生市场调查与分析大赛校赛的通知 | 截止日期与历届赛事背景 |
| 1554 | 关于做好上海大学2026届优秀毕业生评选工作的通知 | 荣获属于资格条件 |
| 1541 | 关于开展广西师范大学第二届研究生教师技能大赛的通知 | 学生涉师赛事、仅限前的学生主语 |
| 76 | 关于本科生自助办理火车票优惠卡写卡和充值的通知 | 写卡、充值 |
| 1422 | 2026-2027-1学期通选课停开通知（第二批） | 补退选 |
| 943 | 中国中车时代新材2024届春季校园招聘 | 招募对象 |

**最终定向回归：31 个测试文件，962 passed，无失败或跳过。** 包含模块 6 全部五个社区测试文件和架构检查；仅 1 条既有 Starlette/AnyIO 弃用警告。文档检查 8/8 通过；16 个改动 Python 文件解析成功，内部参数传递及 HTTP 字段边界经静态核查与回归验证，git diff --check 通过。独立复审发现的教师专属培训误放行、正文学生受众遗漏已补测试修正，限定复审无剩余必修项。

在已有 Python 3.12 环境，从主仓根目录复验：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -m pytest -q \
  backend/tests/test_source_visibility.py backend/tests/test_source_remediation.py \
  backend/tests/test_subscriptions.py backend/tests/test_subscription_contests.py \
  backend/tests/test_contest_whitelist.py backend/tests/test_admission_gate.py \
  backend/tests/test_notice_student_scope.py backend/tests/test_notice_rejudge.py \
  backend/tests/test_notice_corrected_visibility.py backend/tests/test_notice_v2_api.py \
  backend/tests/test_notice_v2_boundaries.py backend/tests/test_notice_api.py \
  backend/tests/test_notice_read_api.py backend/tests/test_notice_read_storage.py \
  backend/tests/test_notice_read_migration.py backend/tests/test_notice_consistency.py \
  backend/tests/test_notice_decision_migration.py backend/tests/test_notice_audience.py \
  backend/tests/test_notice_classification.py backend/tests/test_notice_classification_enhancement.py \
  backend/tests/test_notice_cascade.py backend/tests/test_follow_idempotence.py \
  backend/tests/test_offline_notice_visibility.py backend/tests/test_module3_components.py \
  backend/tests/test_collection.py backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py backend/tests/test_community_migration.py \
  backend/tests/test_community_rules.py backend/tests/test_community_store.py \
  backend/tests/test_architecture.py
/usr/bin/python3 -m unittest tools/test_project_docs.py -v
git diff --check
```

## 存量与未执行事项

来源、人工受众与名单过滤在读取时生效。旧自动准入快照需要维护者通过本机 rejudge 更新；本轮只在临时测试库验证，没有运行维护命令修改运行库。从主仓根目录配置 CAMPUS_DATABASE_URL 后可先预览：

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m campus_backend.notice_decisions rejudge --dry-run
```

维护者确认预览后去掉 --dry-run 才会写库；--notice-id 可重复限定通知。重判固定 rules、不联网；保留人工修正、原始收录时间、原文历史、政策、已读与关注，结果不变不增版本。

离线快照保持四类共 5 条（4 条真实本院样本与 1 条明确标注的模拟就业样例）；本轮只运行后端快照检查，未修改或编译安卓。既有工具链与真机联调待办不变。

旧 test_source_audit.py 因基线缺 scripts/quality/audit_sources.py 的 8 个失败不属于本轮回归范围，本轮未重跑或恢复该脚本；现行来源隔离与来源修复测试已纳入上述命令。

## 本次文件清单

共 21 个文件：8 个后端实现、8 个测试、5 份文档。

- `backend/src/campus_backend/classification/student_scope.py`
- `backend/src/campus_backend/notice_decisions/contests.py`
- `backend/src/campus_backend/notice_decisions/persistence/repository.py`
- `backend/src/campus_backend/notices/persistence/repository.py`
- `backend/src/campus_backend/notices/service.py`
- `backend/src/campus_backend/notices/v2_service.py`
- `backend/src/campus_backend/subscriptions/query.py`
- `backend/src/campus_backend/subscriptions/service.py`
- `backend/tests/test_admission_gate.py`
- `backend/tests/test_contest_whitelist.py`
- `backend/tests/test_notice_api.py`
- `backend/tests/test_notice_corrected_visibility.py`（新增）
- `backend/tests/test_notice_student_scope.py`
- `backend/tests/test_notice_v2_api.py`
- `backend/tests/test_source_visibility.py`
- `backend/tests/test_subscriptions.py`
- `docs/verification/notice-visibility.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
- `产品说明-2026-11-28.md`
- `工程各模块交付要求.md`
