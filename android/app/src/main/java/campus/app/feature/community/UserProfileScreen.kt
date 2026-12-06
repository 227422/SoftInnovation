package campus.app.feature.community

import androidx.compose.foundation.background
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
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityQuery
import campus.app.core.model.CommunityUserPage
import campus.app.core.model.PublicProfile
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.AppCard
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.feature.common.NoticePill
import campus.app.navigation.RequestGate
import kotlinx.coroutines.launch

/**
 * 社区公开个人主页：点击头像或用户名进入，展示公开资料（头像、昵称、年级、地域、签名）、
 * 发帖/粉丝/关注数、一键关注对方（看自己时可编辑昵称与头像）以及 TA 的公开帖子分页列表。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun UserProfileScreen(
    userId: String,
    onBack: () -> Unit,
    onOpenPost: (String) -> Unit,
    onOpenNotice: (String) -> Unit,
    onEditPost: (String) -> Unit,
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val currentUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val currentProfileUserId by rememberUpdatedState(userId)
    val scope = rememberCoroutineScope()
    val gate = remember { RequestGate() }
    val postsGate = remember { RequestGate() }
    val snackbar = remember { SnackbarHostState() }

    var reloadKey by remember(userId) { mutableIntStateOf(0) }
    var userState by remember(userId) { mutableStateOf<UserPageUiState>(UserPageUiState.Loading) }
    var posts by remember(userId) { mutableStateOf<List<CommunityPost>>(emptyList()) }
    var nextCursor by remember(userId) { mutableStateOf<String?>(null) }
    var postsLoading by remember(userId) { mutableStateOf(false) }
    var postsError by remember(userId) { mutableStateOf<String?>(null) }
    var followBusy by remember(userId) { mutableStateOf(false) }
    var busyLikeIds by remember { mutableStateOf(emptySet<String>()) }
    var busyBookmarkIds by remember { mutableStateOf(emptySet<String>()) }
    var deletingPostIds by remember { mutableStateOf(emptySet<String>()) }
    var showEditPublicProfile by remember { mutableStateOf(false) }
    var reportTarget by remember { mutableStateOf<CommunityPost?>(null) }
    var reportBusy by remember { mutableStateOf(false) }
    var reportError by remember { mutableStateOf<String?>(null) }

    fun toast(msg: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(msg, duration = SnackbarDuration.Short)
        }
    }

    fun reloadAuthorPosts() {
        val pageToken = gate.current()
        val pToken = postsGate.next()
        postsLoading = true
        postsError = null
        nextCursor = null
        scope.launch {
            val listRes = container.community.posts(
                query = CommunityQuery(authorId = userId),
                cursor = null,
                limit = 20,
            )
            if (!gate.isCurrent(pageToken) || !postsGate.isCurrent(pToken)) return@launch
            when (listRes) {
                is ApiResult.Success -> {
                    posts = listRes.value.items
                    nextCursor = listRes.value.nextCursor
                    postsError = null
                }

                is ApiResult.Failure -> postsError = listRes.error.describe()
            }
            postsLoading = false
        }
    }

    LaunchedEffect(container, userId, reloadKey) {
        val token = gate.next()
        val pToken = postsGate.next()
        userState = UserPageUiState.Loading
        posts = emptyList()
        nextCursor = null
        postsError = null
        postsLoading = false
        val res = container.community.userPage(userId)
        if (!gate.isCurrent(token)) return@LaunchedEffect
        when (res) {
            is ApiResult.Success -> {
                userState = UserPageUiState.Content(res.value)
                postsLoading = true
                val listRes = container.community.posts(
                    query = CommunityQuery(authorId = userId),
                    cursor = null,
                    limit = 20,
                )
                if (!gate.isCurrent(token) || !postsGate.isCurrent(pToken)) return@LaunchedEffect
                when (listRes) {
                    is ApiResult.Success -> {
                        posts = listRes.value.items
                        nextCursor = listRes.value.nextCursor
                        postsError = null
                    }

                    is ApiResult.Failure -> postsError = listRes.error.describe()
                }
                postsLoading = false
            }

            is ApiResult.Failure -> userState = UserPageUiState.Failed(res.error)
        }
    }

    fun loadMorePosts() {
        val cursor = nextCursor ?: return
        if (postsLoading) return
        val pageToken = gate.current()
        val pToken = postsGate.current()
        postsLoading = true
        postsError = null
        scope.launch {
            val res = container.community.posts(
                query = CommunityQuery(authorId = userId),
                cursor = cursor,
                limit = 20,
            )
            if (!gate.isCurrent(pageToken) || !postsGate.isCurrent(pToken)) return@launch
            when (res) {
                is ApiResult.Success -> {
                    val existing = posts.map { it.postId }.toSet()
                    posts = posts + res.value.items.filterNot { it.postId in existing }
                    nextCursor = res.value.nextCursor
                    postsError = null
                    postsLoading = false
                }

                is ApiResult.Failure -> {
                    if (res.error.requiresPageReset) {
                        nextCursor = null
                        postsError = null
                        postsLoading = false
                        toast(res.error.describe())
                        reloadAuthorPosts()
                    } else {
                        postsError = res.error.describe()
                        postsLoading = false
                        toast(res.error.describe())
                    }
                }
            }
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text("同学主页") },
                navigationIcon = { TextButton(onClick = onBack) { Text("返回") } },
            )
        },
    ) { padding ->
        Box(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background),
        ) {
            when (val current = userState) {
                UserPageUiState.Loading -> LoadingBox()

                is UserPageUiState.Failed -> MessageBox(
                    title = if (current.error == ApiError.CommunityNotFound) "该用户不存在" else "主页加载失败",
                    detail = current.error.describe(),
                    actionText = if (current.error == ApiError.CommunityNotFound) "返回" else "重试",
                    onAction = {
                        if (current.error == ApiError.CommunityNotFound) onBack() else reloadKey += 1
                    },
                )

                is UserPageUiState.Content -> {
                    val page = current.page
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(12.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        item(key = "user-card") {
                            AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 16.dp) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                                ) {
                                    UserAvatar(
                                        avatarKey = page.author.avatarKey,
                                        nickname = page.author.nickname,
                                        size = 56.dp,
                                    )
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            text = page.author.nickname,
                                            style = MaterialTheme.typography.titleMedium,
                                            fontWeight = FontWeight.Bold,
                                        )
                                        Spacer(Modifier.height(4.dp))
                                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                            page.author.gradeLabel?.let {
                                                NoticePill(
                                                    text = it,
                                                    containerColor = MaterialTheme.colorScheme.primaryContainer,
                                                    contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                                                )
                                            }
                                            page.author.regionName?.takeIf { it.isNotBlank() }?.let {
                                                NoticePill(
                                                    text = it,
                                                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                                                    contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                                                )
                                            }
                                        }
                                    }
                                    if (page.isSelf) {
                                        OutlinedButton(onClick = { showEditPublicProfile = true }) {
                                            Text("编辑资料")
                                        }
                                    } else {
                                        if (page.isFollowing) {
                                            OutlinedButton(
                                                enabled = !followBusy,
                                                onClick = {
                                                    if (followBusy) return@OutlinedButton
                                                    val targetUserId = userId
                                                    followBusy = true
                                                    scope.launch {
                                                        try {
                                                            when (val res = container.community.setFollow(targetUserId, false)) {
                                                                is ApiResult.Success -> {
                                                                    if (currentProfileUserId == targetUserId) {
                                                                        val latest = (userState as? UserPageUiState.Content)?.page
                                                                        if (latest != null && latest.author.authorId == targetUserId) {
                                                                            userState = UserPageUiState.Content(
                                                                                latest.copy(
                                                                                    isFollowing = res.value.following,
                                                                                    followerCount = res.value.followerCount,
                                                                                ),
                                                                            )
                                                                        }
                                                                        toast("已取消关注")
                                                                    }
                                                                }

                                                                is ApiResult.Failure -> if (currentProfileUserId == targetUserId) {
                                                                    toast(res.error.describe())
                                                                }
                                                            }
                                                        } finally {
                                                            if (currentProfileUserId == targetUserId) followBusy = false
                                                        }
                                                    }
                                                },
                                            ) { Text("已关注") }
                                        } else {
                                            Button(
                                                enabled = !followBusy,
                                                onClick = {
                                                    if (followBusy) return@Button
                                                    val targetUserId = userId
                                                    followBusy = true
                                                    scope.launch {
                                                        try {
                                                            when (val res = container.community.setFollow(targetUserId, true)) {
                                                                is ApiResult.Success -> {
                                                                    if (currentProfileUserId == targetUserId) {
                                                                        val latest = (userState as? UserPageUiState.Content)?.page
                                                                        if (latest != null && latest.author.authorId == targetUserId) {
                                                                            userState = UserPageUiState.Content(
                                                                                latest.copy(
                                                                                    isFollowing = res.value.following,
                                                                                    followerCount = res.value.followerCount,
                                                                                ),
                                                                            )
                                                                        }
                                                                        toast("关注成功")
                                                                    }
                                                                }

                                                                is ApiResult.Failure -> if (currentProfileUserId == targetUserId) {
                                                                    toast(res.error.describe())
                                                                }
                                                            }
                                                        } finally {
                                                            if (currentProfileUserId == targetUserId) followBusy = false
                                                        }
                                                    }
                                                },
                                            ) { Text("关注") }
                                        }
                                    }
                                }

                                page.signature?.takeIf { it.isNotBlank() }?.let { sig ->
                                    Spacer(Modifier.height(10.dp))
                                    Text(
                                        text = sig,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }

                                Spacer(Modifier.height(14.dp))
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceEvenly,
                                ) {
                                    StatBlock(label = "帖子", count = page.postCount)
                                    StatBlock(label = "粉丝", count = page.followerCount)
                                    StatBlock(label = "关注", count = page.followingCount)
                                }
                            }
                        }

                        item(key = "posts-header") {
                            Text(
                                text = if (page.isSelf) "我发布的帖子" else "TA 发布的帖子",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.padding(horizontal = 4.dp, vertical = 2.dp),
                            )
                        }

                        if (posts.isEmpty() && !postsLoading && postsError == null) {
                            item(key = "posts-empty") {
                                AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 16.dp) {
                                    Text(
                                        text = "暂时还没有公开发布的帖子",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }

                        if (posts.isEmpty() && !postsLoading && postsError != null) {
                            item(key = "posts-error") {
                                AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 16.dp) {
                                    Column(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        Text(
                                            text = "帖子列表加载失败：$postsError",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.error,
                                        )
                                        OutlinedButton(onClick = { reloadAuthorPosts() }) {
                                            Text("重试")
                                        }
                                    }
                                }
                            }
                        }

                        items(posts, key = { it.postId }) { post ->
                            CommunityPostCard(
                                post = post,
                                isSelfAuthor = currentUserId != null && post.author.authorId == currentUserId,
                                likeBusy = post.postId in busyLikeIds,
                                bookmarkBusy = post.postId in busyBookmarkIds,
                                onOpenDetail = { onOpenPost(post.postId) },
                                onOpenAuthor = { /* 已在该作者主页 */ },
                                onOpenNotice = onOpenNotice,
                                onToggleLike = {
                                    if (post.postId in busyLikeIds) return@CommunityPostCard
                                    busyLikeIds = busyLikeIds + post.postId
                                    scope.launch {
                                        when (val res = container.community.setLike(post.postId, !post.liked)) {
                                            is ApiResult.Success -> {
                                                posts = posts.map {
                                                    if (it.postId == post.postId) {
                                                        it.copy(liked = res.value.liked, likeCount = res.value.likeCount)
                                                    } else {
                                                        it
                                                    }
                                                }
                                            }

                                            is ApiResult.Failure -> toast(res.error.describe())
                                        }
                                        busyLikeIds = busyLikeIds - post.postId
                                    }
                                },
                                onToggleBookmark = {
                                    if (post.postId in busyBookmarkIds) return@CommunityPostCard
                                    busyBookmarkIds = busyBookmarkIds + post.postId
                                    scope.launch {
                                        when (val res = container.community.setBookmark(post.postId, !post.bookmarked)) {
                                            is ApiResult.Success -> {
                                                posts = posts.map {
                                                    if (it.postId == post.postId) {
                                                        it.copy(
                                                            bookmarked = res.value.bookmarked,
                                                            bookmarkCount = res.value.bookmarkCount,
                                                        )
                                                    } else {
                                                        it
                                                    }
                                                }
                                                toast(if (res.value.bookmarked) "已收藏" else "已取消收藏")
                                            }

                                            is ApiResult.Failure -> toast(res.error.describe())
                                        }
                                        busyBookmarkIds = busyBookmarkIds - post.postId
                                    }
                                },
                                onReport = {
                                    reportTarget = post
                                    reportError = null
                                },
                                onEdit = { onEditPost(post.postId) },
                                onDelete = {
                                    if (post.postId in deletingPostIds) return@CommunityPostCard
                                    deletingPostIds = deletingPostIds + post.postId
                                    scope.launch {
                                        try {
                                            when (val res = container.community.deletePost(post.postId)) {
                                                is ApiResult.Success -> {
                                                    posts = posts.filterNot { it.postId == post.postId }
                                                    reloadKey += 1
                                                    toast("已撤回帖子")
                                                }

                                                is ApiResult.Failure -> toast(res.error.describe())
                                            }
                                        } finally {
                                            deletingPostIds = deletingPostIds - post.postId
                                        }
                                    }
                                },
                            )
                        }

                        if (postsLoading || nextCursor != null || (postsError != null && posts.isNotEmpty())) {
                            item(key = "user-posts-more") {
                                Box(
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    when {
                                        postsLoading -> Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        ) {
                                            CircularProgressIndicator(
                                                modifier = Modifier.height(18.dp).width(18.dp),
                                                strokeWidth = 2.dp,
                                            )
                                            Text("加载中…", style = MaterialTheme.typography.bodySmall)
                                        }

                                        postsError != null -> OutlinedButton(
                                            onClick = {
                                                if (nextCursor != null) loadMorePosts() else reloadAuthorPosts()
                                            },
                                        ) {
                                            Text("加载失败，点击重试")
                                        }

                                        else -> OutlinedButton(onClick = { loadMorePosts() }) {
                                            Text("加载更多帖子")
                                        }
                                    }
                                }
                            }
                        }
                    }

                    if (showEditPublicProfile) {
                        PublicProfileEditDialog(
                            initial = PublicProfile(
                                nickname = page.author.nickname.takeIf { it != "校园同学" },
                                avatarKey = page.author.avatarKey,
                            ),
                            onDismiss = { showEditPublicProfile = false },
                            onSaved = {
                                showEditPublicProfile = false
                                reloadKey += 1
                                toast("公开资料已保存")
                            },
                        )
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
                            toast("举报已提交")
                        }

                        is ApiResult.Failure -> reportError = res.error.describe()
                    }
                    reportBusy = false
                }
            },
        )
    }
}

@Composable
private fun StatBlock(label: String, count: Int) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(
            text = count.toString(),
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.onSurface,
        )
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

private sealed interface UserPageUiState {
    data object Loading : UserPageUiState
    data class Content(val page: CommunityUserPage) : UserPageUiState
    data class Failed(val error: ApiError) : UserPageUiState
}
