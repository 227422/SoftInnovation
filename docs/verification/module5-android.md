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
   - 新增 `QuestionnaireDraftStore`（按环境+账号持久化隔离）：保存问卷遇 `422 profile_incomplete` 保留草稿并引导去 `ProfileSetupScreen`，保存学籍后自动返回问卷恢复草稿；首次登录资料页提供「暂不填写，先逛逛全部通知」入口直达 `browse`。
   - `OfflineNoticeRepository` 与 `MockData` 同步适配 v2 三视图、发布时间排序、游标分页、同态关注、幂等已读和 60 码点签名校验。

## 现行边界处理

下列处理已写入代码；安卓编译、单测和真机验证仍待具备工具链的环境实跑：
1. `AuthGeneration` 世代类型统一为 `Int`，修正单测中的 `authGen.next()` 调用，消除编译阻塞；
2. `HomeScreen.loadMore()` 回包（含失败分支）改为读取最新 UI 状态后再合并，避免覆盖翻页期间的关注变更；
3. `HomeScreen.toggleFollow()` 按回调时当前实际视图（`rememberUpdatedState`）决定是否移除条目，杜绝跨视图切换后误删「全部/订阅」条目；
4. `RealNoticeRepository.page()` 新鲜 `following` 响应在 `FollowStore` 合并后同步过滤未关注条目，消除刷新与取消关注交叠残留；
5. `HomeScreen` 仅在 `items.isEmpty() && nextCursor == null` 时展示空态，清空当前页但仍有后续游标时保留加载入口；
6. `QuestionnaireDraftStore` 持久化至 `KeyValueStore`（按环境+账号隔离，提交/退出即清），且 `FakeSessionRepository` 同步持久化演示会话（主动退出时清除），旋转屏幕重建后 `dev` 与 `demo` 均保持登录并保留草稿；
7. `OfflineNoticeRepository` 接通样例学籍门禁与问卷 Q2 类别映射，使实际 `demo` 装配可执行 422 学籍门禁与 Q2 订阅筛选；
8. `QuestionnaireScreen` 响应 `SessionState.Failed` 并提供重试。公共 `SessionRepositoryImpl.restore()` 在仓库独立的 `SupervisorJob` 作用域执行恢复，同一认证世代复用在途请求；页面只等待状态落地，退出页面取消等待不会丢弃 200/401/503 结果。任务自身异常或取消时，仅在任务仍有效、世代未变且状态仍为 `Loading` 时回退 `Failed`。终态提交与在途任务清理位于同一临界区，立即重试不会误复用已失败的旧任务；状态提交、兜底及任务清理完成后才释放正常等待者，保留既有 `runTest` 同步断言语义。
9. `ApiClient` 保留原有无参恢复方法，另以内部重载接收仓库捕获的世代，避免后台调度后借用新登录的世代；过时请求在发出前拒绝，已发出请求沿用既有 Cookie 世代保护。HTTP 接口不变，`QuestionnaireScreen`、`AuthScreen` 和 `AppRoot` 无需分别打补丁。

## 静态核查与环境说明

- **本次已执行检查**：`/usr/bin/python3 -m unittest tools/test_project_docs.py -v` 8/8 通过，`git diff --check` 通过。3 个改动 Kotlin 文件（`SessionRepositoryImpl.kt`、`ApiClient.kt`、`SessionRecoveryTest.kt`）的界定符、字符串与注释结构检查通过；人工核对导入、类型与调用签名、`when` 分支、协程取消和世代提交边界，未发现静态可见阻塞。未运行 Kotlin 编译器，这些检查不能代替编译和单测。
- **精准回归已编写、尚未执行**：`SessionRecoveryTest` 新增 11 个用例，以响应闸门和有界等待覆盖首次 503 后取消重试等待者再返回 200/401/503、同世代请求合并、登录/注册/退出后的迟到恢复、任务异常与自身取消兜底、异常后重试，以及过时世代不发送 HTTP；不使用 `Thread.sleep`。保留既有正常恢复的 `runTest` 用例。
- **环境限制**：本机没有可用 Java Runtime，本次未运行 Gradle，也未下载 JDK、Android SDK、依赖或新建虚拟环境。仓库 daemon 配置指定 `toolchainVersion=25`；以下命令供具备对应工具链与 Android SDK 的机器复验：

```sh
cd android
./gradlew :app:testDevDebugUnitTest --tests campus.app.core.session.SessionRecoveryTest --tests campus.app.core.session.AuthGenerationCookieJarTest
./gradlew :app:testDemoDebugUnitTest --tests campus.app.core.session.SessionRecoveryTest --tests campus.app.core.session.AuthGenerationCookieJarTest
./gradlew :app:assembleDevDebug :app:assembleDemoDebug
```
