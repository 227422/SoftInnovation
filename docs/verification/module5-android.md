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

## 静态核查与环境说明

- **静态核查已通过**：32 个改动/新增 Kotlin 文件全部通过界定符平衡检查、全仓引用与 `when` 详尽分支核查、`git diff --check` 无格式问题。
- **诚实说明（构建与单测待在本机配好 Android/JDK 环境后实跑）**：当前 Mac 未安装 JDK、Android Studio、Android SDK 与 `~/.gradle`（遵守 `AGENTS.md` 红线，未私自下载大体积工具链）。以下全部针对性单测已编写就绪，待在具备 JDK 17+ 与 Android SDK 的机器上运行复验：
  - 新增 `NoticeV2MappersAndRepositoryTest.kt`（v2 严格映射、参数省略、切号迟到响应隔离、GET 关注持久化、404/资料保存缓存失效、取消关注缓存失效与同态 v0、已读串行协调与旧 GET 防覆盖、服务端截止日期展示）；
  - 扩展 `ErrorDecoderTest.kt`、`QuestionnaireAnswersTest.kt`（60/61 码点、emoji、组合字符、25 个空白字符 vs `U+001C–001F`、跨页草稿隔离）；
  - 修正 `RealServerIntegrationTest.kt`（拆分为登录态 `noticesV2("browse")` 成功与退出后返回 `SessionInvalid`）。

## 复验命令（在装有 JDK 17+ / Android SDK 的机器执行）

```sh
cd android
./gradlew :app:testDevDebugUnitTest :app:testDemoDebugUnitTest
./gradlew :app:assembleDevDebug :app:assembleDemoDebug
```
