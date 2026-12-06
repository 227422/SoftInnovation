# 通知来源、竞赛名单与学生准入验收

## 当前实现

本轮基于 `e2dc215`，按人工确认只收口三处学生公文误判：教师教改项目、单位内部学生统计指令、截止日期中的“日前”。业务实现只改 `student_scope.py`，配套两份测试与三份现状文档；不改 `contests.py`、安卓、数据库结构、公共 HTTP 字段、赛事表或语料，不新增依赖，不操作运行库。

- 两个仓储内部传递 `corrected`，共用 `student_visible` 对人工纠错只使用保存的 audience；null 保持未知，[] 保持无人适用，不从正文二次否决。自动判定仍结合明确正文身份限制；准入、来源、名单与订阅时效门禁不豁免。
- 所有类别都要求存在本校登记来源，空来源或仅未知来源关闭。非竞赛限本院或校级；多栏目读取全部 notice_sources.source_id，任一本院或校级来源即可通过相应检查。
- 竞赛按三种身份处理：未填学院只放校级发布；有名单学院只放本院发布或本院名单命中；无名单学院只放本院或校级发布。首版计算机学院仍为 28 项，其他学院不借用。
- 上述规则共用于 v1/v2 列表、详情、关注、已读和社区关联通知。browse/following/详情不新增 422；subscribed 保留四项学籍门禁。公开 Card/Decision 字段不增加 corrected。
- 白名单主名与别名合并、最长优先，长名后的否定不会被短称穿透；保留既有历史上下文规则及下文列明的已接受边界。严格 match_contest、角标与 Q4 不变。
- 学生范围规则版本 1.3：标题属于教改项目申报/申请、正文有明确教师申报证据时排除，附带学生赛事名称不能获得准入；教师项目招募学生助理仍可准入。“请/欢迎”到学生主体之间不跨越各学院、各单位、各部门、统计、汇总、报送；单位统计学生人数不再绕过行政排除。
- 正文新闻排除的时间/报道信号仅保留“报道|近日”，彻底移除“日前”；截止日期带空格或换行也不触发该分支。明确新闻标题仍按原规则排除，教师赛事名称、日常服务、招聘对象及真实学生参与优先级保持。
- 写卡、充值、补退选、退选、缓考、补考、体测、转专业及招募/招聘对象补入学生证据；真正教工专属、纯新闻、否定学生参与与正文不可读边界仍保留。

来源登记保持原 60 个单位记录与 87 个启用栏目，启用栏目覆盖 33 院级、13 校级。湘雅医学院和国际教育学院为 education；目录外六个教学单位继续保留独立 unit_id，不误作校级。

## 回归证据

先补回归再改实现：初次在基线上得到 19 failed / 145 passed，失败均对应本轮要改的行为。独立复审发现教师项目的学生助理招募只有明确受众、没有“欢迎报名”时会误排；追加正例确认失败后，将新排除限定为项目申报/申请通知，复验通过。原“日前必然作为新闻排除”的测试按本轮新规则调整，同时保留“近日/报道”的新闻排除测试。

指定语料保持原文、标签和行号：六条学生通知继续 eligible，第 1790 行教师项目为 excluded；同时通过 `assess_admission` 与真实 `decide(..., backend='rules')` 入口验证。这里只验证学生准入，不代表其他学校的通知能通过中南大学来源门禁。

| 语料行 | 标题 | 核查点 |
|---|---|---|
| 1974 | 关于举办第十七届全国大学生市场调查与分析大赛校赛的通知 | 截止日期与历届赛事背景 |
| 1554 | 关于做好上海大学2026届优秀毕业生评选工作的通知 | 荣获属于资格条件 |
| 1541 | 关于开展广西师范大学第二届研究生教师技能大赛的通知 | 学生涉师赛事、仅限前的学生主语 |
| 76 | 关于本科生自助办理火车票优惠卡写卡和充值的通知 | 写卡、充值 |
| 1422 | 2026-2027-1学期通选课停开通知（第二批） | 补退选 |
| 943 | 中国中车时代新材2024届春季校园招聘 | 招募对象 |
| 1790 | 关于2026年湖南省普通本科高校教学改革研究项目申报的通知-教务处 | 教师申报项目 excluded，学生赛事仅为指导教师奖励背景 |

另覆盖“请/欢迎”与六类单位统计前缀、教师项目学生助理招募（直接邀请或仅写明确受众），以及第 1974 行仅在截止日期插入空格/换行的变体。

**本轮最终定向回归：9 个后端测试文件，399 passed，无失败或跳过。** 包含准入、学生范围、来源可见性/修复和模块 6 全部五个社区测试文件（含 API）；仅 1 条既有 Starlette/AnyIO 弃用警告。文档检查 8/8 通过；3 个改动 Python 文件解析成功，git diff --check 通过。本轮未重复上轮的 31 文件 / 962 项测试，不将旧成绩作为本轮结果。

在已有 Python 3.12 环境，从主仓根目录复验：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend/src:backend/notice_classifier python -B -m pytest -q -p no:cacheprovider \
  backend/tests/test_admission_gate.py backend/tests/test_notice_student_scope.py \
  backend/tests/test_source_visibility.py backend/tests/test_source_remediation.py \
  backend/tests/test_community_api.py \
  backend/tests/test_community_boundaries.py backend/tests/test_community_migration.py \
  backend/tests/test_community_rules.py backend/tests/test_community_store.py
PYTHONDONTWRITEBYTECODE=1 python -B -m unittest tools/test_project_docs.py -v
git diff --check
```

## 存量与未执行事项

人工取舍接受两条构造的竞赛匹配边界：完整历史从句跨逗号引用名单赛事、引用往届通知中的“本届赛事报名”。两者仍可能误命中宽松名单，本轮不修改 `contests.py`，不继续扩展其正则，也不宣称历史语义所有变体均已覆盖。

来源、人工受众与名单过滤在读取时生效。旧自动准入快照需要维护者通过本机 rejudge 更新；本轮只在临时测试库验证，没有运行维护命令修改运行库。从主仓根目录配置 CAMPUS_DATABASE_URL 后可先预览：

```sh
PYTHONPATH=backend/src:backend/notice_classifier python -m campus_backend.notice_decisions rejudge --dry-run
```

维护者确认预览后去掉 --dry-run 才会写库；--notice-id 可重复限定通知。重判固定 rules、不联网；保留人工修正、原始收录时间、原文历史、政策、已读与关注，结果不变不增版本。

离线快照保持四类共 5 条（4 条真实本院样本与 1 条明确标注的模拟就业样例）；本轮未重跑离线快照检查，未修改或编译安卓。既有工具链与真机联调待办不变。

旧 test_source_audit.py 因基线缺 scripts/quality/audit_sources.py 的 8 个失败不属于本轮回归范围，本轮未重跑或恢复该脚本；现行来源隔离与来源修复测试已纳入上述命令。

## 本次文件清单

共 6 个文件：1 个后端实现、2 个测试、3 份文档。

- `backend/src/campus_backend/classification/student_scope.py`
- `backend/tests/test_admission_gate.py`
- `backend/tests/test_notice_student_scope.py`
- `docs/verification/notice-visibility.md`
- `docs/技术实现记录.md`
- `docs/项目进度简报.md`
