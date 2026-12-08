package campus.app.navigation

/**
 * 页面路由。
 *
 * 首版页面数不多，继续用密封类型 + 轻返回栈，不引入 navigation-compose。
 */
sealed interface Screen {
    data object Auth : Screen

    /**
     * 身份资料。[onboarding] 为 true 表示注册后的首次填写，保存后进入画像问卷，也可跳过直接浏览全部通知；
     * [returnToQuestionnaire] 为 true 表示由问卷 422 profile_incomplete 引导而来，保存或返回时回到原问卷并保留草稿；
     * [returnToPrevious] 为 true 表示由社区发帖/评论 422 profile_incomplete 引导而来，保存或返回时回到上一页。
     */
    data class ProfileSetup(
        val onboarding: Boolean = false,
        val returnToQuestionnaire: Boolean = false,
        val returnToPrevious: Boolean = false,
    ) : Screen

    /** 问卷前的介绍页：名词解释，按钮「开始刻画」进入问卷。 */
    data class Intro(val onboarding: Boolean = true) : Screen

    /** 个人画像问卷：四屏，全部可跳过；保存后进入主页面。 */
    data class Questionnaire(val onboarding: Boolean = false) : Screen

    /** 底部四个 Tab 的容器。 */
    data object Main : Screen

    /** 「更多」：按四个学生通知主类浏览。 */
    data object MoreCategories : Screen

    data class Detail(val noticeId: String) : Screen

    /** 帖子详情与分页评论页。 */
    data class CommunityPostDetail(val postId: String) : Screen

    /** 社区发帖或编辑帖子页；支持从通知详情页带入关联通知。 */
    data class CommunityComposer(
        val editPostId: String? = null,
        val linkedNoticeId: String? = null,
        val linkedNoticeTitle: String? = null,
        val linkedContestId: String? = null,
        val initialTopicTag: String? = null,
    ) : Screen

    /** 同学公开主页（头像、昵称、年级、地域、签名、关注与公开帖子）。 */
    data class CommunityUser(val userId: String) : Screen

    /** 某条通知对应的相关讨论列表页。 */
    data class NoticeDiscussions(
        val noticeId: String,
        val noticeTitle: String,
        val contestId: String? = null,
        val initialTopicTag: String? = null,
    ) : Screen

    /** 某项赛事对应的全部社区讨论列表页（按 contest_id 聚合）。 */
    data class ContestDiscussions(
        val contestId: String,
        val contestName: String,
    ) : Screen

    /** 某项赛事的往届实测时间档案、官网入口与备赛资料页。 */
    data class ContestArchive(
        val contestId: String,
        val contestName: String,
    ) : Screen
}
