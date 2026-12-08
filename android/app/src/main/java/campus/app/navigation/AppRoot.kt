package campus.app.navigation

import android.net.Uri
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.ui.platform.LocalContext
import campus.app.core.AppContainer
import campus.app.core.LocalAppContainer
import campus.app.core.model.Category
import campus.app.core.model.CommunityFeedTab
import campus.app.core.model.CommunityQuery
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.model.PostType
import campus.app.core.model.ScheduleCategory
import campus.app.core.model.ScheduleUiQuery
import campus.app.core.model.ScheduleViewMode
import campus.app.core.network.ApiResult
import campus.app.core.network.Env
import campus.app.core.session.SessionState
import campus.app.feature.auth.AuthScreen
import campus.app.feature.community.CommunityScreen
import campus.app.feature.community.PostComposerScreen
import campus.app.feature.community.PostDetailScreen
import campus.app.feature.community.UserProfileScreen
import campus.app.feature.detail.DetailScreen
import campus.app.feature.main.MainScreen
import campus.app.feature.main.MainTab
import campus.app.feature.more.MoreCategoriesScreen
import campus.app.feature.profile.ProfileSetupScreen
import campus.app.feature.questionnaire.IntroScreen
import campus.app.feature.questionnaire.QuestionnaireScreen
import campus.app.feature.schedule.ContestArchiveScreen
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
    val backStack = rememberSaveable(saver = ScreenBackStackSaver) {
        mutableStateListOf<Screen>()
    }
    var mainTabIndex by rememberSaveable { mutableIntStateOf(0) }
    var noticeQuery by rememberSaveable(stateSaver = NoticeQuerySaver) {
        mutableStateOf(NoticeQuery())
    }
    var communityQuery by rememberSaveable(stateSaver = CommunityQuerySaver) {
        mutableStateOf(CommunityQuery())
    }
    var scheduleQuery by rememberSaveable(stateSaver = ScheduleUiQuerySaver) {
        mutableStateOf(ScheduleUiQuery())
    }
    var scheduleScrollEpoch by rememberSaveable { mutableIntStateOf(0) }
    val scheduleTimelineListState = rememberSaveable(scheduleScrollEpoch, saver = LazyListState.Saver) {
        LazyListState()
    }
    val scheduleCalendarListState = rememberSaveable(scheduleScrollEpoch, saver = LazyListState.Saver) {
        LazyListState()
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
                    backStack.clear()
                    noticeQuery = NoticeQuery()
                    communityQuery = CommunityQuery()
                    scheduleQuery = ScheduleUiQuery()
                    scheduleScrollEpoch += 1
                    mainTabIndex = 0
                }
                lastUserId = s.session.userId
                if (current is Screen.Auth) current = Screen.Main
            }

            is SessionState.LoggedOut -> {
                container.clearSessionVolatileState()
                backStack.clear()
                lastUserId = null
                current = Screen.Auth
                mainTabIndex = 0
                noticeQuery = NoticeQuery()
                communityQuery = CommunityQuery()
                scheduleQuery = ScheduleUiQuery()
                scheduleScrollEpoch += 1
            }

            else -> Unit
        }
    }

    fun navigateRoot(screen: Screen) {
        gate.next()
        backStack.clear()
        current = screen
    }

    fun pushScreen(screen: Screen) {
        gate.next()
        backStack.add(current)
        current = screen
    }

    fun replaceTop(screen: Screen) {
        gate.next()
        current = screen
    }

    fun popScreen() {
        gate.next()
        current = if (backStack.isNotEmpty()) {
            backStack.removeAt(backStack.lastIndex)
        } else {
            Screen.Main
        }
    }

    fun afterAuthenticated() {
        mainTabIndex = 0
        noticeQuery = NoticeQuery()
        communityQuery = CommunityQuery()
        scheduleQuery = ScheduleUiQuery()
        scheduleScrollEpoch += 1
        scope.launch {
            val next = when (val result = container.profile.load()) {
                is ApiResult.Success ->
                    if (result.value.completed) Screen.Main else Screen.ProfileSetup(onboarding = true)

                is ApiResult.Failure -> Screen.ProfileSetup(onboarding = true)
            }
            navigateRoot(next)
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
                screen.returnToPrevious -> "保存并返回"
                screen.onboarding -> "下一步"
                else -> "保存"
            },
            onBack = when {
                screen.returnToQuestionnaire -> ({ navigateRoot(Screen.Questionnaire(onboarding = false)) })
                screen.returnToPrevious -> ({ popScreen() })
                !screen.onboarding -> ({ navigateRoot(Screen.Main) })
                else -> null
            },
            onSkipToBrowse = if (screen.onboarding) {
                {
                    noticeQuery = NoticeQuery(view = NoticeView.BROWSE)
                    mainTabIndex = MainTab.HOME.ordinal
                    navigateRoot(Screen.Main)
                }
            } else {
                null
            },
            onContinue = {
                when {
                    screen.returnToQuestionnaire -> navigateRoot(Screen.Questionnaire(onboarding = false))
                    screen.returnToPrevious -> popScreen()
                    screen.onboarding -> navigateRoot(Screen.Intro())
                    else -> navigateRoot(Screen.Main)
                }
            },
        )

        is Screen.Intro -> IntroScreen(
            onStart = { navigateRoot(Screen.Questionnaire(onboarding = screen.onboarding)) },
        )

        is Screen.Questionnaire -> QuestionnaireScreen(
            onboarding = screen.onboarding,
            onDone = {
                container.questionnaireDrafts.clearFor(container.currentUserId())
                scheduleQuery = scheduleQuery.copy(customCategories = null)
                navigateRoot(Screen.Main)
            },
            onBack = {
                container.questionnaireDrafts.clearFor(container.currentUserId())
                navigateRoot(Screen.Main)
            },
            onFixProfile = {
                navigateRoot(Screen.ProfileSetup(onboarding = false, returnToQuestionnaire = true))
            },
        )

        is Screen.Main -> MainScreen(
            tab = mainTab,
            noticeQuery = noticeQuery,
            onNoticeQueryChange = { noticeQuery = it.normalized() },
            communityQuery = communityQuery,
            onCommunityQueryChange = { communityQuery = it.normalized() },
            scheduleQuery = scheduleQuery,
            onScheduleQueryChange = { scheduleQuery = it },
            scheduleTimelineListState = scheduleTimelineListState,
            scheduleCalendarListState = scheduleCalendarListState,
            onTabSelected = { mainTabIndex = it.ordinal },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onOpenPost = { postId -> pushScreen(Screen.CommunityPostDetail(postId)) },
            onOpenAuthor = { userId -> pushScreen(Screen.CommunityUser(userId)) },
            onCreatePost = { pushScreen(Screen.CommunityComposer()) },
            onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
            onOpenContestArchive = { contestId, contestName ->
                pushScreen(Screen.ContestArchive(contestId = contestId, contestName = contestName))
            },
            onOpenContestDiscussions = { contestId, contestName ->
                pushScreen(Screen.ContestDiscussions(contestId = contestId, contestName = contestName))
            },
            onOpenBookmarkedPosts = {
                communityQuery = CommunityQuery(tab = CommunityFeedTab.BOOKMARKED)
                mainTabIndex = MainTab.COMMUNITY.ordinal
            },
            onEditProfile = { navigateRoot(Screen.ProfileSetup(onboarding = false)) },
            onOpenGoals = { navigateRoot(Screen.Questionnaire(onboarding = false)) },
            onLoggedOut = {
                container.clearSessionVolatileState()
                noticeQuery = NoticeQuery()
                communityQuery = CommunityQuery()
                scheduleQuery = ScheduleUiQuery()
                scheduleScrollEpoch += 1
                navigateRoot(Screen.Auth)
            },
        )

        is Screen.MoreCategories -> MoreCategoriesScreen(
            onBack = { popScreen() },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
        )

        is Screen.Detail -> DetailScreen(
            noticeId = screen.noticeId,
            onBack = { popScreen() },
            onOpenDiscussions = { nId, title, contestId, initialTopic ->
                pushScreen(
                    Screen.NoticeDiscussions(
                        noticeId = nId,
                        noticeTitle = title,
                        contestId = contestId,
                        initialTopicTag = initialTopic,
                    ),
                )
            },
        )

        is Screen.NoticeDiscussions -> CommunityScreen(
            query = CommunityQuery(noticeId = screen.noticeId),
            onQueryChange = { /* 该页固定按此通知筛选 */ },
            onOpenPost = { postId -> pushScreen(Screen.CommunityPostDetail(postId)) },
            onOpenAuthor = { userId -> pushScreen(Screen.CommunityUser(userId)) },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onCreatePost = {
                pushScreen(
                    Screen.CommunityComposer(
                        linkedNoticeId = screen.noticeId,
                        linkedNoticeTitle = screen.noticeTitle,
                        linkedContestId = screen.contestId,
                        initialTopicTag = screen.initialTopicTag,
                    ),
                )
            },
            onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
            headerTitle = "通知讨论",
            headerSubtitle = screen.noticeTitle,
            onBack = { popScreen() },
        )

        is Screen.CommunityPostDetail -> PostDetailScreen(
            postId = screen.postId,
            onBack = { popScreen() },
            onOpenAuthor = { userId -> pushScreen(Screen.CommunityUser(userId)) },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
            onFixProfile = { pushScreen(Screen.ProfileSetup(onboarding = false, returnToPrevious = true)) },
        )

        is Screen.CommunityComposer -> PostComposerScreen(
            editPostId = screen.editPostId,
            linkedNoticeId = screen.linkedNoticeId,
            linkedNoticeTitle = screen.linkedNoticeTitle,
            linkedContestId = screen.linkedContestId,
            initialTopicTag = screen.initialTopicTag,
            onBack = { popScreen() },
            onFixProfile = { pushScreen(Screen.ProfileSetup(onboarding = false, returnToPrevious = true)) },
            onSaved = { savedPostId ->
                if (screen.editPostId != null) {
                    popScreen()
                } else {
                    replaceTop(Screen.CommunityPostDetail(savedPostId))
                }
            },
        )

        is Screen.CommunityUser -> UserProfileScreen(
            userId = screen.userId,
            onBack = { popScreen() },
            onOpenPost = { postId -> pushScreen(Screen.CommunityPostDetail(postId)) },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
        )

        is Screen.ContestDiscussions -> CommunityScreen(
            query = CommunityQuery(contestId = screen.contestId),
            onQueryChange = { /* 该页固定按此赛事筛选 */ },
            onOpenPost = { postId -> pushScreen(Screen.CommunityPostDetail(postId)) },
            onOpenAuthor = { userId -> pushScreen(Screen.CommunityUser(userId)) },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onCreatePost = {
                pushScreen(
                    Screen.CommunityComposer(
                        linkedContestId = screen.contestId,
                        initialTopicTag = "competition",
                    ),
                )
            },
            onEditPost = { postId -> pushScreen(Screen.CommunityComposer(editPostId = postId)) },
            headerTitle = screen.contestName,
            headerSubtitle = "该赛事相关社区讨论",
            onBack = { popScreen() },
        )

        is Screen.ContestArchive -> ContestArchiveScreen(
            contestId = screen.contestId,
            contestName = screen.contestName,
            onBack = { popScreen() },
            onOpenNotice = { noticeId -> pushScreen(Screen.Detail(noticeId)) },
            onOpenDiscussions = { contestId, contestName ->
                pushScreen(Screen.ContestDiscussions(contestId = contestId, contestName = contestName))
            },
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

private val CommunityQuerySaver = Saver<CommunityQuery, String>(
    save = { q ->
        val norm = q.normalized()
        listOf(
            norm.tab.name,
            Uri.encode(norm.topicTag.orEmpty()),
            Uri.encode(norm.postType?.wire.orEmpty()),
            Uri.encode(norm.searchQuery.orEmpty()),
        ).joinToString("|")
    },
    restore = { raw ->
        val parts = raw.split("|")
        val tab = parts.getOrNull(0)?.let { name ->
            CommunityFeedTab.entries.firstOrNull { it.name == name }
        } ?: CommunityFeedTab.RECOMMENDED
        val topic = parts.getOrNull(1)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() }
        val postType = parts.getOrNull(2)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() }?.let { PostType.from(it) }
        val search = parts.getOrNull(3)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() }
        CommunityQuery(tab = tab, topicTag = topic, postType = postType, searchQuery = search).normalized()
    },
)

internal fun encodeScheduleQuery(q: ScheduleUiQuery): String {
    val catField = when (val cats = q.customCategories) {
        null -> "*"
        else -> ScheduleCategory.defaultOrder.filter { it in cats }.joinToString(",") { it.wire }
    }
    val safeExpanded = q.expandedKey.orEmpty().replace("|", "")
    return listOf(
        q.mode.wire,
        catField,
        if (q.starredOnly) "1" else "0",
        q.calendarMonthIso.orEmpty(),
        q.selectedDateIso.orEmpty(),
        safeExpanded,
    ).joinToString("|")
}

internal fun decodeScheduleQuery(raw: String): ScheduleUiQuery {
    val parts = raw.split("|")
    val mode = ScheduleViewMode.from(parts.getOrNull(0))
    val catToken = parts.getOrNull(1)
    val customCategories = when (catToken) {
        null, "*" -> null
        "" -> emptySet()
        else -> catToken.split(",").mapNotNull { ScheduleCategory.from(it) }.toSet()
    }
    val starredOnly = parts.getOrNull(2) == "1"
    val monthIso = parts.getOrNull(3)?.takeIf { it.matches(Regex("\\d{4}-\\d{2}")) }
    val dateIso = parts.getOrNull(4)?.takeIf { it.matches(Regex("\\d{4}-\\d{2}-\\d{2}")) }
    val expandedKey = parts.getOrNull(5)?.takeIf { it.isNotEmpty() }
    return ScheduleUiQuery(
        mode = mode,
        customCategories = customCategories,
        starredOnly = starredOnly,
        calendarMonthIso = monthIso,
        selectedDateIso = dateIso,
        expandedKey = expandedKey,
    )
}

private val ScheduleUiQuerySaver = Saver<ScheduleUiQuery, String>(
    save = { encodeScheduleQuery(it) },
    restore = { decodeScheduleQuery(it) },
)

/** 只保存页面路由栈，不带业务草稿；问卷与社区草稿分别由 DraftStore 按账号隔离保留。 */
internal fun encodeScreen(screen: Screen): String = when (screen) {
    is Screen.Auth -> "auth"
    is Screen.ProfileSetup -> "profile:${screen.onboarding}:${screen.returnToQuestionnaire}:${screen.returnToPrevious}"
    is Screen.Intro -> "intro"
    is Screen.Questionnaire -> "questionnaire:${screen.onboarding}"
    is Screen.Main -> "main"
    is Screen.MoreCategories -> "more"
    is Screen.Detail -> "detail:${Uri.encode(screen.noticeId)}"
    is Screen.CommunityPostDetail -> "cpost:${Uri.encode(screen.postId)}"
    is Screen.CommunityComposer -> listOf(
        "ccomp",
        Uri.encode(screen.editPostId.orEmpty()),
        Uri.encode(screen.linkedNoticeId.orEmpty()),
        Uri.encode(screen.linkedNoticeTitle.orEmpty()),
        Uri.encode(screen.linkedContestId.orEmpty()),
        Uri.encode(screen.initialTopicTag.orEmpty()),
    ).joinToString(":")
    is Screen.CommunityUser -> "cuser:${Uri.encode(screen.userId)}"
    is Screen.NoticeDiscussions -> listOf(
        "ndisc",
        Uri.encode(screen.noticeId),
        Uri.encode(screen.noticeTitle),
        Uri.encode(screen.contestId.orEmpty()),
        Uri.encode(screen.initialTopicTag.orEmpty()),
    ).joinToString(":")
    is Screen.ContestDiscussions -> listOf(
        "cdisc",
        Uri.encode(screen.contestId),
        Uri.encode(screen.contestName),
    ).joinToString(":")
    is Screen.ContestArchive -> listOf(
        "carch",
        Uri.encode(screen.contestId),
        Uri.encode(screen.contestName),
    ).joinToString(":")
}

internal fun decodeScreen(raw: String): Screen = when {
    raw == "auth" -> Screen.Auth
    raw == "profile" -> Screen.ProfileSetup()
    raw.startsWith("profile:") -> {
        val parts = raw.removePrefix("profile:").split(":")
        Screen.ProfileSetup(
            onboarding = parts.getOrNull(0)?.toBoolean() ?: false,
            returnToQuestionnaire = parts.getOrNull(1)?.toBoolean() ?: false,
            returnToPrevious = parts.getOrNull(2)?.toBoolean() ?: false,
        )
    }
    raw == "intro" -> Screen.Intro()
    raw.startsWith("questionnaire:") -> Screen.Questionnaire(raw.removePrefix("questionnaire:").toBoolean())
    raw == "competition" || raw == "goals" -> Screen.Questionnaire()
    raw == "main" || raw == "home" -> Screen.Main
    raw == "more" -> Screen.MoreCategories
    raw.startsWith("detail:") -> Screen.Detail(Uri.decode(raw.removePrefix("detail:")))
    raw.startsWith("cpost:") -> Screen.CommunityPostDetail(Uri.decode(raw.removePrefix("cpost:")))
    raw.startsWith("ccomp:") -> {
        val parts = raw.removePrefix("ccomp:").split(":")
        Screen.CommunityComposer(
            editPostId = parts.getOrNull(0)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
            linkedNoticeId = parts.getOrNull(1)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
            linkedNoticeTitle = parts.getOrNull(2)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
            linkedContestId = parts.getOrNull(3)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
            initialTopicTag = parts.getOrNull(4)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
        )
    }
    raw.startsWith("cuser:") -> Screen.CommunityUser(Uri.decode(raw.removePrefix("cuser:")))
    raw.startsWith("ndisc:") -> {
        val parts = raw.removePrefix("ndisc:").split(":")
        Screen.NoticeDiscussions(
            noticeId = Uri.decode(parts.getOrNull(0).orEmpty()),
            noticeTitle = Uri.decode(parts.getOrNull(1).orEmpty()),
            contestId = parts.getOrNull(2)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
            initialTopicTag = parts.getOrNull(3)?.let { Uri.decode(it) }?.takeIf { it.isNotEmpty() },
        )
    }
    raw.startsWith("cdisc:") -> {
        val parts = raw.removePrefix("cdisc:").split(":")
        Screen.ContestDiscussions(
            contestId = Uri.decode(parts.getOrNull(0).orEmpty()),
            contestName = Uri.decode(parts.getOrNull(1).orEmpty()),
        )
    }
    raw.startsWith("carch:") -> {
        val parts = raw.removePrefix("carch:").split(":")
        Screen.ContestArchive(
            contestId = Uri.decode(parts.getOrNull(0).orEmpty()),
            contestName = Uri.decode(parts.getOrNull(1).orEmpty()),
        )
    }
    else -> Screen.Auth
}

private val ScreenSaver = Saver<Screen, String>(
    save = { encodeScreen(it) },
    restore = { decodeScreen(it) },
)

private val ScreenBackStackSaver = Saver<SnapshotStateList<Screen>, String>(
    save = { stack -> stack.joinToString("\n") { encodeScreen(it) } },
    restore = { raw ->
        mutableStateListOf<Screen>().apply {
            if (raw.isNotEmpty()) {
                raw.split("\n").forEach { item ->
                    if (item.isNotEmpty()) add(decodeScreen(item))
                }
            }
        }
    },
)
