package campus.app.feature.detail

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.DisableSelection
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import campus.app.core.LocalAppContainer
import campus.app.core.data.DetailResult
import campus.app.core.model.AccessReason
import campus.app.core.model.AttachmentInfo
import campus.app.core.model.AttachmentStatus
import campus.app.core.model.Category
import campus.app.core.model.FollowState
import campus.app.core.model.NoticeDetail
import campus.app.core.model.NoticeItem
import campus.app.core.model.OpenState
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.ui.DateDisplay
import campus.app.core.ui.describe
import campus.app.feature.common.CalendarTabIcon
import campus.app.feature.common.ContestBadgePill
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.feature.common.NoticePill
import campus.app.feature.common.OfflineBanner
import campus.app.feature.common.SectionTitle
import campus.app.navigation.RequestGate
import campus.app.ui.theme.LocalZhiYaoColors
import kotlinx.coroutines.launch

/**
 * 新版通知详情页：
 * - 顶部标签（分类 / 本院角标 / 契合偏好 / 更新中）→ 标题 → 来源与发布日期 → 截止时间与日历占位入口 →
 *   access_reason 补充说明（即使正文非空也展示）→ 正文 → 官方原文 → 公开附件（状态独立显示）；
 * - 仅在首次真实打开成功时自动发 PUT /read 标已读；刷新、重组或关注冲突重读均不重复覆盖手动未读；
 * - 底部提供「关注 / 取消关注」与「标为未读 / 标为已读」两个独立操作。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DetailScreen(
    noticeId: String,
    onBack: () -> Unit,
    onOpenDiscussions: ((noticeId: String, title: String, contestId: String?, initialTopic: String?) -> Unit)? = null,
) {
    val container = LocalAppContainer.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val gate = remember { RequestGate() }
    val snackbar = remember { SnackbarHostState() }
    val followFeature = container.notice.followFeature

    var reloadKey by remember(noticeId) { mutableIntStateOf(0) }
    var state by remember(noticeId) { mutableStateOf<DetailUiState>(DetailUiState.Loading) }
    var follow by remember(noticeId) { mutableStateOf<FollowState?>(null) }
    var readState by remember(noticeId) { mutableStateOf<Boolean?>(null) }
    var followBusy by remember(noticeId) { mutableStateOf(false) }
    var readBusy by remember(noticeId) { mutableStateOf(false) }
    var pendingKey by remember(noticeId) { mutableStateOf<String?>(null) }
    // 严格绑定单次真实打开：防止重组、手动刷新或关注冲突重读时再次把手动未读覆写回已读。
    var autoMarkedThisVisit by remember(noticeId) { mutableStateOf(false) }

    fun notifyUser(message: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(
                message = message,
                duration = SnackbarDuration.Short,
            )
        }
    }

    fun markReadAutomatically() {
        autoMarkedThisVisit = true
        readBusy = true
        scope.launch {
            when (val res = container.notice.setRead(noticeId, true)) {
                is ApiResult.Success -> readState = res.value.read
                is ApiResult.Failure -> {
                    // 自动标读失败绝不把已加载的正文覆盖成错误页，仅轻提示。
                    if (!res.error.isSessionExpired) {
                        notifyUser("已读状态同步失败，稍后可手动切换")
                    }
                }
            }
            readBusy = false
        }
    }

    LaunchedEffect(container, noticeId, reloadKey) {
        val token = gate.next()
        state = DetailUiState.Loading
        pendingKey = null
        val result = container.notice.detail(noticeId)
        if (!gate.isCurrent(token)) return@LaunchedEffect
        when (result) {
            is DetailResult.Fresh -> {
                state = DetailUiState.Content(result.detail, offline = false, cachedAt = null)
                follow = result.detail.item.follow
                readState = result.detail.item.read
                if (!autoMarkedThisVisit && !result.detail.item.read) {
                    markReadAutomatically()
                } else {
                    autoMarkedThisVisit = true
                }
            }

            is DetailResult.Cached -> {
                state = DetailUiState.Content(result.detail, offline = true, cachedAt = result.cachedAt)
                follow = result.detail.item.follow
                readState = result.detail.item.read
            }

            is DetailResult.Failed -> state = DetailUiState.Failed(result.error)
        }
    }

    fun toggleRead() {
        if (readBusy) return
        val currentRead = readState ?: (state as? DetailUiState.Content)?.detail?.item?.read ?: false
        val target = !currentRead
        autoMarkedThisVisit = true
        readBusy = true
        scope.launch {
            when (val res = container.notice.setRead(noticeId, target)) {
                is ApiResult.Success -> {
                    readState = res.value.read
                    notifyUser(if (res.value.read) "已标为已读" else "已标为未读")
                }

                is ApiResult.Failure -> {
                    notifyUser("已读状态更新失败：${res.error.describe()}")
                }
            }
            readBusy = false
        }
    }

    fun toggleFollow() {
        if (followBusy) return
        val current = follow ?: (state as? DetailUiState.Content)?.detail?.item?.follow ?: return
        val target = !current.starred
        val key = pendingKey ?: container.notice.newIdempotencyKey().also { pendingKey = it }
        followBusy = true
        scope.launch {
            val result = container.notice.setFollow(
                noticeId = noticeId,
                starred = target,
                expectedVersion = current.version,
                idempotencyKey = key,
            )
            when (result) {
                is ApiResult.Success -> {
                    follow = result.value
                    pendingKey = null
                    notifyUser(if (result.value.starred) "已关注" else "已取消关注")
                }

                is ApiResult.Failure -> {
                    val error = result.error
                    when {
                        error == ApiError.VersionConflict -> {
                            pendingKey = null
                            // 冲突重读仅同步最新状态，不再次触发自动已读。
                            when (val refreshed = container.notice.detail(noticeId)) {
                                is DetailResult.Fresh -> {
                                    state = DetailUiState.Content(refreshed.detail, offline = false, cachedAt = null)
                                    follow = refreshed.detail.item.follow
                                    readState = refreshed.detail.item.read
                                }

                                is DetailResult.Cached -> {
                                    state = DetailUiState.Content(refreshed.detail, offline = true, cachedAt = refreshed.cachedAt)
                                    follow = refreshed.detail.item.follow
                                    readState = refreshed.detail.item.read
                                }

                                is DetailResult.Failed -> Unit
                            }
                            notifyUser("关注状态已在其他设备更新，已重新读取，请确认后再试")
                        }

                        error is ApiError.Validation || error == ApiError.KeyPayloadConflict -> {
                            pendingKey = null
                            notifyUser(error.describe())
                        }

                        error.isNetworkFailure || error is ApiError.ServiceUnavailable -> {
                            notifyUser("结果待核对：请重试（不会重复提交）")
                        }

                        error.isSessionExpired -> notifyUser("登录状态已失效，请重新登录")

                        else -> {
                            pendingKey = null
                            notifyUser(error.describe())
                        }
                    }
                }
            }
            followBusy = false
        }
    }

    val contentState = state as? DetailUiState.Content
    val topOfficialUrl = contentState?.let { officialUrl(it.detail) }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text("通知详情") },
                navigationIcon = { TextButton(onClick = onBack) { Text("返回") } },
                actions = {
                    topOfficialUrl?.let { url ->
                        TextButton(
                            onClick = {
                                runCatching {
                                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                                }
                            },
                        ) {
                            Text("官方原文")
                        }
                    }
                },
            )
        },
        bottomBar = {
            if (contentState != null) {
                DetailActionBar(
                    followAvailable = followFeature.available,
                    starred = (follow ?: contentState.detail.item.follow).starred,
                    followBusy = followBusy,
                    read = readState ?: contentState.detail.item.read,
                    readBusy = readBusy,
                    onToggleFollow = { toggleFollow() },
                    onToggleRead = { toggleRead() },
                )
            }
        },
    ) { padding ->
        Box(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background),
        ) {
            when (val current = state) {
                DetailUiState.Loading -> LoadingBox()

                is DetailUiState.Content -> DetailContent(
                    detail = current.detail,
                    follow = follow ?: current.detail.item.follow,
                    offline = current.offline,
                    cachedAt = current.cachedAt,
                    onCalendarPlaceholderClick = {
                        notifyUser("日历提醒功能即将上线")
                    },
                    onOpenDiscussions = onOpenDiscussions,
                )

                is DetailUiState.Failed -> WhenDetailFailed(
                    error = current.error,
                    onRetry = { reloadKey += 1 },
                    onBack = onBack,
                )
            }
        }
    }
}

@Composable
private fun WhenDetailFailed(
    error: ApiError,
    onRetry: () -> Unit,
    onBack: () -> Unit,
) {
    when {
        error == ApiError.NoticeNotFound -> MessageBox(
            title = "这条通知暂不可用",
            detail = "可能已被撤下、仍在复核中，或不属于你当前的适用范围。",
            actionText = "返回",
            onAction = onBack,
        )

        error is ApiError.ContractPending -> MessageBox(
            title = error.describe(),
            detail = "稍后再试",
            actionText = "返回",
            onAction = onBack,
            actionSecondaryText = "重试",
            onActionSecondary = onRetry,
        )

        error.isSessionExpired -> MessageBox(
            title = "登录状态已失效，请重新登录",
            detail = "网络失败不会导致退出登录",
            actionText = "返回",
            onAction = onBack,
        )

        else -> MessageBox(
            title = error.describe(),
            detail = "请检查网络后重试",
            actionText = "重试",
            onAction = onRetry,
            actionSecondaryText = "返回",
            onActionSecondary = onBack,
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DetailContent(
    detail: NoticeDetail,
    follow: FollowState,
    offline: Boolean,
    cachedAt: String?,
    onCalendarPlaceholderClick: () -> Unit,
    onOpenDiscussions: ((noticeId: String, title: String, contestId: String?, initialTopic: String?) -> Unit)? = null,
) {
    val item: NoticeItem = detail.item.copy(follow = follow)
    val semantic = LocalZhiYaoColors.current
    val deadlineText = DateDisplay.detailDeadline(item.openState, item.closesAt)
    val showCalendarPlaceholder = !item.closesAt.isNullOrBlank() && item.openState != OpenState.CLOSED

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 14.dp),
        ) {
            if (offline) {
                OfflineBanner(cachedAt)
                Spacer(Modifier.height(12.dp))
            }

            // 顶部标签行
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                NoticePill(
                    text = item.category.label,
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                    contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                item.contestBadge?.let { ContestBadgePill(it) }
                if (item.q4Match) {
                    NoticePill(
                        text = "★ 契合偏好",
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                        bold = true,
                    )
                }
                if (item.hasUpdate) {
                    NoticePill(
                        text = "原文更新中（当前展示上一可用版本）",
                        containerColor = MaterialTheme.colorScheme.surfaceVariant,
                        contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            Spacer(Modifier.height(10.dp))

            SelectionContainer {
                Text(
                    text = item.title,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }

            Spacer(Modifier.height(6.dp))

            Text(
                text = "${item.sourceName?.takeIf { it.isNotBlank() } ?: "校园通知"} · 发布于 ${DateDisplay.published(item.publishedAt)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (deadlineText != null || showCalendarPlaceholder) {
                Spacer(Modifier.height(12.dp))
                OutlinedCard(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
                ) {
                    Column(modifier = Modifier.fillMaxWidth().padding(12.dp)) {
                        if (deadlineText != null) {
                            Text(
                                text = deadlineText,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.SemiBold,
                                color = if (item.openState == OpenState.CLOSED) {
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                } else {
                                    semantic.deadlineUrgent
                                },
                            )
                        }
                        if (showCalendarPlaceholder) {
                            Spacer(Modifier.height(8.dp))
                            OutlinedButton(
                                onClick = onCalendarPlaceholderClick,
                                shape = RoundedCornerShape(10.dp),
                            ) {
                                CalendarTabIcon(tint = MaterialTheme.colorScheme.primary, size = 16.dp)
                                Spacer(Modifier.width(6.dp))
                                Text("加入手机日历提醒（即将上线）", style = MaterialTheme.typography.labelMedium)
                            }
                        }
                    }
                }
            }

            val timeStatus = legacyTimeStatusText(item)
            if (deadlineText == null && timeStatus.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Text(
                    text = timeStatus,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            // access_reason 补充说明：即使正文非空（如部分正文或附件异常）也明确展示。
            detail.accessReasonText?.takeIf { it.isNotBlank() }?.let { note ->
                Spacer(Modifier.height(12.dp))
                OutlinedCard(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, semantic.warningAccent.copy(alpha = 0.5f)),
                    colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
                ) {
                    Text(
                        text = note,
                        style = MaterialTheme.typography.bodySmall,
                        color = semantic.warningAccent,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
                    )
                }
            }
        }

        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        BodyText(detail)
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        ) {
            officialUrl(detail)?.let { url ->
                SectionTitle("官方原文")
                OfficialLinkCard(url)
            }

            if (detail.attachments.isNotEmpty()) {
                SectionTitle("附件（${detail.attachments.size}）")
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    detail.attachments.forEach { attachment ->
                        AttachmentRow(attachment)
                    }
                }
            }

            if (onOpenDiscussions != null) {
                SectionTitle("校园讨论与找队友")
                OutlinedCard(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable {
                            onOpenDiscussions(
                                item.noticeId,
                                item.title,
                                item.contestBadge?.contestId,
                                defaultTopicForNotice(item.category),
                            )
                        },
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.35f)),
                    colors = CardDefaults.outlinedCardColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.32f),
                    ),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "聊聊这条通知 / 找队友",
                                style = MaterialTheme.typography.labelLarge,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = "查看同学避坑经验，或直接围绕这条通知发帖",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Text(
                            text = "进入 ›",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
            }

            Spacer(Modifier.height(24.dp))
        }
    }
}

private fun defaultTopicForNotice(category: Category): String? = when (category) {
    Category.COMPETITION -> "competition"
    Category.FURTHER_STUDY -> "postgrad_recommendation"
    Category.EMPLOYMENT -> "employment"
    Category.DAILY -> "campus_life"
    else -> null
}

private fun legacyTimeStatusText(item: NoticeItem): String = buildList {
    addAll(item.dateLabels.map { it.text })
    addAll(item.statusLabels.map { it.text.ifBlank { it.code.label } })
}
    .map { it.trim() }
    .filter { it.isNotEmpty() }
    .joinToString("　")

private fun officialUrl(detail: NoticeDetail): String? =
    detail.sourceUrl?.takeIf { it.isNotBlank() }
        ?: detail.item.sourceUrl?.takeIf { it.isNotBlank() }
        ?: detail.sources.firstOrNull { !it.url.isNullOrBlank() }?.url

@Composable
private fun BodyText(detail: NoticeDetail) {
    val body = detail.body
    val missing = body.isNullOrBlank()
    val blocks = remember(detail.item.noticeId, body, detail.item.title) {
        if (missing) emptyList() else NoticeBodyParser.parse(body.orEmpty(), detail.item.title)
    }

    Surface(
        color = MaterialTheme.colorScheme.surface,
        modifier = Modifier.fillMaxWidth(),
    ) {
        if (missing || blocks.isEmpty()) {
            val fallback = detail.accessReasonText
                ?: when (detail.item.accessReason) {
                    AccessReason.NONE -> "正文暂不可用，请查看官方原文"
                    else -> detail.item.accessReason.text
                }
            Text(
                text = fallback,
                style = MaterialTheme.typography.bodyMedium,
                lineHeight = 25.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 16.dp),
            )
        } else {
            SelectionContainer {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    blocks.forEach { block ->
                        when (block) {
                            is BodyBlock.Heading -> Text(
                                text = block.text,
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onSurface,
                                modifier = Modifier.padding(top = 4.dp),
                            )

                            is BodyBlock.Paragraph -> Text(
                                text = block.text,
                                style = MaterialTheme.typography.bodyMedium,
                                lineHeight = 25.sp,
                                color = MaterialTheme.colorScheme.onSurface,
                            )

                            is BodyBlock.Table -> NoticeTableBlock(block)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun NoticeTableBlock(table: BodyBlock.Table) {
    var cardMode by remember(table) { mutableStateOf(true) }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        DisableSelection {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = "表格内容（共 ${table.rows.size} 条）",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .background(MaterialTheme.colorScheme.surfaceVariant)
                        .padding(2.dp),
                    horizontalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    TableModeTab(label = "卡片", selected = cardMode, onClick = { cardMode = true })
                    TableModeTab(label = "横表", selected = !cardMode, onClick = { cardMode = false })
                }
            }
        }

        if (cardMode) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                table.rows.forEach { row ->
                    NoticeTableRowCard(headers = table.headers, row = row)
                }
            }
        } else {
            NoticeHorizontalTable(table)
        }
    }
}

@Composable
private fun TableModeTab(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(
                if (selected) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.surfaceVariant,
            )
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 4.dp),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun NoticeTableRowCard(
    headers: List<String>,
    row: List<String>,
) {
    val first = row.getOrNull(0).orEmpty()
    val second = row.getOrNull(1).orEmpty()
    val combineFirstTwo = row.size >= 2 && first.length in 1..6 && second.length > first.length
    val headingText = when {
        combineFirstTwo -> "$first · $second"
        first.isNotBlank() -> first
        else -> second
    }
    val detailStartIndex = if (combineFirstTwo) 2 else if (first.isNotBlank()) 1 else 2

    OutlinedCard(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        colors = CardDefaults.outlinedCardColors(
            containerColor = MaterialTheme.colorScheme.background,
        ),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            if (headingText.isNotBlank()) {
                Text(
                    text = headingText,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            for (col in detailStartIndex until row.size) {
                val value = row[col]
                if (value.isBlank()) continue
                val label = headers.getOrNull(col).orEmpty()
                Text(
                    text = if (label.isNotBlank()) "$label：$value" else value,
                    style = MaterialTheme.typography.bodySmall,
                    lineHeight = 20.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun NoticeHorizontalTable(table: BodyBlock.Table) {
    val widths = remember(table) {
        table.headers.indices.map { col -> tableColumnWidth(col, table.headers, table.rows) }
    }
    val borderColor = MaterialTheme.colorScheme.outlineVariant

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .border(1.dp, borderColor, RoundedCornerShape(10.dp))
            .horizontalScroll(rememberScrollState()),
    ) {
        Column {
            Row(
                modifier = Modifier
                    .background(MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f))
                    .padding(vertical = 8.dp),
            ) {
                table.headers.forEachIndexed { col, header ->
                    Text(
                        text = header,
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier
                            .width(widths[col])
                            .padding(horizontal = 10.dp),
                    )
                }
            }
            HorizontalDivider(color = borderColor)
            table.rows.forEachIndexed { rowIdx, row ->
                val bg = if (rowIdx % 2 == 1) {
                    MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.35f)
                } else {
                    MaterialTheme.colorScheme.surface
                }
                Row(
                    modifier = Modifier
                        .background(bg)
                        .padding(vertical = 8.dp),
                ) {
                    table.headers.indices.forEach { col ->
                        Text(
                            text = row.getOrElse(col) { "" },
                            style = MaterialTheme.typography.bodySmall,
                            lineHeight = 20.sp,
                            color = MaterialTheme.colorScheme.onSurface,
                            modifier = Modifier
                                .width(widths[col])
                                .padding(horizontal = 10.dp),
                        )
                    }
                }
                if (rowIdx < table.rows.lastIndex) {
                    HorizontalDivider(color = borderColor.copy(alpha = 0.6f))
                }
            }
        }
    }
}

private fun tableColumnWidth(
    col: Int,
    headers: List<String>,
    rows: List<List<String>>,
): Dp {
    val maxLen = maxOf(
        headers.getOrNull(col)?.length ?: 0,
        rows.maxOfOrNull { it.getOrNull(col)?.length ?: 0 } ?: 0,
    )
    return when {
        maxLen <= 4 -> 64.dp
        maxLen <= 10 -> 112.dp
        maxLen <= 18 -> 156.dp
        else -> 212.dp
    }
}

@Composable
private fun OfficialLinkCard(url: String) {
    val context = LocalContext.current
    OutlinedCard(
        modifier = Modifier
            .fillMaxWidth()
            .clickable {
                runCatching {
                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                }
            },
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(12.dp)) {
            Text(
                text = "点击打开官方原文网页",
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = url,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/**
 * 附件行：无论是否带有 URL，都独立明确展示附件状态（特别是 v2 的 unavailable 附件）。
 */
@Composable
private fun AttachmentRow(attachment: AttachmentInfo) {
    val context = LocalContext.current
    val semantic = LocalZhiYaoColors.current
    val url = attachment.url?.takeIf { it.isNotBlank() }
    val isAvailable = attachment.status == AttachmentStatus.AVAILABLE

    OutlinedCard(
        modifier = Modifier
            .fillMaxWidth()
            .let { m ->
                if (url != null) {
                    m.clickable {
                        runCatching {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        }
                    }
                } else {
                    m
                }
            },
        shape = RoundedCornerShape(10.dp),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    text = attachment.name,
                    style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.weight(1f),
                )
                NoticePill(
                    text = attachment.status.label,
                    containerColor = if (isAvailable) {
                        MaterialTheme.colorScheme.primaryContainer
                    } else {
                        MaterialTheme.colorScheme.surfaceVariant
                    },
                    contentColor = if (isAvailable) {
                        MaterialTheme.colorScheme.onPrimaryContainer
                    } else {
                        semantic.warningAccent
                    },
                )
            }
            if (!isAvailable) {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "该附件暂不可直接读取，可点此尝试访问原链接或前往官方原文下载",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            } else if (url != null) {
                Spacer(Modifier.height(3.dp))
                Text(
                    text = url,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                    maxLines = 1,
                )
            }
        }
    }
}

/** 底部操作栏：关注与已读/未读相互独立，反馈改由 Snackbar 轻提示不常驻占行。 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DetailActionBar(
    followAvailable: Boolean,
    starred: Boolean,
    followBusy: Boolean,
    read: Boolean,
    readBusy: Boolean,
    onToggleFollow: () -> Unit,
    onToggleRead: () -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 2.dp,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            FilterChip(
                selected = starred,
                onClick = onToggleFollow,
                enabled = followAvailable && !followBusy,
                label = { Text(if (starred) "★ 已关注" else "☆ 关注") },
            )
            FilterChip(
                selected = !read,
                onClick = onToggleRead,
                enabled = !readBusy,
                label = { Text(if (read) "标为未读" else "标为已读") },
            )
        }
    }
}

private sealed interface DetailUiState {
    data object Loading : DetailUiState

    data class Content(
        val detail: NoticeDetail,
        val offline: Boolean,
        val cachedAt: String?,
    ) : DetailUiState

    data class Failed(val error: ApiError) : DetailUiState
}
