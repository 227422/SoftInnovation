package campus.app.navigation

/**
 * 页面路由。
 *
 * 首版页面数不多，继续用密封类型 + 状态切换，不引入 navigation-compose。
 */
sealed interface Screen {
    data object Auth : Screen

    /**
     * 身份资料。[onboarding] 为 true 表示注册后的首次填写，
     * 保存或跳过后进入画像问卷；从「我的」进来修改时只改身份。
     */
    data class ProfileSetup(val onboarding: Boolean = false) : Screen

    /** 问卷前的介绍页：名词解释，按钮「开始刻画」进入问卷。 */
    data class Intro(val onboarding: Boolean = true) : Screen

    /** 个人画像问卷：四屏，全部可跳过；保存后进入主页面。 */
    data class Questionnaire(val onboarding: Boolean = false) : Screen

    /** 底部四个 Tab 的容器。 */
    data object Main : Screen

    /** 「更多」：奖助、日常两类的通知直接展示在同一页。 */
    data object MoreCategories : Screen

    data class Detail(val noticeId: String) : Screen
}
