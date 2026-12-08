# 37 项保留竞赛官网与通知源核验清单（Schedule v1）

> 核验日期：2026-12-08｜适用范围：中南大学计算机学院本科生首版 37 项竞赛主表（[competitions-master.json](competitions-master.json)）
> 原则：所有链接均经工作簿 Sheet4 官方实测链接或公开联网检索二次核验，**零编造链接**；SPA/登录门禁/反爬站点如实标明降级与兜底策略，**严禁绕过反爬或验证码**。

---

## 一、抓取可行性分层总览

| 分层标识 | 赛事数量 | 去重外部官网源 | 工程接入策略 |
| --- | :---: | :---: | --- |
| `direct_html`（校内已有源复用） | 1（`A08`） | 0（直接复用模块二已有校内源） | 直接复用 `runtime_registry.json` 中 `cse.csu.edu.cn` 与 `bksy.csu.edu.cn`，无需新增外部抓取源。 |
| `direct_html`（独立静态/SSR 赛事官网） | 27 | 24（3 组姊妹赛共用官网） | 复用模块二 `collection/http.py` + `collection/html.py`，以独立 `unit_type: "contest_official"` 注册；优先在一阶段启用 Top 8 核心高频赛官网，二阶段扩至全量 24 源。 |
| `spa_or_dynamic_fallback`（SPA / 动态接口 / 强校内转发） | 9 | 按公开未鉴权 JSON 接口或校内源兜底 | 静态 HTML 无法直取正文。优先使用**校内转发源**（如 `cxcygl.csu.edu.cn`、`equ.csu.edu.cn`、`sfl.csu.edu.cn`、`cse.csu.edu.cn`）与**公开只读 JSON 列表接口**（如 PTA/RM 公开公告接口，无反爬拦截前提下），不可抓取时优雅降级为**往届时间基线 + 维护者人工录入**。 |

---

## 二、37 项竞赛官方来源逐项核验表

| 序号 | `contest_id` | 赛事名称 | 推荐星级 | 官方主页 | 官方通知公告入口 | `allowed_hosts` | 抓取分层 | 中南校内主要通道 | 抓取与消歧注意事项 |
| :---: | :---: | --- | :---: | --- | --- | --- | :---: | --- | --- |
| 01 | `A02` | 国际大学生程序设计竞赛 ICPC | 5★ | https://icpc.global/ | https://icpc.pku.edu.cn/tzgg/ | `icpc.pku.edu.cn`, `icpc.global` | `direct_html` | 本科生院、计算机学院 | 北京总部 `/tzgg/` 为静态列表，适合抓区域赛公告与 PDF；校内 4–5 月程序设计赛依赖校内源。 |
| 02 | `A06` | 蓝桥杯—C/C++、Java、Python 编程科目 | 3★ | https://dasai.lanqiao.cn/ | https://dasai.lanqiao.cn/ | `dasai.lanqiao.cn`, `www.lanqiao.cn` | `spa_or_dynamic_fallback` | 计算机学院（偶发转发） | SPA 前端渲染；二阶段可探测公开公告列表接口，否则以校内/人工兜底。 |
| 03 | `A08` | 中南大学大学生软件创新大赛（校赛） | 5★ | https://cse.csu.edu.cn/index/tzgg.htm | https://cse.csu.edu.cn/index/tzgg.htm | `cse.csu.edu.cn`, `bksy.csu.edu.cn` | `direct_html` | 计算机学院（主）、本科生院 | **直接复用校内既有源**，无需新增外部源；与 `A09` 国赛通过校级/全国关键词消歧。 |
| 04 | `A09` | 全国大学生软件创新大赛（国赛） | 5★ | https://www.swcontest.com.cn/ | https://www.swcontest.com.cn/ | `www.swcontest.com.cn`, `swcontest.com.cn` | `direct_html` | 计算机学院、本科生院 | **一阶段优先启用**；注意官网静态页历史上曾出现跨年年份笔误，提取器须结合届次做时间合法性校验。 |
| 05 | `A11` | 全国大学生信息安全竞赛—作品赛 | — | https://www.ciscn.cn/ | https://www.ciscn.cn/announcement | `www.ciscn.cn`, `ciscn.cn` | `direct_html` | 计算机学院、本科生院 | 与 `A12` 共用源；实测偶发响应慢，需配较宽超时；须按“作品赛”消歧，排除非本赛“长城杯”。 |
| 06 | `A12` | 全国大学生信息安全竞赛—创新实践赛(CTF) | — | https://www.ciscn.cn/ | https://www.ciscn.cn/announcement | `www.ciscn.cn`, `ciscn.cn` | `direct_html` | 计算机学院、本科生院 | **一阶段优先启用**；与 `A11` 共用 `ciscn.cn/announcement`，按“创新实践能力赛/CTF”消歧。 |
| 07 | `A13` | 华为 ICT 大赛—实践赛 | — | https://e.huawei.com/cn/talent/ict-academy/#/ict-contest | 同左（Hash SPA） | `e.huawei.com`, `e-file.huawei.com` | `spa_or_dynamic_fallback` | 计算机学院（零星转发） | Hash 路由 SPA，静态爬虫不可读正文；以年度手册 PDF 核对或人工维护为主。 |
| 09 | `AS01` | “中国软件杯”大学生软件设计大赛 | — | http://www.cnsoftbei.com/ | http://www.cnsoftbei.com/ | `www.cnsoftbei.com`, `cnsoftbei.com` | `direct_html` | 依赖官网 | 传统 SSR HTML，适合直接抓取；注意兼容 HTTP/HTTPS，勿与 `A09` 混淆。 |
| 10 | `AS05` | 中国高校计算机大赛—大数据挑战赛 | — | https://nercbds.tsinghua.edu.cn/bdc.html | https://nercbds.tsinghua.edu.cn/bdc/szsm.html | `nercbds.tsinghua.edu.cn`, `www.c4best.cn` | `direct_html` | 依赖官网 | 清华大数据中心专题页为轻量静态 HTML，稳定性高。 |
| 11 | `C05` | 中国国际大学生创新大赛（原互联网+） | 4★ | https://cy.ncss.cn/ | https://cy.ncss.cn/ | `cy.ncss.cn`, `cy.ncss.org.cn`, `cxcygl.csu.edu.cn` | `spa_or_dynamic_fallback` | 双创平台、本科生院、计算机学院 | 官网动态渲染且中南校赛（2026 已前移至 3 月报、4 月赛）强依赖校内通知，**以校内源为主**。 |
| 12 | `C06` | 挑战杯—课外学术科技作品竞赛（大挑/升华杯） | 4★ | http://www.tiaozhanbei.net/ | http://www.tiaozhanbei.net/ | `www.tiaozhanbei.net`, `tiaozhanbei.net`, `gaoxiao.tiaozhanbei.net`, `54sh.csu.edu.cn` | `direct_html` | 校团委升华网、计算机学院 | 奇数年国赛；每届常启年度子域（如 `2025/2027.tiaozhanbei.net`），与 `C07` 须按“大挑/科技作品”消歧。 |
| 13 | `C07` | 挑战杯—创业计划竞赛（小挑/升华杯） | 5★ | http://www.tiaozhanbei.net/ | https://2026.tiaozhanbei.net/ | `www.tiaozhanbei.net`, `2026.tiaozhanbei.net`, `gaoxiao.tiaozhanbei.net`, `54sh.csu.edu.cn` | `direct_html` | 校团委升华网、计算机学院 | 偶数年国赛；与 `C06` 共用主站体系，按“小挑/创业计划”消歧；2026 起奖制改为特/一/二/三等奖。 |
| 14 | `C10` | 中国大学生服务外包大赛—企业命题类 A | 5★ | https://www.fwwb.org.cn/ | https://www.fwwb.org.cn/index.php?s=/Home/Index/announcement | `www.fwwb.org.cn`, `fwwb.org.cn` | `direct_html` | 计算机学院、本科生院 | **一阶段优先启用**；服务端 HTML 结构清晰稳定，与 `C11` 共用源，通知内按 A/B 类截稿时间拆分。 |
| 15 | `C11` | 中国大学生服务外包大赛—创业实践类 B | 5★ | https://www.fwwb.org.cn/ | https://www.fwwb.org.cn/index.php?s=/Home/Index/announcement | `www.fwwb.org.cn`, `fwwb.org.cn` | `direct_html` | 计算机学院（B类校赛限2队）、本科生院 | 与 `C10` 共用官网源，但 3 月初校内 B 类选拔（全校限 2 队）极度依赖计算机学院通知。 |
| 16 | `C14` | 中国机器人大赛暨 RoboCup 中国赛 | — | http://crc.drct-caa.org.cn/ | http://crc.drct-caa.org.cn/index.php/index/news | `crc.drct-caa.org.cn` | `direct_html` | 本科生院、电子信息学院 | 官网 `/index.php/index/news` 为标准静态新闻列表，直接可抓。 |
| 17 | `C15` | 全国大学生智能汽车竞赛 | — | http://www.smartcarrace.com/ | http://www.smartcarrace.com/ | `www.smartcarrace.com`, `smartcarrace.com` | `direct_html` | 本科生院、自动化学院 | 官网可抓，须保留**室内（暑期）/室外（年底）**双轨独立节点，不可相互覆盖。 |
| 19 | `N03` | 全国大学生嵌入式芯片与系统设计竞赛 | — | https://www.socchina.net/ | https://www.socchina.net/wx/home?trackType=2 | `www.socchina.net`, `socchina.net` | `spa_or_dynamic_fallback` | 电子信息/自动化/计算机学院 | 前后端分离页面；优先探测其公开通知列表 JSON，否则人工同步年度领板与截稿节点。 |
| 21 | `N07` | 中国机器人及人工智能大赛 | — | https://www.caairobot.com/ | https://www.caairobot.com/ | `www.caairobot.com`, `caairobot.com`, `craic.aicomp.cn` | `direct_html` | 本科生院 | 双官网域名并行（`caairobot.com` + `craic.aicomp.cn`），2026 第 28 届预通知 PDF 托管于后者。 |
| 22 | `B01` | 全国大学生英语竞赛 NECCS C 类 | 5★ | http://www.chinaneccs.cn/ | http://www.chinaneccs.cn/ | `www.chinaneccs.cn`, `chinaneccs.cn`, `equ.csu.edu.cn` | `direct_html` | 本科生院、外国语学院 | 官网抓全国统一初决赛日期；校内报名与缴费窗口（12 月–3 月）必须叠加校内源。 |
| 23 | `B04` | 全国大学生数学竞赛（非数学 A） | 3★ | http://www.cmathc.cn/ | http://www.cmathc.cn/ | `www.cmathc.cn`, `cmathc.cn`, `www.hnssxxh.org.cn`, `www.cms.org.cn` | `direct_html` | 数学与统计学院、本科生院 | 全国官网 + 湖南省数学学会（`hnssxxh.org.cn`）均为传统 HTML，稳定可抓。 |
| 24 | `C08` | 全国大学生电子商务“三创赛” | — | https://www.3chuang.net/ | https://www.3chuang.net/ | `www.3chuang.net`, `3chuang.net`, `equ.csu.edu.cn` | `spa_or_dynamic_fallback` | 创新创业学院、商学院 | Vue SPA（`/#/home`），静态不可直读正文；优先结合校内双创通知 + 人工/接口兜底。 |
| 25 | `C12` | 全国高校商业精英挑战赛—品牌策划 | — | https://www.ccpitcsc.org/ | https://www.ccpitcsc.org/mcdt/ | `www.ccpitcsc.org`, `ccpitcsc.org`, `www.cubec.org.cn`, `ssyth.cubec.org.cn` | `direct_html` | 商学院 | 贸促会商业行业委员会 `/mcdt/` 动态栏为标准 HTML，需按“品牌策划”关键词过滤。 |
| 26 | `C01` | 全国大学生数学建模竞赛（高教社杯） | — | https://www.mcm.edu.cn/ | https://www.mcm.edu.cn/ | `www.mcm.edu.cn`, `mcm.edu.cn` | `direct_html` | 本科生院、数学与统计学院 | **一阶段优先启用**；官网 HTML + PDF 极其规范，校赛与暑期集训叠加本科生院源。 |
| 27 | `C03` | 全国大学生统计建模大赛 | — | https://www.ai-learning.net/ | https://www.ai-learning.net/dstz/ | `www.ai-learning.net`, `ai-learning.net`, `tjjmds.ai-learning.net` | `direct_html` | 数学与统计学院、商学院 | `/dstz/`（大赛通知）与 `/dsdt/`（大赛动态）均为标准 `.jhtml` 静态页，极易抓取。 |
| 28 | `C04` | 全国大学生市场调查与分析大赛（正大杯） | — | http://www.china-cssc.org/ | http://www.china-cssc.org/ | `www.china-cssc.org`, `china-cssc.org` | `direct_html` | 数学与统计学院、商学院 | 中国商业统计学会官网为常规 HTML，结构稳定。 |
| 29 | `A16` | CCF-CSP 计算机软件能力认证 | 5★ | https://www.cspro.org/ | https://www.cspro.org/ | `www.cspro.org`, `cspro.org`, `cse.csu.edu.cn` | `direct_html` | 计算机学院（每次必发+补贴通知） | **一阶段优先启用**；一年 4 次周期性认证，`edition_key` 须按“第 N 次”区分，避免覆盖全年其他场次。 |
| 30 | `AS06` | 中国高校计算机大赛—团体程序设计天梯赛（GPLT） | 4★ | https://gplt.patest.cn/ | https://gplt.patest.cn/notification | `gplt.patest.cn`, `www.c4best.cn` | `spa_or_dynamic_fallback` | 计算机学院、校 ACM 队 | PTA SPA 站点（二阶段可评估其公开通知接口），同时配合 `c4best.cn` 与学院通知兜底。 |
| 31 | `AS07` | 中国高校计算机大赛—网络技术 / 移动应用 / AIGC / AI 创意 | — | http://www.c4best.cn/ | http://www.c4best.cn/ | `www.c4best.cn`, `c4best.cn`, `net.c4best.cn`, `www.appcontest.net` | `direct_html` | 依赖 C4 总网及各赛道官网 | 多赛道合并条目，采集时须填写 `track_key`（如 `network`/`mobile`/`aigc`/`ai_creative`）独立合并节点。 |
| 32 | `N08` | 全国大学生电子设计竞赛（含 TI 杯专题赛） | — | http://nuedc.xjtu.edu.cn/ | http://nuedc.xjtu.edu.cn/ | `nuedc.xjtu.edu.cn`, `www.nuedc-training.com.cn` | `direct_html` | 本科生院、自动化/电院 | 组委会官网与培训网均为传统 HTML；须区分单数年全国赛与双数年 TI 杯专题赛。 |
| 33 | `N09` | 全国大学生物联网设计竞赛（+ 校内物联网创意赛） | — | http://iot.sjtu.edu.cn/ | http://iot.sjtu.edu.cn/ | `iot.sjtu.edu.cn`, `cse.csu.edu.cn` | `direct_html` | 计算机学院（6月底创意赛仅4-5天窗口） | 国赛抓 `iot.sjtu.edu.cn`，校物联网创意赛靠 `cse.csu.edu.cn`，双轨分别留存 `track_key`。 |
| 34 | `C17` | 全国大学生机器人大赛 RoboMaster / RoboCon | — | https://www.robomaster.com/ | https://www.robomaster.com/zh-CN/resource/pages/announcement | `www.robomaster.com`, `robomaster.com`, `www.cnrobocon.net` | `spa_or_dynamic_fallback` | 校内战队招新、本科生院 | RoboMaster 为现代前端 SPA（可评估公开公告接口），RoboCon（`cnrobocon.net`）静态页可辅抓。 |
| 36 | `N10` | “大唐杯”全国大学生新一代信息通信技术大赛 | — | https://dtcup.dtxiaotangren.com/ | https://dtcup.dtxiaotangren.com/ | `dtcup.dtxiaotangren.com` | `spa_or_dynamic_fallback` | 电子信息/计算机学院 | 前后端分离门户，优先观察其公开通知接口或人工核验更新年度省/国赛日期。 |
| 40 | `B05` | “外研社·国才杯”全国大学生外语能力大赛 | — | https://ucc.fltrp.com/ | https://ucc.fltrp.com/ | `ucc.fltrp.com`, `sfl.csu.edu.cn` | `spa_or_dynamic_fallback` | 外国语学院（已在校内注册表）、本科生院 | 官网动态度较高，**优先复用已有校内外国语学院源**同步校赛与报名截止时间。 |
| 47 | `C18` | 中国创新创业大赛 | — | http://www.cxcyds.com/ | http://www.cxcyds.com/ | `www.cxcyds.com`, `cxcyds.com` | `direct_html` | 依赖官网与省科技厅 | 常规 HTML 站点；匹配时严禁与 `C05`（中国国际大学生创新大赛）串号。 |
| 49 | `A17` | CCF CCSP 大学生计算机系统与程序设计竞赛 | 4★ | https://www.ccf.org.cn/ccsp/ | https://www.ccf.org.cn/ccsp/ | `www.ccf.org.cn`, `ccf.org.cn`, `cse.csu.edu.cn` | `direct_html` | 计算机学院（9月下旬遴选） | **一阶段优先启用**；`ccf.org.cn/ccsp/` 为 `.shtml` 静态栏目，严禁与 `A16`（CSP）串号。 |
| 50 | `A18` | CCPC 中国大学生程序设计竞赛 | 5★ | https://ccpc.io/ | https://ccpc.io/ | `ccpc.io`, `www.ccpc.io` | `direct_html` | 本科生院、计算机学院、校 ACM 队 | **一阶段优先启用**；官网结构简洁清晰，静态 HTML 友好。 |
| 51 | `C19` | 美国大学生数学建模竞赛（MCM / ICM） | 2★ | https://www.contest.comap.com/ | https://www.contest.comap.com/undergraduate/contests/mcm/ | `www.contest.comap.com`, `contest.comap.com`, `www.comap.com` | `direct_html` | 学生自主报名 | 英文静态页面；提取开赛/提交时间时须将 EST/UTC 显式换算为 `Asia/Shanghai`（UTC+8）。 |

---

## 三、共用官网源与易混淆赛事消歧矩阵

GPT 在配置 `contest_sources_registry.json` 与模块三赛事匹配规则时，必须严格遵守以下 8 组消歧边界：

1. **`ciscn.cn/announcement` → `A11` vs `A12`**：标题/正文含“作品赛”归 `A11`，含“创新实践能力赛 / 创新实践赛 / CTF / 攻防”归 `A12`；单提“长城杯”而未出现“全国大学生信息安全竞赛”的公告不自动归入 `A12`。
2. **`fwwb.org.cn` → `C10` vs `C11`**：同一篇总通知同时公布 A 类与 B 类提交时间时，允许为两项分别落库 `contest_live_nodes`；单独的“B 类校赛选拔（限 2 队）”只归 `C11`。
3. **`tiaozhanbei.net` + `54sh.csu.edu.cn` → `C06` vs `C07`**：含“大挑 / 课外学术科技作品”归 `C06`（奇数年），含“小挑 / 创业计划”归 `C07`（偶数年）；仅写“升华杯”而无赛别标识时保持 `contest_id=None` 交人工复核，不硬猜。
4. **`c4best.cn` → `AS05` vs `AS06` vs `AS07`**：按赛项名严格拆分（大数据挑战赛 → `AS05`；团体程序设计天梯赛/GPLT → `AS06`；网络技术/移动应用/AIGC/人工智能创意 → `AS07` 且记录 `track_key`）。
5. **软件创新双赛 → `A08` vs `A09` vs `AS01`**：中南校赛归 `A08`；全国大学生软件创新大赛归 `A09`；“中国软件杯”归 `AS01`，三者互不串号。
6. **CCF 双赛 → `A16`（CSP）vs `A17`（CCSP）**：`A16` 使用词边界 `(?<![a-z])csp(?![a-z])` 并显式排除 `ccsp`；`A17` 匹配 `ccsp` 与“大学生计算机系统与程序设计竞赛”。
7. **算法双赛 → `A02`（ICPC）vs `A18`（CCPC）**：`A02` 仅匹配 `ICPC / ACM-ICPC / 国际大学生程序设计竞赛`；`A18` 仅匹配 `CCPC / 中国大学生程序设计竞赛`。
8. **数模双赛 & 双创双赛**：`C01`（高教社杯 CUMCM）显式排除“美国大学生/MCM/ICM/美赛”，`C19` 专接美赛；`C05`（中国国际大学生创新大赛/互联网+）与 `C18`（中国创新创业大赛）通过 `(?<!大学生)中国创新创业大赛` 严格隔离。

---

## 四、官网抓取安全与合规红线（对齐 `AGENTS.md`）

- **复用 SSRF 与域名白名单**：所有官网源必须复用 `backend/src/campus_backend/collection/http.py` 的安全 HTTP 客户端，只允许访问各自声明的 `allowed_hosts`，禁止跳往内网 IP 或任意第三方短链。
- **礼貌频控与断点降级**：单域名请求间隔 ≥ 2 秒，优先发 `If-Modified-Since` / `ETag` 条件请求，定时周期建议每 6–12 小时一次；单源超时（如 `ciscn.cn` 偶发慢响应）只记健康日志并跳过，**绝不阻塞其余源与主业务**。
- **严禁反爬对抗**：对于任何要求登录、弹出验证码（CAPTCHA）或返回 403/WAF 挑战的站点，立即标记该源为降级状态并转交校内源或维护者人工维护，严禁编写绕过逻辑。
- **阶段启用建议**：
  - **校赛阶段（12/15 前）**：先启用 8 个高价值直抓 HTML 官网源（`A09`、`A11/A12`、`C10/C11`、`C01`、`A16`、`A17`、`A02` 北京总部、`A18`）+ 已有校内源（天然覆盖 `A08`、`C05`、`B01`、`N09` 校创意赛等）。
  - **国赛阶段（1/15 前）**：扩充至全部 24 个去重 `direct_html` 外部官网源，并按需接入公开无鉴权的 JSON 接口（如 PTA/RM 公告列表）。
