package campus.app.feature.main

import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import campus.app.core.model.CommunityQuery
import campus.app.core.model.NoticeQuery
import campus.app.feature.common.BellTabIcon
import campus.app.feature.common.CalendarTabIcon
import campus.app.feature.common.ChatTabIcon
import campus.app.feature.common.PersonTabIcon
import campus.app.feature.community.CommunityScreen
import campus.app.feature.home.HomeScreen
import campus.app.feature.mine.MineScreen

/** 底部导航的四个入口：通知（含订阅/全部/关注三视图）、社区、日程（预留）、我的。 */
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
    onTabSelected: (MainTab) -> Unit,
    onOpenNotice: (String) -> Unit,
    onOpenPost: (String) -> Unit,
    onOpenAuthor: (String) -> Unit,
    onCreatePost: () -> Unit,
    onEditPost: (String) -> Unit,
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

                MainTab.SCHEDULE -> SchedulePlaceholderScreen()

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

/** 个性化日程表（预留）：规划为竞赛备赛指南与往届时间轴，与通知、社区无依赖。 */
@Composable
fun SchedulePlaceholderScreen() {
    PlaceholderTabScreen(
        title = "个性化日程表（预留）",
        detail = "后续将结合你的个人画像与往届赛事时间规律，按月份呈现竞赛指南与备赛窗口，当前版本请先在「通知」页查看实时官方公告。",
    )
}

@Composable
private fun PlaceholderTabScreen(
    title: String,
    detail: String,
) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        OutlinedCard(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(16.dp),
            colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    text = detail,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}
