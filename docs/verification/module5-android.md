# 模块 5 安卓通知页接入与模块 1 前端微调验收记录

实现基线为 `b66da11`。本轮仅改动 `android/` 与共用项目文档，后端与竞赛工作簿未改动；未新增外部 Gradle 依赖。

## 本轮交付内容

1. **v2 通知数据层与防串号保护**
   - `ApiClient` 新增 `GET /v2/me/notices`（`q4_match` 仅筛选时传 `true`，不限时省略）、`GET /v2/me/notices/{id}`、`PUT /v2/me/notices/{id}/read`（严格布尔 `{read: bool}`，不附带版本号或幂等键）。
   - `Mappers` 新增严格 v2 映射（`noticeCardV2` / `noticePageV2` / `noticeDetailV2` / `readStateV2`），必填字段缺失或类型不符返回 `null`；与旧 v1/离线快照解析边界分开。
   - `ErrorDecoder` 与 `ErrorText` 新增 `422 profile_incomplete`、`409 list_changed`、`422 invalid_cursor`（置于通用 409/422 前），保留旧 `feed_changed` 兼容。
   - `RealNoticeRepository` 请求前固定 `(userId, authGeneration, readEpoch)`，响应写回前复核会话代次，阻止切号迟到响应写入缓存/状态；有效网络 GET 将高版本关注持久化至 `FollowStore`；明确 404 立即清除详情及列表缓存；学籍/问卷保存后主动清空该账号 v2 列表缓存；`profile_incomplete`、`list_changed`、`invalid_cursor` 绝不回退旧缓存。
   - 新增 `ReadStateCoordinator`：按 `(userId, noticeId)` 串行协调自动与手动已读写入，阻止旧 GET 覆盖最新写操作，同时允许之后的新刷新接受其他设备状态。
2. **新版通知主页、详情页、4 栏导航与校园蓝白主题**
   - 底部导航调整为 4 栏：`通知 | 社区 | 日程 | 我的`（「日程」为个性化日程表预留说明页，原「关注」整合入「通知」顶部三视图）。
   - `HomeScreen` 实现 `订阅 / 全部 / 关注` 三视图、四类筛选、仅选「竞赛」时展开的二级筛选（切离竞赛自动清空并重置分页）、游标连续翻页与限次自动重置、卡片本院角标/Q4 高亮边框/明确截止日期/已读变灰/右上角一键星标（关注页取消后立即移除）、4 种友好引导/空态。
   - `DetailScreen` 展示标签、来源、发布时间、截止时间与「加入手机日历提醒」占位入口（本轮仅轻提示“即将上线”）、正文非空时仍展示 `access_reason` 补充说明、官方原文链接、附件独立状态展示（识别 `unavailable` 且不因带 URL 隐藏状态）；仅首次真实打开成功自动标读，不覆盖手动未读。
   - 主题配色由默认紫调整为校园蓝白主题（适配深浅色模式）；零新增图标依赖（使用轻量 `AppIcons`）。
3. **模块 1 前端收口与离线包兼容**
   - 新增 `SignatureRules`（按后端同款 25 个 Unicode White_Space 去首尾空白、Unicode 码点限 60、纯空白转 `null`、不截断 emoji 代理对、不归一化组合字符）；超限提示并禁提交。
   - 新增 `QuestionnaireDraftStore`（按环境+账号+代次隔离）：保存问卷遇 `422 profile_incomplete` 保留草稿并引导去 `ProfileSetupScreen`，保存学籍后自动返回问卷恢复草稿；首次登录资料页提供「暂不填写，先逛逛全部通知」入口直达 `browse`。
   - `OfflineNoticeRepository` 与 `MockData` 同步适配 v2 三视图、发布时间排序、游标分页、同态关注、幂等已读和 60 码点签名校验。

## 互审修复记录（基于 Codex 对 `eb0d4ad` 与 `4223553` 的两轮只读审查）

已逐项闭合全部确认缺陷并补齐回归单测：
1. `AuthGeneration` 世代类型统一为 `Int`，修正单测中的 `authGen.next()` 调用，消除编译阻塞；
2. `HomeScreen.loadMore()` 回包（含失败分支）改为读取最新 UI 状态后再合并，避免覆盖翻页期间的关注变更；
3. `HomeScreen.toggleFollow()` 按回调时当前实际视图（`rememberUpdatedState`）决定是否移除条目，杜绝跨视图切换后误删「全部/订阅」条目；
4. `RealNoticeRepository.page()` 新鲜 `following` 响应在 `FollowStore` 合并后同步过滤未关注条目，消除刷新与取消关注交叠残留；
5. `HomeScreen` 仅在 `items.isEmpty() && nextCursor == null` 时展示空态，清空当前页但仍有后续游标时保留加载入口；
6. `QuestionnaireDraftStore` 持久化至 `KeyValueStore`（按环境+账号隔离，提交/退出即清），且 `FakeSessionRepository` 同步持久化演示会话（主动退出时清除），旋转屏幕重建后 `dev` 与 `demo` 均保持登录并保留草稿；
7. `OfflineNoticeRepository` 接通样例学籍门禁与问卷 Q2 类别映射，使实际 `demo` 装配可执行 422 学籍门禁与 Q2 订阅筛选；
8. `QuestionnaireScreen` 响应 `SessionState.Failed` 停止加载并展示错误，点击「重试」时先触发 `session.restore()` 再恢复题库与草稿，避免断网/503 旋转屏幕后永久转圈。

## 静态核查与环境说明

- **静态核查已通过**：全部改动与新增 Kotlin 文件通过界定符平衡检查、全仓 `AuthGeneration`/`QuestionnaireDraftStore` 类型与调用核查、`when` 详尽分支检查及 `git diff --check`；`tools/test_project_docs.py` 8/8 通过。
- **诚实说明（构建与单测待在配置好 Android 工具链的环境实跑）**：当前 Mac 未安装 JDK、Android Studio、Android SDK 与 `~/.gradle`（遵守 `AGENTS.md` 红线，未私自下载大体积工具链）。仓库 `android/gradle/gradle-daemon-jvm.properties` 指定 `toolchainVersion=25`，需在具备匹配 Gradle JVM 工具链（或调整对应 daemon JVM 配置）与 Android SDK 的机器上运行以下复验命令：

```sh
cd android
./gradlew :app:testDevDebugUnitTest :app:testDemoDebugUnitTest
./gradlew :app:assembleDevDebug :app:assembleDemoDebug
```
