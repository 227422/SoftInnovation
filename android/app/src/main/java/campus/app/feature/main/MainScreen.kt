package campus.app.feature.main

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.model.CommunityQuery
import campus.app.core.model.NoticeQuery
import campus.app.core.model.ScheduleUiQuery
import campus.app.feature.common.BellTabIcon
import campus.app.feature.common.CalendarTabIcon
import campus.app.feature.common.ChatTabIcon
import campus.app.feature.common.PersonTabIcon
import campus.app.feature.community.CommunityScreen
import campus.app.feature.home.HomeScreen
import campus.app.feature.mine.MineScreen
import campus.app.feature.schedule.ScheduleScreen

/** 底部导航的四个入口：通知（含订阅/全部/关注三视图）、社区、日程、我的。 */
enum class MainTab(val label: String) {
    HOME("通知"),
    COMMUNITY("社区"),
    SCHEDULE("日程"),
    MINE("我的"),
}

/**
 * 主容器：底部四个 Tab，页面切换不重建外层。
 *
 * 详情、设置资料、问卷等页面整页替换，返回时回到原来的 Tab 与通知筛选状态。
 */
@Composable
fun MainScreen(
    tab: MainTab,
    noticeQuery: NoticeQuery,
    onNoticeQueryChange: (NoticeQuery) -> Unit,
    communityQuery: CommunityQuery,
    onCommunityQueryChange: (CommunityQuery) -> Unit,
    scheduleQuery: ScheduleUiQuery,
    onScheduleQueryChange: (ScheduleUiQuery) -> Unit,
    scheduleTimelineListState: LazyListState = rememberLazyListState(),
    scheduleCalendarListState: LazyListState = rememberLazyListState(),
    onTabSelected: (MainTab) -> Unit,
    onOpenNotice: (String) -> Unit,
    onOpenPost: (String) -> Unit,
    onOpenAuthor: (String) -> Unit,
    onCreatePost: () -> Unit,
    onEditPost: (String) -> Unit,
    onOpenContestArchive: (contestId: String, contestName: String) -> Unit,
    onOpenContestDiscussions: (contestId: String, contestName: String) -> Unit,
    onOpenBookmarkedPosts: () -> Unit,
    onEditProfile: () -> Unit,
    onOpenGoals: () -> Unit,
    onLoggedOut: () -> Unit,
) {
    Scaffold(
        bottomBar = { BottomNav(selected = tab, onSelect = onTabSelected) },
    ) { padding ->
        Box(modifier = Modifier.padding(padding).fillMaxSize()) {
            when (tab) {
                MainTab.HOME -> HomeScreen(
                    query = noticeQuery,
                    onQueryChange = onNoticeQueryChange,
                    onOpenNotice = onOpenNotice,
                    onSetupProfile = onEditProfile,
                    onOpenQuestionnaire = onOpenGoals,
                )

                MainTab.COMMUNITY -> CommunityScreen(
                    query = communityQuery,
                    onQueryChange = onCommunityQueryChange,
                    onOpenPost = onOpenPost,
                    onOpenAuthor = onOpenAuthor,
                    onOpenNotice = onOpenNotice,
                    onCreatePost = onCreatePost,
                    onEditPost = onEditPost,
                )

                MainTab.SCHEDULE -> ScheduleScreen(
                    query = scheduleQuery,
                    onQueryChange = onScheduleQueryChange,
                    onOpenNotice = onOpenNotice,
                    onOpenContestArchive = onOpenContestArchive,
                    onOpenContestDiscussions = onOpenContestDiscussions,
                    timelineListState = scheduleTimelineListState,
                    calendarListState = scheduleCalendarListState,
                )

                MainTab.MINE -> MineScreen(
                    onEditProfile = onEditProfile,
                    onOpenGoals = onOpenGoals,
                    onOpenBookmarkedPosts = onOpenBookmarkedPosts,
                    onOpenMyPublicProfile = onOpenAuthor,
                    onLoggedOut = onLoggedOut,
                )
            }
        }
    }
}

@Composable
private fun BottomNav(
    selected: MainTab,
    onSelect: (MainTab) -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 2.dp,
    ) {
        Column {
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .height(60.dp),
            ) {
                MainTab.entries.forEach { item ->
                    val isSelected = item == selected
                    val tint = if (isSelected) {
                        MaterialTheme.colorScheme.primary
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    }
                    Column(
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxHeight()
                            .clickable { onSelect(item) },
                        verticalArrangement = Arrangement.Center,
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        when (item) {
                            MainTab.HOME -> BellTabIcon(tint = tint)
                            MainTab.COMMUNITY -> ChatTabIcon(tint = tint)
                            MainTab.SCHEDULE -> CalendarTabIcon(tint = tint)
                            MainTab.MINE -> PersonTabIcon(tint = tint)
                        }
                        Spacer(Modifier.height(3.dp))
                        Text(
                            text = item.label,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
                            color = tint,
                        )
                    }
                }
            }
        }
    }
}
