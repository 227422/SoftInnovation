package campus.app.feature.community

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.data.CommunityDraftStore
import campus.app.core.data.PostComposerDraft
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.CommunityTopics
import campus.app.core.model.PostType
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox
import kotlinx.coroutines.launch

/**
 * 发帖与编辑帖子页面：
 * - 支持正文（1–2000 码点）、1–3 个话题标签、可选求助/解惑；
 * - 支持从通知详情页自动带入关联通知（noticeId / noticeTitle / contestId）；
 * - 遇 422 profile_incomplete 时保留输入并引导前往完善学籍资料。
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun PostComposerScreen(
    editPostId: String? = null,
    linkedNoticeId: String? = null,
    linkedNoticeTitle: String? = null,
    linkedContestId: String? = null,
    initialTopicTag: String? = null,
    onBack: () -> Unit,
    onFixProfile: () -> Unit,
    onSaved: (String) -> Unit,
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val activeUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val scope = rememberCoroutineScope()
    val isEdit = editPostId != null
    val draftScope = remember(editPostId, linkedNoticeId, linkedContestId) {
        CommunityDraftStore.postScopeKey(editPostId, linkedNoticeId, linkedContestId)
    }

    var loading by remember(draftScope) { mutableStateOf(isEdit || sessionState is SessionState.Loading) }
    var draftLoadedForUser by remember(draftScope) { mutableStateOf<String?>(null) }
    var editReady by remember(draftScope) { mutableStateOf(!isEdit) }
    var expectedVersion by remember(draftScope) { mutableLongStateOf(1L) }
    var bodyText by remember(draftScope) { mutableStateOf("") }
    var selectedTags by remember(draftScope, initialTopicTag) {
        mutableStateOf(
            if (!isEdit && initialTopicTag != null && CommunityTopics.isValid(initialTopicTag)) {
                listOf(initialTopicTag)
            } else {
                emptyList()
            },
        )
    }
    var selectedType by remember(draftScope) { mutableStateOf<PostType?>(null) }
    var busy by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var needProfileFix by remember { mutableStateOf(false) }
    var pendingIdempotencyKey by remember(draftScope) { mutableStateOf<String?>(null) }

    fun persistDraft(
        body: String = bodyText,
        tags: List<String> = selectedTags,
        type: PostType? = selectedType,
        version: Long = expectedVersion,
        key: String? = pendingIdempotencyKey,
    ) {
        val uid = activeUserId ?: container.currentUserId()
        container.communityDrafts.savePostDraft(
            userId = uid,
            scopeKey = draftScope,
            draft = PostComposerDraft(
                body = body,
                topicTags = tags,
                postType = type,
                expectedVersion = version,
                idempotencyKey = key,
            ),
        )
    }

    val sessionLoadKey = when (val s = sessionState) {
        SessionState.Loading -> "loading"
        SessionState.LoggedOut -> "logged_out"
        is SessionState.Failed -> "failed:${s.message}"
        is SessionState.LoggedIn -> "logged_in:${s.session.userId}"
    }

    LaunchedEffect(container, draftScope, sessionLoadKey) {
        if (sessionState is SessionState.Loading) {
            loading = true
            return@LaunchedEffect
        }
        if (activeUserId != null && draftLoadedForUser == activeUserId) {
            loading = false
            return@LaunchedEffect
        }

        val savedDraft = container.communityDrafts.getPostDraft(activeUserId, draftScope)
        if (savedDraft != null) {
            bodyText = savedDraft.body
            selectedTags = savedDraft.topicTags
            selectedType = savedDraft.postType
            expectedVersion = savedDraft.expectedVersion
            pendingIdempotencyKey = savedDraft.idempotencyKey
            draftLoadedForUser = activeUserId
            editReady = true
            errorMessage = null
            loading = false
            return@LaunchedEffect
        }

        if (editPostId == null) {
            draftLoadedForUser = activeUserId
            editReady = true
            loading = false
            return@LaunchedEffect
        }

        loading = true
        when (val res = container.community.postDetail(editPostId)) {
            is ApiResult.Success -> {
                bodyText = res.value.body
                selectedTags = res.value.topicTags
                selectedType = res.value.postType
                expectedVersion = res.value.version
                draftLoadedForUser = activeUserId
                editReady = true
                errorMessage = null
            }

            is ApiResult.Failure -> {
                editReady = false
                errorMessage = res.error.describe()
            }
        }
        loading = false
    }

    val bodyValidation = CommunityTextRules.validateLength(
        bodyText,
        min = 1,
        max = CommunityTextRules.POST_BODY_MAX,
    )
    val canSubmit = !loading && editReady && !busy && bodyValidation.valid && selectedTags.size in 1..3

    fun submit() {
        if (!canSubmit) return
        busy = true
        errorMessage = null
        needProfileFix = false
        val key = if (editPostId == null) {
            val k = pendingIdempotencyKey
                ?: container.community.newIdempotencyKey().also { pendingIdempotencyKey = it }
            persistDraft(key = k)
            k
        } else {
            persistDraft()
            null
        }
        scope.launch {
            val result = if (editPostId != null) {
                container.community.updatePost(
                    postId = editPostId,
                    expectedVersion = expectedVersion,
                    body = bodyValidation.cleaned,
                    bodySpecified = true,
                    topicTags = selectedTags,
                    topicTagsSpecified = true,
                    postType = selectedType,
                    postTypeSpecified = true,
                )
            } else {
                container.community.createPost(
                    body = bodyValidation.cleaned,
                    topicTags = selectedTags,
                    postType = selectedType,
                    noticeId = linkedNoticeId,
                    contestId = linkedContestId,
                    idempotencyKey = key!!,
                )
            }
            busy = false
            when (result) {
                is ApiResult.Success -> {
                    pendingIdempotencyKey = null
                    container.communityDrafts.clearPostDraft(activeUserId ?: container.currentUserId(), draftScope)
                    onSaved(result.value.postId)
                }

                is ApiResult.Failure -> {
                    when (result.error) {
                        ApiError.ProfileIncomplete -> {
                            needProfileFix = true
                            persistDraft()
                            errorMessage = "发帖前请先完善学校、学院、专业和年级资料"
                        }

                        ApiError.VersionConflict -> {
                            errorMessage = "帖子已在其他设备更新，请返回重新打开后再编辑"
                        }

                        ApiError.KeyPayloadConflict -> {
                            pendingIdempotencyKey = null
                            persistDraft(key = null)
                            errorMessage = result.error.describe()
                        }

                        else -> {
                            if (!result.error.isRetryable) {
                                pendingIdempotencyKey = null
                                persistDraft(key = null)
                            }
                            errorMessage = result.error.describe()
                        }
                    }
                }
            }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(if (isEdit) "编辑帖子" else "发布帖子") },
                navigationIcon = {
                    TextButton(
                        onClick = {
                            container.communityDrafts.clearPostDraft(
                                activeUserId ?: container.currentUserId(),
                                draftScope,
                            )
                            onBack()
                        },
                        enabled = !busy,
                    ) { Text("取消") }
                },
                actions = {
                    TextButton(onClick = { submit() }, enabled = canSubmit) {
                        Text(
                            text = when {
                                busy -> "提交中…"
                                isEdit -> "保存"
                                else -> "发布"
                            },
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                },
            )
        },
    ) { padding ->
        if (loading) {
            Box(modifier = Modifier.padding(padding).fillMaxSize()) {
                LoadingBox("正在读取原帖…")
            }
            return@Scaffold
        }

        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (!isEdit && !linkedNoticeTitle.isNullOrBlank()) {
                LinkedAssociationChip(
                    noticeId = linkedNoticeId,
                    noticeTitle = linkedNoticeTitle,
                    contestName = null,
                    onOpenNotice = null,
                )
            }

            errorMessage?.let { msg ->
                OutlinedCard(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(10.dp),
                    colors = CardDefaults.outlinedCardColors(
                        containerColor = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.35f),
                    ),
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            text = msg,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                        if (needProfileFix) {
                            Button(
                                onClick = {
                                    persistDraft()
                                    onFixProfile()
                                },
                            ) {
                                Text("去完善学籍资料")
                            }
                        }
                    }
                }
            }

            OutlinedTextField(
                value = bodyText,
                onValueChange = {
                    bodyText = it
                    errorMessage = null
                    pendingIdempotencyKey = null
                    persistDraft(body = it, key = null)
                },
                label = { Text("说说你的问题、避坑经验或找队友需求…") },
                minLines = 6,
                maxLines = 14,
                enabled = !busy,
                modifier = Modifier.fillMaxWidth(),
            )
            Text(
                text = "${bodyValidation.codePoints} / ${CommunityTextRules.POST_BODY_MAX} 字符",
                style = MaterialTheme.typography.labelSmall,
                color = if (bodyValidation.codePoints > CommunityTextRules.POST_BODY_MAX) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )

            // 帖型（可选）
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = "帖子类型（可选，最多选一种）",
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.Medium,
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(
                        selected = selectedType == null,
                        onClick = {
                            selectedType = null
                            pendingIdempotencyKey = null
                            persistDraft(type = null, key = null)
                        },
                        label = { Text("普通讨论") },
                    )
                    PostType.entries.forEach { pt ->
                        FilterChip(
                            selected = selectedType == pt,
                            onClick = {
                                selectedType = pt
                                pendingIdempotencyKey = null
                                persistDraft(type = pt, key = null)
                            },
                            label = { Text(pt.label) },
                        )
                    }
                }
            }

            // 话题标签（必选 1–3 个）
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = "选择话题（必选 1–3 个，已选 ${selectedTags.size} / 3）",
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.Medium,
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    CommunityTopics.all.forEach { topic ->
                        val chosen = topic.id in selectedTags
                        FilterChip(
                            selected = chosen,
                            onClick = {
                                if (chosen) {
                                    val updated = selectedTags.filterNot { it == topic.id }
                                    selectedTags = updated
                                    pendingIdempotencyKey = null
                                    persistDraft(tags = updated, key = null)
                                } else if (selectedTags.size < 3) {
                                    val updated = selectedTags + topic.id
                                    selectedTags = updated
                                    pendingIdempotencyKey = null
                                    persistDraft(tags = updated, key = null)
                                } else {
                                    errorMessage = "最多选择 3 个话题标签"
                                }
                            },
                            label = { Text(topic.label) },
                        )
                    }
                }
            }

            Spacer(Modifier.height(12.dp))
        }
    }
}
