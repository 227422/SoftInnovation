package campus.app.feature.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.data.PageResult
import campus.app.core.model.Category
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.NoticeItem
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.feature.common.NoticeCard
import campus.app.feature.common.OfflineBanner
import campus.app.navigation.RequestGate
import kotlinx.coroutines.launch

/**
 * 新版通知主页（v2 三视图 + 分类/竞赛二级筛选 + 稳定游标分页 + 卡片一键关注）。
 *
 * 分页边界保护：
 * - 切换视图、分类、筛选或刷新时立刻清空旧列表与旧游标，并递增 [RequestGate] 丢弃迟到响应；
 * - 翻页遇到 409 list_changed / 422 invalid_cursor 时自动重置并重拉首屏，最多自动重试一次防止循环。
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HomeScreen(
    query: NoticeQuery,
    onQueryChange: (NoticeQuery) -> Unit,
    onOpenNotice: (String) -> Unit,
    onSetupProfile: () -> Unit,
    onOpenQuestionnaire: () -> Unit,
) {
    val container = LocalAppContainer.current
    val scope = rememberCoroutineScope()
    val gate = remember { RequestGate() }
    val feedFeature = container.notice.feedFeature
    val normalizedQuery = query.normalized()
    val latestQuery by rememberUpdatedState(normalizedQuery)

    var reloadKey by remember { mutableIntStateOf(0) }
    var state by remember { mutableStateOf<FeedUiState>(FeedUiState.Loading) }
    var actionMessage by remember { mutableStateOf<String?>(null) }
    var noSubscriptionHint by remember { mutableStateOf(false) }
    var busyFollowIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    // 通知 ID → 幂等键：仅网络可重试失败保留，成功/冲突/校验错误移除。
    val pendingFollowKeys = remember { mutableMapOf<String, String>() }

    suspend fun loadFirstPage(
        targetQuery: NoticeQuery,
        maxAutoResets: Int = 1,
    ) {
        if (!feedFeature.available) {
            state = FeedUiState.FeatureUnavailable
            return
        }
        for (attempt in 0..maxAutoResets) {
            val token = gate.next()
            state = FeedUiState.Loading
            noSubscriptionHint = false
            val result = container.notice.page(targetQuery, cursor = null, limit = 20)
            if (!gate.isCurrent(token)) return
            when (result) {
                is PageResult.Fresh -> {
                    if (targetQuery.view == NoticeView.SUBSCRIBED && result.page.items.isEmpty() && targetQuery.category == null) {
                        val saved = container.profile.questionnaire()
                        if (gate.isCurrent(token) && saved is ApiResult.Success) {
                            noSubscriptionHint = saved.value.subscribedCategoryCount == 0
                        }
                    }
                    state = FeedUiState.Content(
                        items = result.page.items,
                        nextCursor = result.page.nextCursor,
                        offline = false,
                        cachedAt = null,
                    )
                    return
                }

                is PageResult.Cached -> {
                    state = FeedUiState.Content(
                        items = result.page.items,
                        nextCursor = null,
                        offline = true,
                        cachedAt = result.cachedAt,
                    )
                    return
                }

                is PageResult.Failed -> {
                    if (!result.error.requiresPageReset || attempt >= maxAutoResets) {
                        state = FeedUiState.Failed(result.error)
                        return
                    }
                }
            }
        }
    }

    LaunchedEffect(container, normalizedQuery, reloadKey) {
        actionMessage = null
        loadFirstPage(normalizedQuery)
    }

    fun loadMore() {
        val snapshot = state as? FeedUiState.Content ?: return
        val cursor = snapshot.nextCursor ?: return
        if (snapshot.loadingMore || snapshot.offline) return

        val token = gate.next()
        val requestQuery = latestQuery
        state = snapshot.copy(loadingMore = true, loadMoreError = null)
        scope.launch {
            val result = container.notice.page(requestQuery, cursor = cursor, limit = 20)
            if (!gate.isCurrent(token)) return@launch
            // 始终读取最新 state，避免翻页请求期间完成的关注/取消关注被旧快照覆盖。
            val latest = state as? FeedUiState.Content ?: return@launch
            when (result) {
                is PageResult.Fresh -> {
                    val existingIds = latest.items.mapTo(HashSet()) { it.noticeId }
                    val appended = result.page.items.filter { it.noticeId !in existingIds }
                    state = latest.copy(
                        items = latest.items + appended,
                        nextCursor = result.page.nextCursor,
                        loadingMore = false,
                        loadMoreError = null,
                    )
                }

                is PageResult.Cached -> {
                    state = latest.copy(loadingMore = false, loadMoreError = "当前离线，暂无法加载更多")
                }

                is PageResult.Failed -> {
                    if (result.error.requiresPageReset) {
                        actionMessage = "列表条件已更新，已为你刷新首屏"
                        loadFirstPage(requestQuery, maxAutoResets = 0)
                    } else {
                        state = latest.copy(
                            loadingMore = false,
                            loadMoreError = result.error.describe(),
                        )
                    }
                }
            }
        }
    }

    fun toggleFollow(item: NoticeItem) {
        if (item.noticeId in busyFollowIds) return
        val targetStarred = !item.follow.starred
        val key = pendingFollowKeys.getOrPut(item.noticeId) { container.notice.newIdempotencyKey() }
        busyFollowIds = busyFollowIds + item.noticeId
        actionMessage = null
        scope.launch {
            when (val result = container.notice.setFollow(item.noticeId, targetStarred, item.follow.version, key)) {
                is ApiResult.Success -> {
                    pendingFollowKeys.remove(item.noticeId)
                    val updated = result.value
                    val current = state as? FeedUiState.Content
                    if (current != null) {
                        // 按回调时的当前实际视图决定更新方式，防止跨视图切换后误删「全部」或「订阅」中的通知。
                        val activeView = latestQuery.view
                        val nextItems = if (activeView == NoticeView.FOLLOWING && !updated.starred) {
                            current.items.filterNot { it.noticeId == item.noticeId }
                        } else {
                            current.items.map {
                                if (it.noticeId == item.noticeId) it.copy(follow = updated) else it
                            }
                        }
                        state = current.copy(items = nextItems)
                    }
                    actionMessage = if (updated.starred) "已加入关注" else "已取消关注"
                }

                is ApiResult.Failure -> {
                    val err = result.error
                    when {
                        err == ApiError.VersionConflict -> {
                            pendingFollowKeys.remove(item.noticeId)
                            actionMessage = "关注状态已在其他设备更新，已重新读取列表"
                            reloadKey += 1
                        }

                        err == ApiError.NoticeNotFound -> {
                            pendingFollowKeys.remove(item.noticeId)
                            actionMessage = "这条通知已不可见，已刷新列表"
                            reloadKey += 1
                        }

                        err.isNetworkFailure || err is ApiError.ServiceUnavailable -> {
                            actionMessage = "网络波动，可再次点击重试（不会重复提交）"
                        }

                        else -> {
                            pendingFollowKeys.remove(item.noticeId)
                            actionMessage = err.describe()
                        }
                    }
                }
            }
            busyFollowIds = busyFollowIds - item.noticeId
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
    ) {
        // 顶部栏：三视图切换 + 刷新 + 四类筛选 + 竞赛专属二级筛选
        Surface(
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 0.dp,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 10.dp, bottom = 8.dp),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    ViewSegmentedBar(
                        selected = normalizedQuery.view,
                        onSelect = { nextView ->
                            if (nextView != normalizedQuery.view) {
                                onQueryChange(normalizedQuery.copy(view = nextView))
                            }
                        },
                    )
                    Text(
                        text = "刷新",
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.Medium,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .clickable { reloadKey += 1 }
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                    )
                }

                Spacer(Modifier.height(8.dp))

                // 四类横滑筛选胶囊（切离「竞赛」自动清除竞赛二级筛选）
                LazyRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    contentPadding = PaddingValues(horizontal = 14.dp),
                ) {
                    item(key = "all") {
                        CategoryPill(
                            label = "全部",
                            selected = normalizedQuery.category == null,
                            onClick = {
                                if (normalizedQuery.category != null) {
                                    onQueryChange(
                                        normalizedQuery.copy(
                                            category = null,
                                            q4MatchOnly = false,
                                            contestBadge = null,
                                        ),
                                    )
                                }
                            },
                        )
                    }
                    items(Category.tabs, key = { it.wire }) { cat ->
                        CategoryPill(
                            label = cat.label,
                            selected = normalizedQuery.category == cat,
                            onClick = {
                                if (normalizedQuery.category != cat) {
                                    onQueryChange(
                                        normalizedQuery.copy(
                                            category = cat,
                                            q4MatchOnly = if (cat == Category.COMPETITION) normalizedQuery.q4MatchOnly else false,
                                            contestBadge = if (cat == Category.COMPETITION) normalizedQuery.contestBadge else null,
                                        ),
                                    )
                                }
                            },
                        )
                    }
                }

                // 竞赛专属二级筛选：仅选「竞赛」时展开
                if (normalizedQuery.category == Category.COMPETITION) {
                    Spacer(Modifier.height(6.dp))
                    FlowRow(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        FilterChip(
                            selected = normalizedQuery.q4MatchOnly,
                            onClick = {
                                onQueryChange(normalizedQuery.copy(q4MatchOnly = !normalizedQuery.q4MatchOnly))
                            },
                            label = { Text("契合我的偏好", style = MaterialTheme.typography.labelSmall) },
                        )
                        FilterChip(
                            selected = normalizedQuery.contestBadge == ContestBadgeStatus.CONFIRMED,
                            onClick = {
                                val next = if (normalizedQuery.contestBadge == ContestBadgeStatus.CONFIRMED) {
                                    null
                                } else {
                                    ContestBadgeStatus.CONFIRMED
                                }
                                onQueryChange(normalizedQuery.copy(contestBadge = next))
                            },
                            label = { Text("本院已核实", style = MaterialTheme.typography.labelSmall) },
                        )
                        FilterChip(
                            selected = normalizedQuery.contestBadge == ContestBadgeStatus.UNVERIFIED,
                            onClick = {
                                val next = if (normalizedQuery.contestBadge == ContestBadgeStatus.UNVERIFIED) {
                                    null
                                } else {
                                    ContestBadgeStatus.UNVERIFIED
                                }
                                onQueryChange(normalizedQuery.copy(contestBadge = next))
                            },
                            label = { Text("在册待核", style = MaterialTheme.typography.labelSmall) },
                        )
                    }
                }
            }
        }

        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

        actionMessage?.let { msg ->
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = msg,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onPrimaryContainer,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                )
            }
        }

        Box(modifier = Modifier.fillMaxWidth().weight(1f)) {
            when (val current = state) {
                FeedUiState.Loading -> LoadingBox()

                FeedUiState.FeatureUnavailable -> MessageBox(
                    title = feedFeature.pendingMessage,
                    detail = "稍后再试",
                )

                is FeedUiState.Failed -> WhenFeedFailed(
                    error = current.error,
                    view = normalizedQuery.view,
                    onRetry = { reloadKey += 1 },
                    onSetupProfile = onSetupProfile,
                    onSwitchToBrowse = { onQueryChange(NoticeQuery(view = NoticeView.BROWSE)) },
                )

                is FeedUiState.Content -> {
                    // 仅当列表为空且不存在后续游标时才展示空态；若清空了当前页但还有下一页，必须继续提供加载入口。
                    if (current.items.isEmpty() && current.nextCursor == null) {
                        EmptyFeedCard(
                            query = normalizedQuery,
                            offline = current.offline,
                            cachedAt = current.cachedAt,
                            noSubscriptionHint = noSubscriptionHint,
                            onOpenQuestionnaire = onOpenQuestionnaire,
                            onSwitchToBrowse = { onQueryChange(NoticeQuery(view = NoticeView.BROWSE)) },
                            onClearFilters = { onQueryChange(NoticeQuery(view = normalizedQuery.view)) },
                            onRefresh = { reloadKey += 1 },
                        )
                    } else {
                        LazyColumn(
                            modifier = Modifier.fillMaxSize(),
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(9.dp),
                        ) {
                            if (current.offline) {
                                item(key = "offline-banner") { OfflineBanner(current.cachedAt) }
                            }
                            if (current.items.isEmpty() && current.nextCursor != null) {
                                item(key = "page-cleared-hint") {
                                    Text(
                                        text = "当前页条目已全部移出，下方还有更多通知可继续加载",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        textAlign = TextAlign.Center,
                                        modifier = Modifier.fillMaxWidth().padding(vertical = 16.dp),
                                    )
                                }
                            }
                            items(current.items, key = { it.noticeId }) { item ->
                                NoticeCard(
                                    item = item,
                                    onClick = { onOpenNotice(item.noticeId) },
                                    followBusy = item.noticeId in busyFollowIds,
                                    onToggleFollow = { toggleFollow(item) },
                                )
                            }
                            item(key = "pagination-footer") {
                                PaginationFooter(
                                    hasMore = current.nextCursor != null && !current.offline,
                                    loadingMore = current.loadingMore,
                                    loadMoreError = current.loadMoreError,
                                    onLoadMore = { loadMore() },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ViewSegmentedBar(
    selected: NoticeView,
    onSelect: (NoticeView) -> Unit,
) {
    Row(
        modifier = Modifier
            .background(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(12.dp),
            )
            .padding(3.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        NoticeView.entries.forEach { view ->
            val isSelected = view == selected
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(9.dp))
                    .background(
                        if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant,
                    )
                    .clickable { onSelect(view) }
                    .padding(horizontal = 14.dp, vertical = 6.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = view.label,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Medium,
                    color = if (isSelected) {
                        MaterialTheme.colorScheme.onPrimary
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }
        }
    }
}

@Composable
private fun CategoryPill(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(20.dp)
    Surface(
        shape = shape,
        color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface,
        border = if (selected) null else BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        modifier = Modifier.clip(shape).clickable(onClick = onClick),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            color = if (selected) {
                MaterialTheme.colorScheme.onPrimary
            } else {
                MaterialTheme.colorScheme.onSurface
            },
            modifier = Modifier.padding(horizontal = 13.dp, vertical = 6.dp),
        )
    }
}

@Composable
private fun PaginationFooter(
    hasMore: Boolean,
    loadingMore: Boolean,
    loadMoreError: String?,
    onLoadMore: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        when {
            loadingMore -> {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                    Text(
                        text = "正在加载下一页…",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            loadMoreError != null -> {
                Text(
                    text = loadMoreError,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.error,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(4.dp))
                TextButton(onClick = onLoadMore) { Text("重试加载更多") }
            }

            hasMore -> {
                OutlinedButton(onClick = onLoadMore) { Text("加载更多通知") }
            }

            else -> {
                Text(
                    text = "已显示全部通知",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun EmptyFeedCard(
    query: NoticeQuery,
    offline: Boolean,
    cachedAt: String?,
    noSubscriptionHint: Boolean,
    onOpenQuestionnaire: () -> Unit,
    onSwitchToBrowse: () -> Unit,
    onClearFilters: () -> Unit,
    onRefresh: () -> Unit,
) {
    val hasActiveFilter = query.category != null || query.q4MatchOnly || query.contestBadge != null
    Box(
        modifier = Modifier.fillMaxSize().padding(20.dp),
        contentAlignment = Alignment.Center,
    ) {
        OutlinedCard(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(16.dp),
            colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(22.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                when {
                    offline -> {
                        Text("当前离线，暂无缓存通知", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "缓存时间：${cachedAt ?: "未知"}，请联网后重试",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(14.dp))
                        Button(onClick = onRefresh) { Text("重试刷新") }
                    }

                    hasActiveFilter -> {
                        Text("当前筛选下暂无通知", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "可以清空筛选条件，或切换到「全部」查看历史通知。",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(14.dp))
                        Button(onClick = onClearFilters) { Text("清空筛选") }
                    }

                    query.view == NoticeView.SUBSCRIBED -> {
                        Text(
                            text = if (noSubscriptionHint) "还没有开启任何订阅类别" else "暂时没有新的订阅通知",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = if (noSubscriptionHint) {
                                "在问卷中勾选你关心的竞赛、升学留学、实习就业或日常通知，新动态会第一时间出现在这里。"
                            } else {
                                "当前订阅类别下暂无未截止的新通知，你可以去调整订阅偏好或先逛逛「全部」通知。"
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(16.dp))
                        Button(onClick = onOpenQuestionnaire, modifier = Modifier.fillMaxWidth()) {
                            Text("去设置订阅偏好（问卷 Q2）")
                        }
                        Spacer(Modifier.height(6.dp))
                        OutlinedButton(onClick = onSwitchToBrowse, modifier = Modifier.fillMaxWidth()) {
                            Text("先看「全部」适用通知")
                        }
                    }

                    query.view == NoticeView.FOLLOWING -> {
                        Text("还没有关注任何通知", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "点击通知卡片右上角的星标，或在详情页点「关注」即可收藏重要通知。",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(14.dp))
                        Button(onClick = onSwitchToBrowse) { Text("去逛逛「全部」通知") }
                    }

                    else -> {
                        Text("暂时没有适用通知", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "稍后刷新再看看",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.height(14.dp))
                        Button(onClick = onRefresh) { Text("刷新") }
                    }
                }
            }
        }
    }
}

@Composable
private fun WhenFeedFailed(
    error: ApiError,
    view: NoticeView,
    onRetry: () -> Unit,
    onSetupProfile: () -> Unit,
    onSwitchToBrowse: () -> Unit,
) {
    when {
        error == ApiError.ProfileIncomplete && view == NoticeView.SUBSCRIBED -> {
            Box(
                modifier = Modifier.fillMaxSize().padding(20.dp),
                contentAlignment = Alignment.Center,
            ) {
                OutlinedCard(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(16.dp),
                    colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text(
                            text = "先完善你的学籍资料",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = "补全学校、学院、专业和在读年级后，即可开启专属的个性化通知订阅与本院竞赛认定角标。",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(16.dp))
                        Button(onClick = onSetupProfile, modifier = Modifier.fillMaxWidth()) {
                            Text("去完善学籍资料")
                        }
                        Spacer(Modifier.height(6.dp))
                        OutlinedButton(onClick = onSwitchToBrowse, modifier = Modifier.fillMaxWidth()) {
                            Text("先逛逛「全部」通知")
                        }
                    }
                }
            }
        }

        error.isSessionExpired -> MessageBox(
            title = "登录状态已失效，请重新登录",
            detail = "只有服务端确认会话失效时才需要重新登录",
            actionText = "重试",
            onAction = onRetry,
        )

        error is ApiError.ContractPending -> MessageBox(
            title = error.describe(),
            detail = "稍后再试",
            actionText = "重试",
            onAction = onRetry,
        )

        else -> MessageBox(
            title = error.describe(),
            detail = "请检查网络后重试",
            actionText = "重试",
            onAction = onRetry,
        )
    }
}

private sealed interface FeedUiState {
    data object Loading : FeedUiState
    data object FeatureUnavailable : FeedUiState
    data class Content(
        val items: List<NoticeItem>,
        val nextCursor: String?,
        val offline: Boolean,
        val cachedAt: String?,
        val loadingMore: Boolean = false,
        val loadMoreError: String? = null,
    ) : FeedUiState

    data class Failed(val error: ApiError) : FeedUiState
}
