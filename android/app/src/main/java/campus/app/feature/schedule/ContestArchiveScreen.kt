package campus.app.feature.schedule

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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.data.ScheduleDetailResult
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.ObservedHistoryBlock
import campus.app.core.model.ScheduleDetail
import campus.app.core.network.ApiError
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.StarIcon
import campus.app.navigation.RequestGate
import campus.app.ui.theme.LocalZhiYaoColors
import kotlinx.coroutines.launch

private sealed interface ArchiveUiState {
    data object Loading : ArchiveUiState
    data class Content(val detail: ScheduleDetail, val cachedAt: String? = null) : ArchiveUiState
    data class Failed(val error: ApiError) : ArchiveUiState
}

/**
 * 往届比赛文件与档案页：
 * - 展示 2013–2026 校内/官网实测时间档案、官方主页与公告栏直达、
 *   关联通知（可点击跳转通知详情）、2024 指南提炼建议与计算机学院官方 QQ 群。
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ContestArchiveScreen(
    contestId: String,
    contestName: String,
    onBack: () -> Unit,
    onOpenNotice: (String) -> Unit,
    onOpenDiscussions: (contestId: String, contestName: String) -> Unit,
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val currentUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val sessionLoading = sessionState is SessionState.Loading
    val clipboard = LocalClipboardManager.current
    val uriHandler = LocalUriHandler.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    val gate = remember { RequestGate() }
    val semantic = LocalZhiYaoColors.current

    var reloadKey by remember { mutableIntStateOf(0) }
    var state by remember { mutableStateOf<ArchiveUiState>(ArchiveUiState.Loading) }

    fun toast(msg: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(msg, duration = SnackbarDuration.Short)
        }
    }

    fun openSafeUrl(url: String) {
        if (!url.startsWith("https://") && !url.startsWith("http://")) {
            toast("链接格式无效，无法打开")
            return
        }
        runCatching { uriHandler.openUri(url) }
            .onFailure { toast("未能打开浏览器，可手动访问：$url") }
    }

    // 旋转重建期间等待会话恢复完成后再发起请求，避免携带 uid=null 触发误判 SessionInvalid。
    LaunchedEffect(container, contestId, currentUserId, sessionLoading, reloadKey) {
        if (sessionLoading) {
            state = ArchiveUiState.Loading
            return@LaunchedEffect
        }
        val token = gate.next()
        state = ArchiveUiState.Loading
        val res = container.schedule.detail(contestId)
        if (!gate.isCurrent(token)) return@LaunchedEffect
        state = when (res) {
            is ScheduleDetailResult.Fresh -> ArchiveUiState.Content(res.detail)
            is ScheduleDetailResult.Cached -> ArchiveUiState.Content(res.detail, res.cachedAt)
            is ScheduleDetailResult.Failed -> ArchiveUiState.Failed(res.error)
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            Column {
                TopAppBar(
                    navigationIcon = {
                        TextButton(onClick = onBack) {
                            Text("‹ 返回", style = MaterialTheme.typography.labelLarge)
                        }
                    },
                    title = {
                        Text(
                            text = contestName,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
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
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
        },
    ) { padding ->
        when (val current = state) {
            ArchiveUiState.Loading -> {
                Box(
                    modifier = Modifier.padding(padding).fillMaxSize(),
                    contentAlignment = Alignment.Center,
                ) {
                    CircularProgressIndicator(strokeWidth = 2.5.dp)
                }
            }

            is ArchiveUiState.Failed -> {
                Box(
                    modifier = Modifier.padding(padding).fillMaxSize().padding(24.dp),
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
                        Button(onClick = { reloadKey += 1 }) { Text("重新加载") }
                    }
                }
            }

            is ArchiveUiState.Content -> {
                val detail = current.detail
                val item = detail.item
                val archiveBanner = when {
                    container.env.isMock -> "离线演示模式 · 展示随包 37 项竞赛实测档案"
                    current.cachedAt != null ->
                        "当前网络不可用，展示离线缓存档案（${current.cachedAt.take(16).replace('T', ' ')}），关联通知与讨论数可能非最新"
                    else -> null
                }
                Column(modifier = Modifier.padding(padding).fillMaxSize()) {
                    if (archiveBanner != null) {
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.72f),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = archiveBanner,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                            )
                        }
                    }
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                    // 1. 赛事档案头卡
                    item(key = "header") {
                        ArchiveCard {
                            Text(
                                text = item.name,
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.height(6.dp))
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                item.categories.forEach { cat ->
                                    val c = cat.accentColor()
                                    Text(
                                        text = cat.label,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = c,
                                        modifier = Modifier
                                            .clip(RoundedCornerShape(6.dp))
                                            .background(c.copy(alpha = 0.12f))
                                            .padding(horizontal = 7.dp, vertical = 2.dp),
                                    )
                                }
                                item.stars?.let { stars ->
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        modifier = Modifier
                                            .clip(RoundedCornerShape(6.dp))
                                            .background(semantic.starAccent.copy(alpha = 0.12f))
                                            .padding(horizontal = 7.dp, vertical = 2.dp),
                                    ) {
                                        StarIcon(filled = true, tint = semantic.starAccent, size = 11.dp)
                                        Spacer(Modifier.width(3.dp))
                                        Text(
                                            text = "${stars}★ 主流常打",
                                            style = MaterialTheme.typography.labelSmall,
                                            fontWeight = FontWeight.SemiBold,
                                            color = semantic.starAccent,
                                        )
                                    }
                                }
                                val policyColor = if (item.policy.status == ContestBadgeStatus.CONFIRMED) {
                                    semantic.scheduleBenefit
                                } else {
                                    semantic.warningAccent
                                }
                                Text(
                                    text = if (item.policy.status == ContestBadgeStatus.CONFIRMED) "本院已核实" else "在册待核",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = policyColor,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(policyColor.copy(alpha = 0.12f))
                                        .padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            }
                            Spacer(Modifier.height(8.dp))
                            Text(
                                text = item.overview,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            item.userNote?.let { note ->
                                Spacer(Modifier.height(6.dp))
                                Text(
                                    text = "特别提示：$note",
                                    style = MaterialTheme.typography.bodySmall,
                                    fontWeight = FontWeight.Medium,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                        }
                    }

                    // 2. 官方主页与通知公告入口
                    item(key = "official_links") {
                        ArchiveCard(title = "赛事官方入口") {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                OutlinedButton(
                                    onClick = { openSafeUrl(item.homepageUrl) },
                                    modifier = Modifier.weight(1f),
                                    shape = RoundedCornerShape(10.dp),
                                ) {
                                    Text("打开官方主页", style = MaterialTheme.typography.labelMedium)
                                }
                                if (item.noticeBoardUrl.isNotBlank() && item.noticeBoardUrl != item.homepageUrl) {
                                    OutlinedButton(
                                        onClick = { openSafeUrl(item.noticeBoardUrl) },
                                        modifier = Modifier.weight(1f),
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text("查看官网公告栏", style = MaterialTheme.typography.labelMedium)
                                    }
                                }
                            }
                            detail.pastMaterialsNote?.let { note ->
                                Spacer(Modifier.height(8.dp))
                                Text(
                                    text = note,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }

                    // 3. 近期关联通知（点击直达通知详情）
                    if (detail.relatedNotices.isNotEmpty()) {
                        item(key = "related_notices") {
                            ArchiveCard(title = "近期官方 / 校内通知（${detail.relatedNotices.size}）") {
                                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    detail.relatedNotices.forEach { notice ->
                                        Column(
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .clip(RoundedCornerShape(9.dp))
                                                .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.5f))
                                                .clickable { onOpenNotice(notice.noticeId) }
                                                .padding(10.dp),
                                        ) {
                                            Text(
                                                text = notice.title,
                                                style = MaterialTheme.typography.bodySmall,
                                                fontWeight = FontWeight.Medium,
                                                color = MaterialTheme.colorScheme.onSurface,
                                                maxLines = 2,
                                                overflow = TextOverflow.Ellipsis,
                                            )
                                            Spacer(Modifier.height(3.dp))
                                            val datePart = notice.publishedAt?.take(10).orEmpty()
                                            Text(
                                                text = listOf(notice.sourceName, datePart)
                                                    .filter { it.isNotBlank() }
                                                    .joinToString(" · "),
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 4. 往届实测时间档案（2013–2026）
                    item(key = "observed_history") {
                        ArchiveCard(title = "往届时间实测档案") {
                            if (detail.observedHistoryBlocks.isNotEmpty()) {
                                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                                    detail.observedHistoryBlocks.forEach { block ->
                                        ObservedBlockView(block)
                                    }
                                }
                            } else {
                                Text(
                                    text = item.pastPeriodSummary,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurface,
                                )
                                if (item.typicalSpans.isNotEmpty()) {
                                    Spacer(Modifier.height(8.dp))
                                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                        item.typicalSpans.forEach { span ->
                                            Text(
                                                text = "• ${span.label}：约 ${span.startMmdd} 至 ${span.endMmdd}",
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 5. 备赛经验与学院官方 QQ 群
                    item(key = "tips_and_qq") {
                        ArchiveCard(title = "备赛经验与学院交流群") {
                            item.tips.forEach { tip ->
                                Text(
                                    text = "• $tip",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurface,
                                )
                                Spacer(Modifier.height(5.dp))
                            }
                            if (item.qqGroups.isNotEmpty()) {
                                Spacer(Modifier.height(4.dp))
                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    item.qqGroups.forEach { g ->
                                        Surface(
                                            shape = RoundedCornerShape(9.dp),
                                            color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.6f),
                                            modifier = Modifier.clickable {
                                                clipboard.setText(AnnotatedString(g.qq))
                                                toast("已复制群号 ${g.qq}（${g.name}）")
                                            },
                                        ) {
                                            Text(
                                                text = "${g.name} · ${g.qq}（点此复制）",
                                                style = MaterialTheme.typography.labelMedium,
                                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 6. 底部直达社区讨论
                    item(key = "goto_community") {
                        Button(
                            onClick = { onOpenDiscussions(item.contestId, item.shortName) },
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(12.dp),
                            contentPadding = PaddingValues(vertical = 12.dp),
                        ) {
                            val label = if (item.relatedPostCount > 0) {
                                "查看该赛事相关社区讨论（${item.relatedPostCount} 篇）"
                            } else {
                                "去社区发起该赛事讨论"
                            }
                            Text(label, style = MaterialTheme.typography.labelLarge)
                        }
                    }
                }
                }
            }
        }
    }
}

@Composable
private fun ArchiveCard(
    title: String? = null,
    content: @Composable () -> Unit,
) {
    OutlinedCard(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(14.dp)) {
            if (title != null) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(8.dp))
            }
            content()
        }
    }
}

@Composable
private fun ObservedBlockView(block: ObservedHistoryBlock) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        block.label?.let { label ->
            Text(
                text = label,
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.primary,
            )
        }
        if (block.pattern.isNotBlank()) {
            Text(
                text = "规律总结：${block.pattern}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurface,
            )
        }
        block.correctionNote?.let { corr ->
            Text(
                text = "核验提醒：$corr",
                style = MaterialTheme.typography.labelSmall,
                color = LocalZhiYaoColors.current.warningAccent,
            )
        }
        block.observedYears.sortedByDescending { it.year }.forEach { record ->
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f))
                    .padding(horizontal = 10.dp, vertical = 7.dp),
            ) {
                val head = if (!record.noticeDate.isNullOrBlank()) {
                    "${record.year} 年（通知发布：${record.noticeDate}）"
                } else {
                    "${record.year} 年"
                }
                Text(
                    text = head,
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(2.dp))
                record.nodes.forEach { (k, v) ->
                    Text(
                        text = "• $k：$v",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        block.crossCheck?.let { cc ->
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.25f))
                    .padding(horizontal = 10.dp, vertical = 7.dp),
            ) {
                Text(
                    text = "国赛官网交叉核验${cc.verified?.let { "（$it）" }.orEmpty()}",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.primary,
                )
                cc.stages.forEach { (stage, date) ->
                    Text(
                        text = "• $stage：$date",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                }
                cc.note?.let { note ->
                    Spacer(Modifier.height(2.dp))
                    Text(
                        text = note,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}
