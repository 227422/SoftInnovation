package campus.app.feature.schedule

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.data.SchedulePageResult
import campus.app.core.model.ScheduleCategory
import campus.app.core.model.ScheduleDateLogic
import campus.app.core.model.SchedulePage
import campus.app.core.model.ScheduleUiQuery
import campus.app.core.model.ScheduleViewMode
import campus.app.core.network.ApiError
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.navigation.RequestGate
import kotlinx.coroutines.launch

private sealed interface ScheduleUiState {
    data object Loading : ScheduleUiState
    data class Content(
        val page: SchedulePage,
        val cachedAt: String? = null,
    ) : ScheduleUiState
    data class Failed(val error: ApiError) : ScheduleUiState
}

/**
 * 第 4 主标签：个性化竞赛日程表。
 * 视图模式、临时三色筛选、只看重点与日历月份状态均由上层 [ScheduleUiQuery] 持有，
 * 旋转重建与从往届档案/社区讨论返回后均保持原位。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScheduleScreen(
    query: ScheduleUiQuery,
    onQueryChange: (ScheduleUiQuery) -> Unit,
    onOpenNotice: (String) -> Unit,
    onOpenContestArchive: (contestId: String, contestName: String) -> Unit,
    onOpenContestDiscussions: (contestId: String, contestName: String) -> Unit,
    timelineListState: LazyListState = rememberLazyListState(),
    calendarListState: LazyListState = rememberLazyListState(),
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val currentUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val sessionLoading = sessionState is SessionState.Loading
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    val gate = remember { RequestGate() }

    val mode = query.mode
    val activeCustomCategories = query.customCategories
    val starredOnly = query.starredOnly
    val expandedKey = query.expandedKey

    var reloadKey by remember { mutableIntStateOf(0) }
    var state by remember { mutableStateOf<ScheduleUiState>(ScheduleUiState.Loading) }

    fun copyQQ(groupName: String, qq: String) {
        clipboard.setText(AnnotatedString(qq))
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar("已复制群号 $qq（$groupName）", duration = SnackbarDuration.Short)
        }
    }

    LaunchedEffect(container, currentUserId, sessionLoading, activeCustomCategories, starredOnly, reloadKey) {
        if (sessionLoading) {
            if (state !is ScheduleUiState.Content) state = ScheduleUiState.Loading
            return@LaunchedEffect
        }
        val token = gate.next()
        val cached = container.schedule.cachedPage(activeCustomCategories, starredOnly)
        if (cached != null && state !is ScheduleUiState.Content) {
            state = ScheduleUiState.Content(cached, cachedAt = "本地缓存")
        } else if (state !is ScheduleUiState.Content) {
            state = ScheduleUiState.Loading
        }
        val result = container.schedule.page(
            categories = activeCustomCategories,
            starredOnly = starredOnly,
        )
        if (!gate.isCurrent(token)) return@LaunchedEffect
        state = when (result) {
            is SchedulePageResult.Fresh -> ScheduleUiState.Content(result.page, cachedAt = null)
            is SchedulePageResult.Cached -> ScheduleUiState.Content(result.page, cachedAt = result.cachedAt)
            is SchedulePageResult.Failed -> ScheduleUiState.Failed(result.error)
        }
    }

    val appliedCategories: Set<ScheduleCategory> = remember(activeCustomCategories, state) {
        activeCustomCategories
            ?: (state as? ScheduleUiState.Content)?.page?.categoriesApplied?.toSet()
            ?: ScheduleCategory.defaultOrder.toSet()
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            Surface(color = MaterialTheme.colorScheme.surface) {
                Column {
                    TopAppBar(
                        title = {
                            Column {
                                Text(
                                    text = "竞赛日程",
                                    style = MaterialTheme.typography.titleMedium,
                                    fontWeight = FontWeight.Bold,
                                )
                                val subtitle = when (val s = state) {
                                    is ScheduleUiState.Content -> {
                                        val liveCount = s.page.items.count { it.scheduleSource.isLive }
                                        if (liveCount > 0) {
                                            "共 ${s.page.items.size} 项 · $liveCount 项已同步当届时间"
                                        } else {
                                            "共 ${s.page.items.size} 项 · 按往届规律排期"
                                        }
                                    }
                                    else -> "中南大学计算机学院 37 项竞赛指南"
                                }
                                Text(
                                    text = subtitle,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        },
                        actions = {
                            TextButton(onClick = { reloadKey += 1 }) {
                                Text("刷新", style = MaterialTheme.typography.labelMedium)
                            }
                        },
                        colors = TopAppBarDefaults.topAppBarColors(
                            containerColor = MaterialTheme.colorScheme.surface,
                        ),
                    )

                    // 紧凑控制栏：第 1 行三色偏好开关，第 2 行时间轴/日历切换 + 只看重点
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = 14.dp, end = 14.dp, bottom = 10.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            ScheduleCategory.defaultOrder.forEach { cat ->
                                val selected = cat in appliedCategories
                                CategoryFilterPill(
                                    category = cat,
                                    selected = selected,
                                    onClick = {
                                        val next = appliedCategories.toMutableSet()
                                        if (selected) next.remove(cat) else next.add(cat)
                                        onQueryChange(query.copy(customCategories = next))
                                    },
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            // 时间轴 / 日历 分段开关
                            Row(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.75f))
                                    .padding(3.dp),
                                horizontalArrangement = Arrangement.spacedBy(2.dp),
                            ) {
                                ScheduleViewMode.entries.forEach { item ->
                                    val active = item == mode
                                    Box(
                                        modifier = Modifier
                                            .clip(RoundedCornerShape(8.dp))
                                            .background(
                                                if (active) MaterialTheme.colorScheme.surface else Color.Transparent,
                                            )
                                            .clickable { onQueryChange(query.copy(mode = item)) }
                                            .padding(horizontal = 14.dp, vertical = 5.dp),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Text(
                                            text = item.label,
                                            style = MaterialTheme.typography.labelMedium,
                                            fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal,
                                            color = if (active) {
                                                MaterialTheme.colorScheme.primary
                                            } else {
                                                MaterialTheme.colorScheme.onSurfaceVariant
                                            },
                                        )
                                    }
                                }
                            }

                            // 只看打星重点赛轻量开关
                            val starTint = if (starredOnly) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            }
                            Row(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(
                                        if (starredOnly) {
                                            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.7f)
                                        } else {
                                            MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f)
                                        },
                                    )
                                    .border(
                                        width = 0.8.dp,
                                        color = if (starredOnly) {
                                            MaterialTheme.colorScheme.primary.copy(alpha = 0.45f)
                                        } else {
                                            Color.Transparent
                                        },
                                        shape = RoundedCornerShape(10.dp),
                                    )
                                    .clickable { onQueryChange(query.copy(starredOnly = !starredOnly)) }
                                    .padding(horizontal = 10.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = if (starredOnly) "★ 仅看重点" else "☆ 只看重点",
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = if (starredOnly) FontWeight.SemiBold else FontWeight.Normal,
                                    color = starTint,
                                )
                            }
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize(),
        ) {
            // 离线缓存或离线演示模式提示条（不冒充最新在线数据）
            val cachedBanner = (state as? ScheduleUiState.Content)?.cachedAt
            val bannerText = when {
                container.env.isMock -> "离线演示模式 · 含 37 项竞赛主表与 2026 年 12 月模拟实时火焰"
                cachedBanner != null ->
                    "当前网络不可用，展示离线缓存快照（${cachedBanner.take(16).replace('T', ' ')}）"
                else -> null
            }
            if (bannerText != null) {
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.7f),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        text = bannerText,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                    )
                }
            }

            when (val current = state) {
                ScheduleUiState.Loading -> {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center,
                    ) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            CircularProgressIndicator(strokeWidth = 2.5.dp)
                            Spacer(Modifier.height(10.dp))
                            Text(
                                text = "正在加载竞赛日程…",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }

                is ScheduleUiState.Failed -> {
                    Box(
                        modifier = Modifier.fillMaxSize().padding(24.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            Text(
                                text = current.error.describe(),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Button(onClick = { reloadKey += 1 }) {
                                Text("重新加载")
                            }
                        }
                    }
                }

                is ScheduleUiState.Content -> {
                    val page = current.page
                    if (page.items.isEmpty()) {
                        Box(
                            modifier = Modifier.fillMaxSize().padding(24.dp),
                            contentAlignment = Alignment.Center,
                        ) {
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Text(
                                    text = if (appliedCategories.isEmpty()) {
                                        "未选中任何偏好方向，请至少点亮一个颜色分类。"
                                    } else {
                                        "当前筛选条件下暂无匹配的竞赛。"
                                    },
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Button(
                                    onClick = {
                                        onQueryChange(
                                            query.copy(
                                                starredOnly = false,
                                                customCategories = ScheduleCategory.defaultOrder.toSet(),
                                            ),
                                        )
                                    },
                                ) {
                                    Text("显示全部 37 项竞赛")
                                }
                            }
                        }
                    } else {
                        val asOfDate = remember(page.asOf) { ScheduleDateLogic.parseAsOfDate(page.asOf) }
                        when (mode) {
                            ScheduleViewMode.TIMELINE -> ScheduleTimelineView(
                                asOfDate = asOfDate,
                                urgentIds = page.urgentItems,
                                items = page.items,
                                expandedContestId = expandedKey,
                                onToggleExpand = { key ->
                                    onQueryChange(query.copy(expandedKey = if (expandedKey == key) null else key))
                                },
                                onOpenArchive = onOpenContestArchive,
                                onOpenDiscussions = onOpenContestDiscussions,
                                onOpenNotice = onOpenNotice,
                                onCopyQQ = { name, qq -> copyQQ(name, qq) },
                                listState = timelineListState,
                            )

                            ScheduleViewMode.CALENDAR -> ScheduleCalendarView(
                                asOfDate = asOfDate,
                                displayedMonthIso = query.calendarMonthIso,
                                selectedDateIso = query.selectedDateIso,
                                onDisplayedMonthChange = { nextIso ->
                                    onQueryChange(query.copy(calendarMonthIso = nextIso, selectedDateIso = null))
                                },
                                onSelectedDateChange = { nextDate ->
                                    onQueryChange(query.copy(selectedDateIso = nextDate))
                                },
                                items = page.items,
                                expandedContestId = expandedKey,
                                onToggleExpand = { key ->
                                    onQueryChange(query.copy(expandedKey = if (expandedKey == key) null else key))
                                },
                                onOpenArchive = onOpenContestArchive,
                                onOpenDiscussions = onOpenContestDiscussions,
                                onOpenNotice = onOpenNotice,
                                onCopyQQ = { name, qq -> copyQQ(name, qq) },
                                listState = calendarListState,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CategoryFilterPill(
    category: ScheduleCategory,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val accent = category.accentColor()
    val bg = if (selected) accent.copy(alpha = 0.14f) else MaterialTheme.colorScheme.surface
    val border = if (selected) accent.copy(alpha = 0.72f) else MaterialTheme.colorScheme.outlineVariant
    val textColor = if (selected) accent else MaterialTheme.colorScheme.onSurfaceVariant

    Surface(
        modifier = modifier
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(10.dp),
        color = bg,
        border = BorderStroke(if (selected) 1.25.dp else 1.dp, border),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            Box(
                modifier = Modifier
                    .size(7.dp)
                    .clip(CircleShape)
                    .background(if (selected) accent else accent.copy(alpha = 0.35f)),
            )
            Spacer(Modifier.width(5.dp))
            Text(
                text = category.label,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                color = textColor,
                maxLines = 1,
            )
        }
    }
}
