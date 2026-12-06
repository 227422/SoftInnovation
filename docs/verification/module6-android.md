# 模块 6 安卓社区接入与公开资料编辑验收记录

实现基线为 `5320fa6`，并已在源码层修正各轮复审指出的安卓 P1（含草稿与返回栈恢复、评论静默期计数校准与评论重载并发写隔离）。仅改动 `android/` 与项目文档，未改动后端代码、数据库迁移、竞赛工作簿或新增外部 Gradle 依赖。

## 现行交付内容

1. **社区数据模型、严格映射与草稿/离线仓库**
   - `core/model/Community.kt`：定义帖子、分页评论、预览评论、作者公开信息、公开资料（12 套内置校园风预设头像 `campus_01`..`campus_12`）、12 个社区话题目录（与 `问卷与社区标签.json` 一致）以及复用 `SignatureRules` 25 个 Unicode White_Space 的码点校验（`CommunityTextRules`）。
   - `core/network/ApiResult.kt` 与 `core/ui/ErrorText.kt`：补齐 `403 not_author`（`ApiError.NotAuthor`）与 `404 community_not_found`（`ApiError.CommunityNotFound`）错误分类与统一文案。
   - `core/ui/Format.kt`：新增 `DateDisplay.communityTime`，将服务端 UTC/带时区 ISO 时间转为北京时间并按近期相对时间与月日格式展示。
   - `core/network/CommunityMappers.kt`：严格按后端 `community/schemas.py` 映射 `PublicProfile`、`PostCard`（含 `notice_title`、`contest_name` 与 `preview_comments`）、`PostDetail`、`Comment`（含 `reply_to_nickname`）、`UserPage`（顶层展开 `Author` 字段）及互动结果。
   - `core/network/ApiClient.kt`：新增 15 个模块 6 社区与公开资料接口（全量走会话 Cookie、CSRF 与按契约的 `Idempotency-Key`）。
   - `core/data/CommunityDraftStore.kt`、`core/cache/CacheKey.kt` 与 `core/AppContainer.kt`：参照 `QuestionnaireDraftStore` 持久化发帖/编辑草稿与评论草稿（含回复目标摘要与幂等键），按环境与账号隔离，补学籍返回或旋转屏幕后自动恢复，提交成功、主动取消或登出/切号时清除。
   - `core/data/CommunityRepository.kt`：`RealCommunityRepository` 请求前后核对 `(authGeneration, userId)` 防切号迟到响应；`OfflineCommunityRepository` 内置计算机学院演示帖，将帖子、评论、点赞、收藏、关注、举报、幂等记录与单调评论序号持久化到 `KeyValueStore`（旋转重建不丢失），且评论分页改用与真实后端一致的「上界 + 末项序号 + 帖子绑定」键集游标（`seq:<boundary>:<lastSeq>|<postId>`），删除首屏评论后继续翻页不漏评。
2. **社区页面、通知双向联动与状态健壮性**
   - `feature/community/CommunityScreen.kt`：替换底部「社区」占位页，支持 `推荐 / 最新 / 关注 / 收藏` 切换、极简关键词搜索、话题与求助/解惑筛选、游标翻页、互动操作、撤回防连点与右下角 `+` 发帖；同时复用于「某条通知的相关讨论」独立页。
   - `feature/community/CommunityComponents.kt`：预设头像圆标、作者头（头像+昵称+年级+地域+时间）、关联通知/竞赛小蓝条（点击跳通知详情）、最多 2 条评论预览与举报弹窗（5–200 码点校验）。
   - `feature/community/PostComposerScreen.kt`：发帖/编辑页，支持关联通知带入、1–3 话题选择、可选求助/解惑、跨页与旋转草稿恢复、幂等键重试保留、409 版本冲突提示与 422 `profile_incomplete` 学籍补全引导。
   - `feature/community/PostDetailScreen.kt` 与 `feature/community/PostDetailStateLogic.kt`：完整正文（支持长按复制）、关联通知直达、每页 10 条分页评论、单层回复与 422 学籍引导；新发表评论保存在 `localNewComments` 立即展示并与后页去重合并；复用幂等键重放评论或命中已加载 ID 时通过 `CommentCountSyncState` 走静默期校准（仅在全部在途发评/删评落定后发起并接受权威 `commentCount`，被打断的旧校准自动在静默后补发，不覆写并行点赞/收藏）；评论首屏重试与续页 `requiresPageReset` 走独立 `commentsGate` 重载评论，不清空 `postState` 也不丢弃同页在途写结果；删评通过 `deletingCommentIds` + `deletedCommentIds` 防连点且不受陈旧重载回流影响。
   - `feature/community/UserProfileScreen.kt`：同学公开主页，展示公开资料/签名/统计/关注与 TA 的公开帖子；关注回调按目标 `userId` 与最新状态合并（不绑定读重载门禁），作者帖子首屏或翻页失败显式提示并提供重试，不再误显“暂时还没有公开发布的帖子”，续页遇游标失效自动重置重拉。
   - `feature/community/PublicProfileDialog.kt` 与 `feature/mine/MineScreen.kt`：「我的」页新增「公开昵称与预设头像」编辑卡片及「我的主页 / 收藏的帖子」快捷入口。
   - `feature/detail/DetailScreen.kt` 与 `navigation/{Screen,AppRoot}.kt`：通知详情页底部新增「聊聊这条通知 / 找队友」入口，且 `AppRoot` 的 `backStack` 接入 `rememberSaveable`（`ScreenBackStackSaver`），旋转屏幕后完整保留多层返回路径。

## 静态核查与待复验命令

- **已编写精准单测**：`android/app/src/test/java/campus/app/core/data/CommunityMappersAndRepositoryTest.kt`，覆盖严格 JSON 映射、错误码解码、Unicode 码点代理对、UTC→北京时间转换、`RealCommunityRepository` 请求头/参数（`MockWebServer`）、`CommunityDraftStore` 跨页/旋转恢复与账号隔离清除、`PostDetailStateLogic` 与 `CommentCountSyncState` 评论重放计数校准、乱序交错发评/删评静默补发及并发点赞/收藏/陈旧重载过滤，以及 `OfflineCommunityRepository` 学籍门禁、同值编辑不增版、重建实例持久恢复、删除首屏评论后键集翻页不漏评、坏游标与跨帖游标报错、防自关注、撤回级联 404 与公开资料持久化。
- **本机已执行检查**：全部改动 Kotlin 文件的括号/引号/注释平衡与顶层声明核查通过、`ApiError`/`Screen` 分支与函数调用签名核查通过、`tools/test_project_docs.py` 8/8 通过、`git diff --check` 通过。
- **环境限制**：本机未安装 JDK 与 Android SDK，Gradle 编译与单测尚未实跑。请具备 `toolchainVersion=25` 与 Android SDK 的环境在 `android/` 目录执行：

```sh
cd android
./gradlew :app:testDevDebugUnitTest --tests campus.app.core.data.CommunityMappersAndRepositoryTest
./gradlew :app:testDemoDebugUnitTest --tests campus.app.core.data.CommunityMappersAndRepositoryTest
./gradlew :app:testDevDebugUnitTest :app:testDemoDebugUnitTest :app:assembleDevDebug :app:assembleDemoDebug
```
