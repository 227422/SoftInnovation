package campus.app.feature.community

import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import campus.app.core.LocalAppContainer
import campus.app.core.data.CommentComposerDraft
import campus.app.core.data.CommentReplyTarget
import campus.app.core.model.CommunityComment
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.CommunityTopics
import campus.app.core.model.PostType
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.AppCard
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.feature.common.NoticePill
import campus.app.navigation.RequestGate
import campus.app.ui.theme.LocalZhiYaoColors
import kotlinx.coroutines.launch

/**
 * 帖子详情与分页评论页：
 * - 完整展示正文（支持长按复制）、关联通知直达条、点赞/收藏/举报/编辑/撤回；
 * - 评论按每页 10 条分页加载（不一次拉全量），支持单层「回复 某某」与删评；
 * - 发评论遇 422 profile_incomplete 时提示并引导完善学籍。
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun PostDetailScreen(
    postId: String,
    onBack: () -> Unit,
    onOpenAuthor: (String) -> Unit,
    onOpenNotice: (String) -> Unit,
    onEditPost: (String) -> Unit,
    onFixProfile: () -> Unit,
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val currentUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val currentPostId by rememberUpdatedState(postId)
    val scope = rememberCoroutineScope()
    val gate = remember { RequestGate() }
    val commentsGate = remember { RequestGate() }
    val snackbar = remember { SnackbarHostState() }

    var reloadKey by remember(postId) { mutableIntStateOf(0) }
    var postState by remember(postId) { mutableStateOf<PostDetailUiState>(PostDetailUiState.Loading) }
    var comments by remember(postId) { mutableStateOf<List<CommunityComment>>(emptyList()) }
    var localNewComments by remember(postId) { mutableStateOf<List<CommunityComment>>(emptyList()) }
    var deletedCommentIds by remember(postId) { mutableStateOf(emptySet<String>()) }
    var nextCommentCursor by remember(postId) { mutableStateOf<String?>(null) }
    var commentsLoading by remember(postId) { mutableStateOf(false) }
    var commentsError by remember(postId) { mutableStateOf<String?>(null) }
    var countSyncState by remember(postId) { mutableStateOf(CommentCountSyncState()) }

    var likeBusy by remember(postId) { mutableStateOf(false) }
    var bookmarkBusy by remember(postId) { mutableStateOf(false) }
    var deletingPost by remember(postId) { mutableStateOf(false) }
    var deletingCommentIds by remember(postId) { mutableStateOf(emptySet<String>()) }

    var commentDraft by remember(postId) { mutableStateOf("") }
    var replyTarget by remember(postId) { mutableStateOf<CommentReplyTarget?>(null) }
    var sendingComment by remember(postId) { mutableStateOf(false) }
    var commentKey by remember(postId) { mutableStateOf<String?>(null) }
    var needProfileFix by remember(postId) { mutableStateOf(false) }
    var draftRestoredForUser by remember(postId) { mutableStateOf<String?>(null) }

    var reportTarget by remember { mutableStateOf<Pair<String, String>?>(null) } // targetType to targetId
    var reportLabel by remember { mutableStateOf("帖子") }
    var reportBusy by remember { mutableStateOf(false) }
    var reportError by remember { mutableStateOf<String?>(null) }

    fun toast(msg: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(msg, duration = SnackbarDuration.Short)
        }
    }

    fun persistCommentDraft(
        body: String = commentDraft,
        reply: CommentReplyTarget? = replyTarget,
        key: String? = commentKey,
    ) {
        container.communityDrafts.saveCommentDraft(
            userId = currentUserId ?: container.currentUserId(),
            postId = postId,
            draft = CommentComposerDraft(
                body = body,
                replyTarget = reply,
                idempotencyKey = key,
            ),
        )
    }

    fun launchCommentCountCalibration(targetPostId: String, epoch: Int) {
        scope.launch {
            val fresh = container.community.postDetail(targetPostId)
            if (currentPostId != targetPostId) return@launch
            val (nextSync, accepted) = countSyncState.onCalibrationCompleted(epoch)
            countSyncState = nextSync
            if (accepted && fresh is ApiResult.Success) {
                val latest = (postState as? PostDetailUiState.Content)?.post
                PostDetailStateLogic.calibrateCommentCount(latest, fresh.value)?.let {
                    postState = PostDetailUiState.Content(it)
                }
            }
        }
    }

    fun reloadComments() {
        val targetPostId = postId
        val pageToken = gate.current()
        val cToken = commentsGate.next()
        comments = emptyList()
        nextCommentCursor = null
        commentsError = null
        commentsLoading = true
        scope.launch {
            val cmtRes = container.community.comments(postId = targetPostId, cursor = null, limit = 10)
            if (currentPostId != targetPostId || !gate.isCurrent(pageToken) || !commentsGate.isCurrent(cToken)) {
                return@launch
            }
            when (cmtRes) {
                is ApiResult.Success -> {
                    val loaded = cmtRes.value.items
                    val loadedIds = loaded.map { it.commentId }.toSet()
                    comments = loaded
                    localNewComments = localNewComments.filterNot { it.commentId in loadedIds }
                    nextCommentCursor = cmtRes.value.nextCursor
                    commentsError = null
                }

                is ApiResult.Failure -> commentsError = cmtRes.error.describe()
            }
            commentsLoading = false
        }
    }

    val sessionLoadKey = when (val s = sessionState) {
        SessionState.Loading -> "loading"
        SessionState.LoggedOut -> "logged_out"
        is SessionState.Failed -> "failed:${s.message}"
        is SessionState.LoggedIn -> "logged_in:${s.session.userId}"
    }

    LaunchedEffect(container, postId, sessionLoadKey) {
        val uid = currentUserId ?: return@LaunchedEffect
        if (draftRestoredForUser == uid) return@LaunchedEffect
        val saved = container.communityDrafts.getCommentDraft(uid, postId)
        if (saved != null && commentDraft.isEmpty() && replyTarget == null) {
            commentDraft = saved.body
            replyTarget = saved.replyTarget
            commentKey = saved.idempotencyKey
        }
        draftRestoredForUser = uid
    }

    LaunchedEffect(container, postId, reloadKey) {
        val token = gate.next()
        val cToken = commentsGate.next()
        postState = PostDetailUiState.Loading
        comments = emptyList()
        localNewComments = emptyList()
        deletedCommentIds = emptySet()
        countSyncState = CommentCountSyncState()
        nextCommentCursor = null
        commentsLoading = false
        commentsError = null
        val detailRes = container.community.postDetail(postId)
        if (!gate.isCurrent(token)) return@LaunchedEffect
        when (detailRes) {
            is ApiResult.Success -> {
                postState = PostDetailUiState.Content(detailRes.value)
                commentsLoading = true
                val cmtRes = container.community.comments(postId = postId, cursor = null, limit = 10)
                if (!gate.isCurrent(token) || !commentsGate.isCurrent(cToken)) return@LaunchedEffect
                when (cmtRes) {
                    is ApiResult.Success -> {
                        val loaded = cmtRes.value.items
                        val loadedIds = loaded.map { it.commentId }.toSet()
                        comments = loaded
                        localNewComments = localNewComments.filterNot { it.commentId in loadedIds }
                        nextCommentCursor = cmtRes.value.nextCursor
                        commentsError = null
                    }

                    is ApiResult.Failure -> commentsError = cmtRes.error.describe()
                }
                commentsLoading = false
            }

            is ApiResult.Failure -> postState = PostDetailUiState.Failed(detailRes.error)
        }
    }

    fun loadMoreComments() {
        val cursor = nextCommentCursor ?: return
        if (commentsLoading) return
        val targetPostId = postId
        val pageToken = gate.current()
        val cToken = commentsGate.current()
        commentsLoading = true
        commentsError = null
        scope.launch {
            val res = container.community.comments(postId = targetPostId, cursor = cursor, limit = 10)
            if (currentPostId != targetPostId || !gate.isCurrent(pageToken) || !commentsGate.isCurrent(cToken)) {
                return@launch
            }
            when (res) {
                is ApiResult.Success -> {
                    val existing = comments.map { it.commentId }.toSet()
                    val merged = comments + res.value.items.filterNot { it.commentId in existing }
                    val mergedIds = merged.map { it.commentId }.toSet()
                    comments = merged
                    localNewComments = localNewComments.filterNot { it.commentId in mergedIds }
                    nextCommentCursor = res.value.nextCursor
                    commentsLoading = false
                }

                is ApiResult.Failure -> {
                    if (res.error.requiresPageReset) {
                        nextCommentCursor = null
                        commentsError = null
                        commentsLoading = false
                        toast(res.error.describe())
                        reloadComments()
                    } else {
                        commentsError = res.error.describe()
                        commentsLoading = false
                    }
                }
            }
        }
    }

    fun sendComment() {
        val check = CommunityTextRules.validateLength(commentDraft, 1, CommunityTextRules.COMMENT_BODY_MAX)
        if (!check.valid || sendingComment) return
        val targetPostId = postId
        val replyToId = replyTarget?.commentId
        val reusedKey = commentKey != null
        sendingComment = true
        needProfileFix = false
        countSyncState = countSyncState.onWriteStarted()
        val key = commentKey ?: container.community.newIdempotencyKey().also { commentKey = it }
        persistCommentDraft(key = key)
        scope.launch {
            var needsCalibration = false
            try {
                val res = container.community.createComment(
                    postId = targetPostId,
                    body = check.cleaned,
                    replyToCommentId = replyToId,
                    idempotencyKey = key,
                )
                if (currentPostId != targetPostId) return@launch
                when (res) {
                    is ApiResult.Success -> {
                        commentKey = null
                        commentDraft = ""
                        replyTarget = null
                        container.communityDrafts.clearCommentDraft(
                            currentUserId ?: container.currentUserId(),
                            targetPostId,
                        )
                        val current = (postState as? PostDetailUiState.Content)?.post
                        val outcome = PostDetailStateLogic.onCommentCreated(
                            currentPost = current,
                            pagedComments = comments,
                            localNewComments = localNewComments,
                            deletedCommentIds = deletedCommentIds,
                            created = res.value,
                            reusedIdempotencyKey = reusedKey,
                        )
                        localNewComments = outcome.localNewComments
                        outcome.updatedPost?.let { postState = PostDetailUiState.Content(it) }
                        needsCalibration = outcome.needsServerCountCalibration
                        toast("评论已发布")
                    }

                    is ApiResult.Failure -> {
                        if (res.error == ApiError.ProfileIncomplete) {
                            needProfileFix = true
                            persistCommentDraft()
                            toast("评论前请先完善学校、学院、专业和年级资料")
                        } else {
                            if (!res.error.isRetryable) {
                                commentKey = null
                                persistCommentDraft(key = null)
                            }
                            toast(res.error.describe())
                        }
                    }
                }
            } finally {
                if (currentPostId == targetPostId) {
                    sendingComment = false
                    val (nextSync, calibEpoch) = countSyncState.onWriteFinished(needsCalibration)
                    countSyncState = nextSync
                    if (calibEpoch != null) {
                        launchCommentCountCalibration(targetPostId, calibEpoch)
                    }
                }
            }
        }
    }

    fun deleteComment(comment: CommunityComment) {
        if (comment.commentId in deletingCommentIds || comment.commentId in deletedCommentIds) return
        val targetPostId = postId
        deletingCommentIds = deletingCommentIds + comment.commentId
        countSyncState = countSyncState.onWriteStarted()
        scope.launch {
            try {
                when (val res = container.community.deleteComment(comment.commentId)) {
                    is ApiResult.Success -> {
                        if (currentPostId != targetPostId) return@launch
                        val current = (postState as? PostDetailUiState.Content)?.post
                        val (nextDeleted, nextPost) = PostDetailStateLogic.onCommentDeleted(
                            currentPost = current,
                            postId = targetPostId,
                            commentId = comment.commentId,
                            deletedCommentIds = deletedCommentIds,
                        )
                        deletedCommentIds = nextDeleted
                        comments = comments.filterNot { it.commentId == comment.commentId }
                        localNewComments = localNewComments.filterNot { it.commentId == comment.commentId }
                        if (replyTarget?.commentId == comment.commentId) {
                            replyTarget = null
                            commentKey = null
                            persistCommentDraft(reply = null, key = null)
                        }
                        nextPost?.let { postState = PostDetailUiState.Content(it) }
                        toast("已删除评论")
                    }

                    is ApiResult.Failure -> if (currentPostId == targetPostId) toast(res.error.describe())
                }
            } finally {
                if (currentPostId == targetPostId) {
                    deletingCommentIds = deletingCommentIds - comment.commentId
                    val (nextSync, calibEpoch) = countSyncState.onWriteFinished(needsCalibration = false)
                    countSyncState = nextSync
                    if (calibEpoch != null) {
                        launchCommentCountCalibration(targetPostId, calibEpoch)
                    }
                }
            }
        }
    }

    val displayedComments = PostDetailStateLogic.displayedComments(
        pagedComments = comments,
        localNewComments = localNewComments,
        deletedCommentIds = deletedCommentIds,
    )

    val loadedPost = (postState as? PostDetailUiState.Content)?.post
    val isSelfPost = loadedPost != null && currentUserId != null && loadedPost.author.authorId == currentUserId
    val semantic = LocalZhiYaoColors.current

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text("帖子详情") },
                navigationIcon = { TextButton(onClick = onBack) { Text("返回") } },
                actions = {
                    if (loadedPost != null) {
                        if (isSelfPost) {
                            TextButton(onClick = { onEditPost(loadedPost.postId) }) { Text("编辑") }
                            TextButton(
                                enabled = !deletingPost,
                                onClick = {
                                    if (deletingPost) return@TextButton
                                    deletingPost = true
                                    scope.launch {
                                        when (val res = container.community.deletePost(loadedPost.postId)) {
                                            is ApiResult.Success -> {
                                                container.communityDrafts.clearCommentDraft(
                                                    currentUserId ?: container.currentUserId(),
                                                    postId,
                                                )
                                                onBack()
                                            }

                                            is ApiResult.Failure -> {
                                                deletingPost = false
                                                toast(res.error.describe())
                                            }
                                        }
                                    }
                                },
                            ) { Text(if (deletingPost) "撤回中…" else "撤回", color = MaterialTheme.colorScheme.error) }
                        } else {
                            TextButton(
                                onClick = {
                                    reportTarget = "post" to loadedPost.postId
                                    reportLabel = "帖子"
                                    reportError = null
                                },
                            ) { Text("举报") }
                        }
                    }
                },
            )
        },
        bottomBar = {
            if (loadedPost != null) {
                Surface(color = MaterialTheme.colorScheme.surface, tonalElevation = 2.dp) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 12.dp, vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        if (needProfileFix) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    text = "完善学籍资料后即可发表评论",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.error,
                                )
                                TextButton(
                                    onClick = {
                                        persistCommentDraft()
                                        onFixProfile()
                                    },
                                ) { Text("去完善") }
                            }
                        }
                        replyTarget?.let { target ->
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    text = "回复 ${target.authorNickname}：${target.bodyPreview}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.weight(1f),
                                )
                                TextButton(
                                    onClick = {
                                        replyTarget = null
                                        commentKey = null
                                        persistCommentDraft(reply = null, key = null)
                                    },
                                ) { Text("取消") }
                            }
                        }
                        val check = CommunityTextRules.validateLength(
                            commentDraft,
                            1,
                            CommunityTextRules.COMMENT_BODY_MAX,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            OutlinedTextField(
                                value = commentDraft,
                                onValueChange = {
                                    commentDraft = it
                                    commentKey = null
                                    persistCommentDraft(body = it, key = null)
                                },
                                placeholder = {
                                    Text(
                                        if (replyTarget != null) {
                                            "回复 ${replyTarget!!.authorNickname}…"
                                        } else {
                                            "写一条评论（最多 500 字）…"
                                        },
                                    )
                                },
                                singleLine = true,
                                enabled = !sendingComment,
                                modifier = Modifier.weight(1f),
                            )
                            Button(
                                onClick = { sendComment() },
                                enabled = check.valid && !sendingComment,
                                shape = RoundedCornerShape(10.dp),
                            ) {
                                Text(if (sendingComment) "发送中" else "发送")
                            }
                        }
                    }
                }
            }
        },
    ) { padding ->
        Box(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background),
        ) {
            when (val current = postState) {
                PostDetailUiState.Loading -> LoadingBox()

                is PostDetailUiState.Failed -> MessageBox(
                    title = if (current.error == ApiError.CommunityNotFound) "这篇帖子已不可见" else "加载失败",
                    detail = current.error.describe(),
                    actionText = if (current.error == ApiError.CommunityNotFound) "返回" else "重试",
                    onAction = {
                        if (current.error == ApiError.CommunityNotFound) onBack() else reloadKey += 1
                    },
                )

                is PostDetailUiState.Content -> {
                    val post = current.post
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(12.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        item(key = "post-header") {
                            AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 16.dp) {
                                AuthorHeaderRow(
                                    author = post.author,
                                    createdAt = post.createdAt,
                                    onAuthorClick = { onOpenAuthor(post.author.authorId) },
                                )
                                Spacer(Modifier.height(10.dp))

                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp),
                                ) {
                                    post.postType?.let { type ->
                                        val isAnswer = type == PostType.ANSWER
                                        NoticePill(
                                            text = type.label,
                                            containerColor = if (isAnswer) {
                                                MaterialTheme.colorScheme.primary
                                            } else {
                                                semantic.warningAccent.copy(alpha = 0.16f)
                                            },
                                            contentColor = if (isAnswer) {
                                                MaterialTheme.colorScheme.onPrimary
                                            } else {
                                                semantic.warningAccent
                                            },
                                            bold = true,
                                        )
                                    }
                                    post.topicTags.forEach { tag ->
                                        NoticePill(
                                            text = "#${CommunityTopics.labelOf(tag)}",
                                            containerColor = MaterialTheme.colorScheme.surfaceVariant,
                                            contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }

                                Spacer(Modifier.height(12.dp))
                                SelectionContainer {
                                    Text(
                                        text = post.body,
                                        style = MaterialTheme.typography.bodyLarge,
                                        lineHeight = 25.sp,
                                        color = MaterialTheme.colorScheme.onSurface,
                                    )
                                }

                                if (!post.noticeTitle.isNullOrBlank() || !post.contestName.isNullOrBlank()) {
                                    Spacer(Modifier.height(12.dp))
                                    LinkedAssociationChip(
                                        noticeId = post.noticeId,
                                        noticeTitle = post.noticeTitle,
                                        contestName = post.contestName,
                                        onOpenNotice = onOpenNotice,
                                    )
                                }

                                Spacer(Modifier.height(14.dp))
                                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                                Spacer(Modifier.height(10.dp))

                                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                    ActionCountChip(
                                        text = if (post.liked) "已赞 ${post.likeCount}" else "赞 ${post.likeCount}",
                                        active = post.liked,
                                        enabled = !likeBusy,
                                        onClick = {
                                            if (likeBusy) return@ActionCountChip
                                            val targetLiked = !post.liked
                                            val targetPostId = post.postId
                                            likeBusy = true
                                            scope.launch {
                                                try {
                                                    when (val res = container.community.setLike(targetPostId, targetLiked)) {
                                                        is ApiResult.Success -> {
                                                            if (currentPostId == targetPostId) {
                                                                val latest = (postState as? PostDetailUiState.Content)?.post
                                                                PostDetailStateLogic.mergeLike(latest, res.value)?.let {
                                                                    postState = PostDetailUiState.Content(it)
                                                                }
                                                            }
                                                        }

                                                        is ApiResult.Failure -> if (currentPostId == targetPostId) {
                                                            toast(res.error.describe())
                                                        }
                                                    }
                                                } finally {
                                                    if (currentPostId == targetPostId) likeBusy = false
                                                }
                                            }
                                        },
                                    )
                                    ActionCountChip(
                                        text = if (post.bookmarked) "★ 已收藏 ${post.bookmarkCount}" else "☆ 收藏 ${post.bookmarkCount}",
                                        active = post.bookmarked,
                                        enabled = !bookmarkBusy,
                                        onClick = {
                                            if (bookmarkBusy) return@ActionCountChip
                                            val targetBookmarked = !post.bookmarked
                                            val targetPostId = post.postId
                                            bookmarkBusy = true
                                            scope.launch {
                                                try {
                                                    when (val res = container.community.setBookmark(targetPostId, targetBookmarked)) {
                                                        is ApiResult.Success -> {
                                                            if (currentPostId == targetPostId) {
                                                                val latest = (postState as? PostDetailUiState.Content)?.post
                                                                PostDetailStateLogic.mergeBookmark(latest, res.value)?.let {
                                                                    postState = PostDetailUiState.Content(it)
                                                                }
                                                                toast(if (res.value.bookmarked) "已收藏" else "已取消收藏")
                                                            }
                                                        }

                                                        is ApiResult.Failure -> if (currentPostId == targetPostId) {
                                                            toast(res.error.describe())
                                                        }
                                                    }
                                                } finally {
                                                    if (currentPostId == targetPostId) bookmarkBusy = false
                                                }
                                            }
                                        },
                                    )
                                }
                            }
                        }

                        item(key = "comments-title") {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 4.dp, vertical = 2.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    text = "全部评论（${post.commentCount}）",
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.SemiBold,
                                )
                                Text(
                                    text = "每次加载 10 条",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }

                        if (displayedComments.isEmpty() && !commentsLoading && commentsError == null) {
                            item(key = "comments-empty") {
                                AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 16.dp) {
                                    Text(
                                        text = "还没有评论，来发表第一条讨论吧",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }

                        items(displayedComments, key = { it.commentId }) { cmt ->
                            val isSelfComment = currentUserId != null && cmt.author.authorId == currentUserId
                            val isDeleting = cmt.commentId in deletingCommentIds
                            AppCard(modifier = Modifier.fillMaxWidth(), innerPadding = 12.dp) {
                                AuthorHeaderRow(
                                    author = cmt.author,
                                    createdAt = cmt.createdAt,
                                    onAuthorClick = { onOpenAuthor(cmt.author.authorId) },
                                )
                                Spacer(Modifier.height(6.dp))
                                if (!cmt.replyToNickname.isNullOrBlank()) {
                                    Text(
                                        text = "回复 ${cmt.replyToNickname}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                    Spacer(Modifier.height(2.dp))
                                }
                                SelectionContainer {
                                    Text(
                                        text = cmt.body,
                                        style = MaterialTheme.typography.bodyMedium,
                                        lineHeight = 22.sp,
                                        color = MaterialTheme.colorScheme.onSurface,
                                    )
                                }
                                Spacer(Modifier.height(6.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    TextButton(
                                        onClick = {
                                            val nextReply = CommentReplyTarget(
                                                commentId = cmt.commentId,
                                                authorNickname = cmt.author.nickname,
                                                bodyPreview = cmt.body.take(24),
                                            )
                                            replyTarget = nextReply
                                            commentKey = null
                                            persistCommentDraft(reply = nextReply, key = null)
                                        },
                                    ) {
                                        Text("回复", style = MaterialTheme.typography.labelSmall)
                                    }
                                    if (isSelfComment) {
                                        TextButton(
                                            enabled = !isDeleting,
                                            onClick = { deleteComment(cmt) },
                                        ) {
                                            Text(
                                                if (isDeleting) "删除中…" else "删除",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.error,
                                            )
                                        }
                                    } else {
                                        TextButton(
                                            onClick = {
                                                reportTarget = "comment" to cmt.commentId
                                                reportLabel = "评论"
                                                reportError = null
                                            },
                                        ) {
                                            Text("举报", style = MaterialTheme.typography.labelSmall)
                                        }
                                    }
                                }
                            }
                        }

                        item(key = "comments-footer") {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 8.dp),
                                contentAlignment = Alignment.Center,
                            ) {
                                when {
                                    commentsLoading -> Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        CircularProgressIndicator(
                                            modifier = Modifier.height(18.dp).width(18.dp),
                                            strokeWidth = 2.dp,
                                        )
                                        Text(
                                            "加载评论中…",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }

                                    commentsError != null -> OutlinedButton(
                                        onClick = {
                                            if (nextCommentCursor != null) loadMoreComments() else reloadComments()
                                        },
                                    ) { Text("评论加载失败，点击重试") }

                                    nextCommentCursor != null -> OutlinedButton(onClick = { loadMoreComments() }) {
                                        val remaining = (post.commentCount - displayedComments.size).coerceAtLeast(1)
                                        Text("展开更多评论（剩余约 $remaining 条）")
                                    }

                                    displayedComments.isNotEmpty() -> Text(
                                        text = "已显示全部评论",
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

    reportTarget?.let { (targetType, targetId) ->
        ReportDialog(
            targetLabel = reportLabel,
            busy = reportBusy,
            error = reportError,
            onDismiss = { reportTarget = null },
            onSubmit = { reason ->
                reportBusy = true
                reportError = null
                scope.launch {
                    when (val res = container.community.report(targetType, targetId, reason)) {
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

private sealed interface PostDetailUiState {
    data object Loading : PostDetailUiState
    data class Content(val post: CommunityPost) : PostDetailUiState
    data class Failed(val error: ApiError) : PostDetailUiState
}
