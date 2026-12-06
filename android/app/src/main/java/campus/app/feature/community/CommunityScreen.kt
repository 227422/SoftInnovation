package campus.app.feature.community

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.model.CommunityFeedTab
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityQuery
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.CommunityTopics
import campus.app.core.model.PostType
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.navigation.RequestGate
import kotlinx.coroutines.launch

/**
 * 社区主列表页：支持推荐/最新/关注/收藏切换、关键词搜索、话题与求助/解惑筛选、游标翻页、
 * 互动操作以及右下角悬浮发帖入口。也可复用于「某条通知的相关讨论」独立页。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CommunityScreen(
    query: CommunityQuery,
    onQueryChange: (CommunityQuery) -> Unit,
    onOpenPost: (String) -> Unit,
    onOpenAuthor: (String) -> Unit,
    onOpenNotice: (String) -> Unit,
    onCreatePost: () -> Unit,
    onEditPost: (String) -> Unit,
    headerTitle: String? = null,
    headerSubtitle: String? = null,
    onBack: (() -> Unit)? = null,
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val currentUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val scope = rememberCoroutineScope()
    val gate = remember { RequestGate() }
    val snackbar = remember { SnackbarHostState() }

    val isScopedDiscussion = query.noticeId != null || query.contestId != null
    var reloadKey by remember { mutableIntStateOf(0) }
    var searchDraft by remember(query.searchQuery) { mutableStateOf(query.searchQuery.orEmpty()) }
    var state by remember { mutableStateOf<CommunityFeedUiState>(CommunityFeedUiState.Loading) }
    var busyLikeIds by remember { mutableStateOf(emptySet<String>()) }
    var busyBookmarkIds by remember { mutableStateOf(emptySet<String>()) }
    var deletingPostIds by remember { mutableStateOf(emptySet<String>()) }
    var reportTarget by remember { mutableStateOf<CommunityPost?>(null) }
    var reportBusy by remember { mutableStateOf(false) }
    var reportError by remember { mutableStateOf<String?>(null) }

    fun toast(msg: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(msg, duration = SnackbarDuration.Short)
        }
    }

    LaunchedEffect(container, query, reloadKey) {
        val token = gate.next()
        state = CommunityFeedUiState.Loading
        val result = container.community.posts(query = query, cursor = null, limit = 20)
        if (!gate.isCurrent(token)) return@LaunchedEffect
        state = when (result) {
            is ApiResult.Success -> CommunityFeedUiState.Content(
                items = result.value.items,
                nextCursor = result.value.nextCursor,
                loadingMore = false,
                loadMoreError = null,
            )

            is ApiResult.Failure -> CommunityFeedUiState.Failed(result.error)
        }
    }

    fun loadMore() {
        val current = state as? CommunityFeedUiState.Content ?: return
        val cursor = current.nextCursor ?: return
        if (current.loadingMore) return
        val token = gate.current()
        state = current.copy(loadingMore = true, loadMoreError = null)
        scope.launch {
            val result = container.community.posts(query = query, cursor = cursor, limit = 20)
            if (!gate.isCurrent(token)) return@launch
            val latest = state as? CommunityFeedUiState.Content ?: return@launch
            when (result) {
                is ApiResult.Success -> {
                    val existingIds = latest.items.map { it.postId }.toSet()
                    val merged = latest.items + result.value.items.filterNot { it.postId in existingIds }
                    state = latest.copy(
                        items = merged,
                        nextCursor = result.value.nextCursor,
                        loadingMore = false,
                        loadMoreError = null,
                    )
                }

                is ApiResult.Failure -> {
                    if (result.error.requiresPageReset) {
                        toast(result.error.describe())
                        reloadKey += 1
                    } else {
                        state = latest.copy(loadingMore = false, loadMoreError = result.error.describe())
                    }
                }
            }
        }
    }

    fun toggleLike(post: CommunityPost) {
        if (post.postId in busyLikeIds) return
        busyLikeIds = busyLikeIds + post.postId
        scope.launch {
            when (val res = container.community.setLike(post.postId, !post.liked)) {
                is ApiResult.Success -> {
                    val current = state as? CommunityFeedUiState.Content
                    if (current != null) {
                        state = current.copy(
                            items = current.items.map {
                                if (it.postId == post.postId) {
                                    it.copy(liked = res.value.liked, likeCount = res.value.likeCount)
                                } else {
                                    it
                                }
                            },
                        )
                    }
                }

                is ApiResult.Failure -> toast(res.error.describe())
            }
            busyLikeIds = busyLikeIds - post.postId
        }
    }

    fun toggleBookmark(post: CommunityPost) {
        if (post.postId in busyBookmarkIds) return
        busyBookmarkIds = busyBookmarkIds + post.postId
        scope.launch {
            when (val res = container.community.setBookmark(post.postId, !post.bookmarked)) {
                is ApiResult.Success -> {
                    val current = state as? CommunityFeedUiState.Content
                    if (current != null) {
                        val updatedList = current.items.mapNotNull { item ->
                            if (item.postId != post.postId) {
                                item
                            } else if (query.bookmarkedOnly && !res.value.bookmarked) {
                                null
                            } else {
                                item.copy(
                                    bookmarked = res.value.bookmarked,
                                    bookmarkCount = res.value.bookmarkCount,
                                )
                            }
                        }
                        state = current.copy(items = updatedList)
                    }
                    toast(if (res.value.bookmarked) "已收藏帖子" else "已取消收藏")
                }

                is ApiResult.Failure -> toast(res.error.describe())
            }
            busyBookmarkIds = busyBookmarkIds - post.postId
        }
    }

    fun deletePost(post: CommunityPost) {
        if (post.postId in deletingPostIds) return
        deletingPostIds = deletingPostIds + post.postId
        scope.launch {
            try {
                when (val res = container.community.deletePost(post.postId)) {
                    is ApiResult.Success -> {
                        val current = state as? CommunityFeedUiState.Content
                        if (current != null) {
                            state = current.copy(items = current.items.filterNot { it.postId == post.postId })
                        }
                        toast("已撤回帖子")
                    }

                    is ApiResult.Failure -> toast(res.error.describe())
                }
            } finally {
                deletingPostIds = deletingPostIds - post.postId
            }
        }
    }

    fun submitSearch() {
        val cleaned = CommunityTextRules.normalizeNullable(searchDraft)
        if (cleaned != null && CommunityTextRules.codePoints(cleaned) > CommunityTextRules.SEARCH_QUERY_MAX) {
            toast("搜索词最多 ${CommunityTextRules.SEARCH_QUERY_MAX} 个字符")
            return
        }
        onQueryChange(query.copy(searchQuery = cleaned).normalized())
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            if (onBack != null && headerTitle != null) {
                TopAppBar(
                    title = {
                        Column {
                            Text(headerTitle, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            headerSubtitle?.let {
                                Text(
                                    text = it,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    },
                    navigationIcon = { TextButton(onClick = onBack) { Text("返回") } },
                )
            }
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = onCreatePost,
                containerColor = MaterialTheme.colorScheme.primary,
                contentColor = MaterialTheme.colorScheme.onPrimary,
            ) {
                Text(
                    text = "+",
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                )
            }
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background),
        ) {
            if (!isScopedDiscussion) {
                Surface(color = MaterialTheme.colorScheme.surface) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 12.dp, vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        // 顶部四视图：推荐 / 最新 / 关注 / 收藏
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            CommunityFeedTab.entries.forEach { tab ->
                                FilterChip(
                                    selected = query.tab == tab,
                                    onClick = { onQueryChange(query.copy(tab = tab).normalized()) },
                                    label = { Text(tab.label, style = MaterialTheme.typography.labelMedium) },
                                )
                            }
                            Spacer(Modifier.weight(1f))
                            TextButton(onClick = { reloadKey += 1 }) {
                                Text("刷新", style = MaterialTheme.typography.labelMedium)
                            }
                        }

                        // 极简关键词搜索行
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            OutlinedTextField(
                                value = searchDraft,
                                onValueChange = { searchDraft = it },
                                placeholder = { Text("搜帖子关键词（如 蓝桥杯、保研、找队友）") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                                keyboardActions = KeyboardActions(onSearch = { submitSearch() }),
                                trailingIcon = {
                                    if (searchDraft.isNotEmpty() || query.searchQuery != null) {
                                        TextButton(
                                            onClick = {
                                                searchDraft = ""
                                                onQueryChange(query.copy(searchQuery = null).normalized())
                                            },
                                        ) { Text("清除") }
                                    }
                                },
                                modifier = Modifier.weight(1f),
                            )
                            Button(
                                onClick = { submitSearch() },
                                shape = RoundedCornerShape(10.dp),
                            ) {
                                Text("搜索")
                            }
                        }

                        // 帖型 + 话题横滑筛选条
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            FilterChip(
                                selected = query.postType == null && query.topicTag == null,
                                onClick = {
                                    onQueryChange(query.copy(topicTag = null, postType = null).normalized())
                                },
                                label = { Text("全部") },
                            )
                            PostType.entries.forEach { pt ->
                                FilterChip(
                                    selected = query.postType == pt,
                                    onClick = {
                                        val next = if (query.postType == pt) null else pt
                                        onQueryChange(query.copy(postType = next).normalized())
                                    },
                                    label = { Text(pt.label) },
                                )
                            }
                            CommunityTopics.all.forEach { topic ->
                                FilterChip(
                                    selected = query.topicTag == topic.id,
                                    onClick = {
                                        val next = if (query.topicTag == topic.id) null else topic.id
                                        onQueryChange(query.copy(topicTag = next).normalized())
                                    },
                                    label = { Text(topic.label) },
                                )
                            }
                        }
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                when (val current = state) {
                    CommunityFeedUiState.Loading -> LoadingBox()

                    is CommunityFeedUiState.Failed -> MessageBox(
                        title = "社区加载失败",
                        detail = current.error.describe(),
                        actionText = "重试",
                        onAction = { reloadKey += 1 },
                        danger = current.error !is ApiError.NetworkUnavailable,
                    )

                    is CommunityFeedUiState.Content -> {
                        if (current.items.isEmpty() && current.nextCursor == null) {
                            val emptyTitle = when {
                                isScopedDiscussion -> "这条通知还没有讨论"
                                query.tab == CommunityFeedTab.FOLLOWING -> "还没有关注对象的帖子"
                                query.tab == CommunityFeedTab.BOOKMARKED -> "还没有收藏的帖子"
                                query.searchQuery != null -> "没有搜到相关帖子"
                                else -> "暂时还没有帖子"
                            }
                            val emptyDetail = when {
                                isScopedDiscussion -> "点右下角 + 号，发第一条找队友或避坑讨论吧"
                                query.tab == CommunityFeedTab.FOLLOWING -> "在社区里点进同学主页关注后，TA 的动态会出现在这里"
                                query.tab == CommunityFeedTab.BOOKMARKED -> "看到干货贴点一下收藏，方便随时回看"
                                else -> "点右下角 + 号发一条求助或经验分享吧"
                            }
                            MessageBox(
                                title = emptyTitle,
                                detail = emptyDetail,
                                actionText = "发帖参与",
                                onAction = onCreatePost,
                                actionSecondaryText = "刷新",
                                onActionSecondary = { reloadKey += 1 },
                            )
                        } else {
                            LazyColumn(
                                modifier = Modifier.fillMaxSize(),
                                contentPadding = PaddingValues(
                                    start = 12.dp,
                                    end = 12.dp,
                                    top = 12.dp,
                                    bottom = 84.dp,
                                ),
                                verticalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                items(current.items, key = { it.postId }) { post ->
                                    CommunityPostCard(
                                        post = post,
                                        isSelfAuthor = currentUserId != null && post.author.authorId == currentUserId,
                                        likeBusy = post.postId in busyLikeIds,
                                        bookmarkBusy = post.postId in busyBookmarkIds,
                                        onOpenDetail = { onOpenPost(post.postId) },
                                        onOpenAuthor = onOpenAuthor,
                                        onOpenNotice = onOpenNotice,
                                        onToggleLike = { toggleLike(post) },
                                        onToggleBookmark = { toggleBookmark(post) },
                                        onReport = {
                                            reportTarget = post
                                            reportError = null
                                        },
                                        onEdit = { onEditPost(post.postId) },
                                        onDelete = { deletePost(post) },
                                    )
                                }

                                item {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(vertical = 8.dp),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        when {
                                            current.loadingMore -> Row(
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            ) {
                                                CircularProgressIndicator(
                                                    modifier = Modifier.height(18.dp).width(18.dp),
                                                    strokeWidth = 2.dp,
                                                )
                                                Text(
                                                    "加载更多…",
                                                    style = MaterialTheme.typography.bodySmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                )
                                            }

                                            current.loadMoreError != null -> OutlinedButton(onClick = { loadMore() }) {
                                                Text("加载失败，点击重试")
                                            }

                                            current.nextCursor != null -> OutlinedButton(onClick = { loadMore() }) {
                                                Text("加载更多帖子")
                                            }

                                            else -> Text(
                                                text = "已经到底了",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    reportTarget?.let { target ->
        ReportDialog(
            targetLabel = "帖子",
            busy = reportBusy,
            error = reportError,
            onDismiss = { reportTarget = null },
            onSubmit = { reason ->
                reportBusy = true
                reportError = null
                scope.launch {
                    when (val res = container.community.report("post", target.postId, reason)) {
                        is ApiResult.Success -> {
                            reportTarget = null
                            toast("举报已提交，感谢反馈")
                        }

                        is ApiResult.Failure -> reportError = res.error.describe()
                    }
                    reportBusy = false
                }
            },
        )
    }
}

private sealed interface CommunityFeedUiState {
    data object Loading : CommunityFeedUiState
    data class Content(
        val items: List<CommunityPost>,
        val nextCursor: String?,
        val loadingMore: Boolean,
        val loadMoreError: String?,
    ) : CommunityFeedUiState

    data class Failed(val error: ApiError) : CommunityFeedUiState
}
