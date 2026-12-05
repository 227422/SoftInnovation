package campus.app.navigation

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import campus.app.core.AppContainer
import campus.app.core.LocalAppContainer
import campus.app.core.model.Category
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.network.ApiResult
import campus.app.core.network.Env
import campus.app.core.session.SessionState
import campus.app.feature.auth.AuthScreen
import campus.app.feature.detail.DetailScreen
import campus.app.feature.main.MainScreen
import campus.app.feature.main.MainTab
import campus.app.feature.more.MoreCategoriesScreen
import campus.app.feature.profile.ProfileSetupScreen
import campus.app.feature.questionnaire.IntroScreen
import campus.app.feature.questionnaire.QuestionnaireScreen
import kotlinx.coroutines.launch

/**
 * 应用根节点：依赖装配、会话恢复与页面切换。
 *
 * 启动流程：先恢复会话再看页面。
 * - 恢复成功 → 已保存过身份资料进主页面，否则可进资料页（也可直接跳过浏览「全部」通知）；
 * - 明确失效 → 登录页；
 * - 无法确认（断网/503）→ 停在登录页，但登录页给出可重试入口，不误报密码错。
 */
@Composable
fun AppRoot() {
    val context = LocalContext.current.applicationContext
    val container = remember { AppContainer(context, Env.current) }

    CompositionLocalProvider(LocalAppContainer provides container) {
        AppNavigation()
    }
}

@Composable
private fun AppNavigation() {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val scope = rememberCoroutineScope()

    var current by rememberSaveable(stateSaver = ScreenSaver) {
        mutableStateOf<Screen>(Screen.Auth)
    }
    var mainTabIndex by rememberSaveable { mutableIntStateOf(0) }
    var noticeQuery by rememberSaveable(stateSaver = NoticeQuerySaver) {
        mutableStateOf(NoticeQuery())
    }
    var lastUserId by remember { mutableStateOf<String?>(null) }
    val gate = remember { RequestGate() }

    LaunchedEffect(container) {
        container.session.restore()
    }

    // 会话变化只处理"必须离开当前页"或账号切换的情形，清除旧账号易失草稿与已读镜像。
    LaunchedEffect(sessionState) {
        when (val s = sessionState) {
            is SessionState.LoggedIn -> {
                if (lastUserId != null && lastUserId != s.session.userId) {
                    container.clearSessionVolatileState()
                    noticeQuery = NoticeQuery()
                    mainTabIndex = 0
                }
                lastUserId = s.session.userId
                if (current is Screen.Auth) current = Screen.Main
            }

            is SessionState.LoggedOut -> {
                container.clearSessionVolatileState()
                lastUserId = null
                current = Screen.Auth
                mainTabIndex = 0
                noticeQuery = NoticeQuery()
            }

            else -> Unit
        }
    }

    fun navigateTo(screen: Screen) {
        gate.next()
        current = screen
    }

    fun afterAuthenticated() {
        mainTabIndex = 0
        noticeQuery = NoticeQuery()
        scope.launch {
            val next = when (val result = container.profile.load()) {
                is ApiResult.Success ->
                    if (result.value.completed) Screen.Main else Screen.ProfileSetup(onboarding = true)

                is ApiResult.Failure -> Screen.ProfileSetup(onboarding = true)
            }
            navigateTo(next)
        }
    }

    val mainTab = MainTab.entries.getOrElse(mainTabIndex) { MainTab.HOME }

    when (val screen = current) {
        is Screen.Auth -> AuthScreen(
            onAuthenticated = { afterAuthenticated() },
        )

        is Screen.ProfileSetup -> ProfileSetupScreen(
            continueLabel = when {
                screen.returnToQuestionnaire -> "保存并返回问卷"
                screen.onboarding -> "下一步"
                else -> "保存"
            },
            onBack = when {
                screen.returnToQuestionnaire -> ({ navigateTo(Screen.Questionnaire(onboarding = false)) })
                !screen.onboarding -> ({ navigateTo(Screen.Main) })
                else -> null
            },
            onSkipToBrowse = if (screen.onboarding) {
                {
                    noticeQuery = NoticeQuery(view = NoticeView.BROWSE)
                    mainTabIndex = MainTab.HOME.ordinal
                    navigateTo(Screen.Main)
                }
            } else {
                null
            },
            onContinue = {
                when {
                    screen.returnToQuestionnaire -> navigateTo(Screen.Questionnaire(onboarding = false))
                    screen.onboarding -> navigateTo(Screen.Intro())
                    else -> navigateTo(Screen.Main)
                }
            },
        )

        is Screen.Intro -> IntroScreen(
            onStart = { navigateTo(Screen.Questionnaire(onboarding = screen.onboarding)) },
        )

        is Screen.Questionnaire -> QuestionnaireScreen(
            onboarding = screen.onboarding,
            onDone = {
                container.questionnaireDrafts.clearFor(container.currentUserId())
                navigateTo(Screen.Main)
            },
            onBack = {
                container.questionnaireDrafts.clearFor(container.currentUserId())
                navigateTo(Screen.Main)
            },
            onFixProfile = {
                navigateTo(Screen.ProfileSetup(onboarding = false, returnToQuestionnaire = true))
            },
        )

        is Screen.Main -> MainScreen(
            tab = mainTab,
            noticeQuery = noticeQuery,
            onNoticeQueryChange = { noticeQuery = it.normalized() },
            onTabSelected = { mainTabIndex = it.ordinal },
            onOpenNotice = { noticeId -> navigateTo(Screen.Detail(noticeId)) },
            onEditProfile = { navigateTo(Screen.ProfileSetup(onboarding = false)) },
            onOpenGoals = { navigateTo(Screen.Questionnaire(onboarding = false)) },
            onLoggedOut = {
                container.clearSessionVolatileState()
                noticeQuery = NoticeQuery()
                navigateTo(Screen.Auth)
            },
        )

        is Screen.MoreCategories -> MoreCategoriesScreen(
            onBack = { navigateTo(Screen.Main) },
            onOpenNotice = { noticeId -> navigateTo(Screen.Detail(noticeId)) },
        )

        is Screen.Detail -> DetailScreen(
            noticeId = screen.noticeId,
            onBack = { navigateTo(Screen.Main) },
        )
    }
}

private val NoticeQuerySaver = Saver<NoticeQuery, String>(
    save = { q ->
        val norm = q.normalized()
        listOf(
            norm.view.wire,
            norm.category?.wire.orEmpty(),
            if (norm.q4MatchOnly) "1" else "0",
            norm.contestBadge?.wire.orEmpty(),
        ).joinToString("|")
    },
    restore = { raw ->
        val parts = raw.split("|")
        val view = NoticeView.from(parts.getOrNull(0)) ?: NoticeView.SUBSCRIBED
        val category = parts.getOrNull(1)?.takeIf { it.isNotEmpty() }?.let { Category.from(it) }
            ?.takeIf { it != Category.UNKNOWN }
        val q4 = parts.getOrNull(2) == "1"
        val badge = parts.getOrNull(3)?.takeIf { it.isNotEmpty() }?.let { ContestBadgeStatus.from(it) }
        NoticeQuery(view = view, category = category, q4MatchOnly = q4, contestBadge = badge).normalized()
    },
)

/** 只保存"当前在哪个页面"，不带业务草稿；问卷草稿由 [AppContainer.questionnaireDrafts] 按账号隔离保留。 */
private val ScreenSaver = Saver<Screen, String>(
    save = { screen ->
        when (screen) {
            is Screen.Auth -> "auth"
            is Screen.ProfileSetup -> "profile:${screen.onboarding}:${screen.returnToQuestionnaire}"
            is Screen.Intro -> "intro"
            is Screen.Questionnaire -> "questionnaire:${screen.onboarding}"
            is Screen.Main -> "main"
            is Screen.MoreCategories -> "more"
            is Screen.Detail -> "detail:${screen.noticeId}"
        }
    },
    restore = { raw ->
        when {
            raw == "auth" -> Screen.Auth
            raw == "profile" -> Screen.ProfileSetup()
            raw.startsWith("profile:") -> {
                val parts = raw.removePrefix("profile:").split(":")
                Screen.ProfileSetup(
                    onboarding = parts.getOrNull(0)?.toBoolean() ?: false,
                    returnToQuestionnaire = parts.getOrNull(1)?.toBoolean() ?: false,
                )
            }
            raw == "intro" -> Screen.Intro()
            raw.startsWith("questionnaire:") -> Screen.Questionnaire(raw.removePrefix("questionnaire:").toBoolean())
            raw == "competition" || raw == "goals" -> Screen.Questionnaire()
            raw == "main" || raw == "home" -> Screen.Main
            raw == "more" -> Screen.MoreCategories
            raw.startsWith("detail:") -> Screen.Detail(raw.removePrefix("detail:"))
            else -> Screen.Auth
        }
    },
)
