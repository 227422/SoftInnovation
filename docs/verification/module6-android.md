# 模块 6 安卓社区接入与公开资料编辑验收记录

实现基线为 `5320fa6`。本轮仅改动 `android/` 与项目文档，未改动后端代码、数据库迁移、竞赛工作簿或新增外部 Gradle 依赖。

## 本轮交付内容

1. **社区数据模型、严格映射与防串号仓库**
   - `core/model/Community.kt`：定义帖子、分页评论、预览评论、作者公开信息、公开资料（12 套内置校园风预设头像 `campus_01`..`campus_12`）、12 个社区话题目录（与 `问卷与社区标签.json` 一致）以及复用 `SignatureRules` 25 个 Unicode White_Space 的码点校验（`CommunityTextRules`）。
   - `core/network/ApiResult.kt` 与 `core/ui/ErrorText.kt`：补齐 `403 not_author`（`ApiError.NotAuthor`）与 `404 community_not_found`（`ApiError.CommunityNotFound`）错误分类与统一文案。
   - `core/ui/Format.kt`：新增 `DateDisplay.communityTime`，将服务端 UTC/带时区 ISO 时间转为北京时间并按近期相对时间与月日格式展示。
   - `core/network/CommunityMappers.kt`：严格按后端 `community/schemas.py` 映射 `PublicProfile`、`PostCard`（含 `notice_title`、`contest_name` 与 `preview_comments`）、`PostDetail`、`Comment`（含 `reply_to_nickname`）、`UserPage`（顶层展开 `Author` 字段）及互动结果。
   - `core/network/ApiClient.kt`：新增 15 个模块 6 社区与公开资料接口（全量走会话 Cookie、CSRF 与按契约的 `Idempotency-Key`）。
   - `core/data/CommunityRepository.kt` 与 `core/AppContainer.kt`：`RealCommunityRepository` 请求前后核对 `(authGeneration, userId)` 防切号迟到响应；`OfflineCommunityRepository` 内置贴近计算机学院日常的演示帖（含挂靠现有离线通知的帖子），完整支持离线体验学籍门禁、分页评论、点赞收藏关注举报及公开资料持久化。
2. **社区页面、通知双向联动与「我的」页扩展**
   - `feature/community/CommunityScreen.kt`：替换底部「社区」占位页，支持 `推荐 / 最新 / 关注 / 收藏` 切换、极简关键词搜索、话题与求助/解惑筛选、游标翻页、互动操作与右下角 `+` 发帖；同时复用于「某条通知的相关讨论」独立页。
   - `feature/community/CommunityComponents.kt`：预设头像圆标、作者头（头像+昵称+年级+地域+时间）、关联通知/竞赛小蓝条（点击跳通知详情）、最多 2 条评论预览与举报弹窗（5–200 码点校验）。
   - `feature/community/PostComposerScreen.kt`：发帖/编辑页，支持关联通知带入、1–3 话题选择、可选求助/解惑、幂等键重试保留、409 版本冲突提示与 422 `profile_incomplete` 学籍补全引导。
   - `feature/community/PostDetailScreen.kt`：完整正文（支持长按复制）、关联通知直达、按每页 10 条分页加载评论（防一次拉过多）、单层回复（`回复 某某`）、删评、举报与 422 学籍引导。
   - `feature/community/UserProfileScreen.kt`：点击头像或用户名进入同学公开主页（头像、昵称、年级、地域、签名、发帖/粉丝/关注数、一键关注/取消关注或本人编辑资料、TA 的公开帖子分页列表）。
   - `feature/community/PublicProfileDialog.kt` 与 `feature/mine/MineScreen.kt`：「我的」页新增「公开昵称与预设头像」编辑卡片及「我的主页 / 收藏的帖子」快捷入口。
   - `feature/detail/DetailScreen.kt` 与 `navigation/{Screen,AppRoot}.kt`：通知详情页底部新增「聊聊这条通知 / 找队友」入口，并升级轻返回栈支持“通知 ↔ 社区 ↔ 帖子详情 ↔ 同学主页”顺畅往返。

## 静态核查与待复验命令

- **已编写精准单测**：`android/app/src/test/java/campus/app/core/data/CommunityMappersAndRepositoryTest.kt`，覆盖严格 JSON 映射、错误码解码、Unicode 码点代理对、UTC→北京时间转换、`RealCommunityRepository` 请求头/参数（`MockWebServer`），以及 `OfflineCommunityRepository` 422 学籍门禁、同值编辑不增版、分页评论、单层回复、防自关注、撤回级联 404 与公开资料持久化。
- **本机已执行检查**：20 个涉及 Kotlin 文件的括号/引号/注释平衡检查全部通过、`campus.app.feature.community` 无重复顶层声明、所有 `ApiError`/`Screen` `when` 分支与函数调用签名人工核查通过、`tools/test_project_docs.py` 8/8 通过、`git diff --check` 通过。
- **环境限制**：本机未安装 JDK 与 Android SDK，Gradle 编译与单测尚未实跑。请具备 `toolchainVersion=25` 与 Android SDK 的环境在 `android/` 目录执行：

```sh
cd android
./gradlew :app:testDevDebugUnitTest --tests campus.app.core.data.CommunityMappersAndRepositoryTest
./gradlew :app:testDemoDebugUnitTest --tests campus.app.core.data.CommunityMappersAndRepositoryTest
./gradlew :app:testDevDebugUnitTest :app:testDemoDebugUnitTest :app:assembleDevDebug :app:assembleDemoDebug
```
