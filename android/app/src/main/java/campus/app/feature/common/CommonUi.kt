package campus.app.feature.common

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import campus.app.core.model.ContestBadge
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.NoticeItem
import campus.app.core.model.OpenState
import campus.app.core.ui.DateDisplay
import campus.app.ui.theme.LocalZhiYaoColors

/**
 * 全站统一的卡片外观：干净白底 + 细描边 + 14dp 圆角。
 * 支持偏好命中时的主题色细高亮描边。
 */
@Composable
fun AppCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    highlighted: Boolean = false,
    innerPadding: Dp = 14.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val clickableModifier = if (onClick != null) modifier.clickable(onClick = onClick) else modifier
    val borderColor = if (highlighted) {
        MaterialTheme.colorScheme.primary.copy(alpha = 0.65f)
    } else {
        MaterialTheme.colorScheme.outlineVariant
    }
    OutlinedCard(
        modifier = clickableModifier,
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(if (highlighted) 1.25.dp else 1.dp, borderColor),
        colors = CardDefaults.outlinedCardColors(
            containerColor = MaterialTheme.colorScheme.surface,
        ),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(innerPadding),
            content = content,
        )
    }
}

/**
 * 新版通知卡片：
 * - 顶部标签行：分类 + 本院竞赛角标（本院已核实/在册待核）+ Q4 契合偏好 + 更新中 + 右上角一键星标
 * - 中部标题：未读深色加粗，已读浅灰常规
 * - 底部元信息：来源与发布日期（左）+ 明确截止时间或已截止（右，严格按服务端 openState）
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun NoticeCard(
    item: NoticeItem,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    followBusy: Boolean = false,
    onToggleFollow: (() -> Unit)? = null,
    trailing: (@Composable () -> Unit)? = null,
) {
    val semantic = LocalZhiYaoColors.current
    val deadlineText = DateDisplay.cardDeadline(item.openState, item.closesAt)
    val metaText = buildMetaLine(item)

    AppCard(
        onClick = onClick,
        highlighted = item.q4Match,
        modifier = modifier.fillMaxWidth(),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FlowRow(
                modifier = Modifier.weight(1f),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                NoticePill(
                    text = item.category.label,
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                    contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                item.contestBadge?.let { badge ->
                    ContestBadgePill(badge)
                }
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
                        text = "正文更新中",
                        containerColor = MaterialTheme.colorScheme.surfaceVariant,
                        contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            if (onToggleFollow != null) {
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable(enabled = !followBusy, onClick = onToggleFollow)
                        .padding(4.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    if (followBusy) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(16.dp),
                            strokeWidth = 2.dp,
                        )
                    } else {
                        StarIcon(
                            filled = item.follow.starred,
                            tint = if (item.follow.starred) {
                                semantic.starAccent
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f)
                            },
                            size = 18.dp,
                        )
                    }
                }
            }
        }

        Spacer(Modifier.height(8.dp))

        Text(
            text = item.title,
            style = MaterialTheme.typography.bodyLarge,
            fontWeight = if (item.read) FontWeight.Normal else FontWeight.SemiBold,
            color = if (item.read) {
                MaterialTheme.colorScheme.onSurfaceVariant
            } else {
                MaterialTheme.colorScheme.onSurface
            },
            maxLines = 3,
            overflow = TextOverflow.Ellipsis,
        )

        if (metaText.isNotEmpty() || deadlineText != null || trailing != null) {
            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    text = metaText,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                if (deadlineText != null) {
                    val isClosed = item.openState == OpenState.CLOSED
                    Text(
                        text = deadlineText,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = if (isClosed) FontWeight.Normal else FontWeight.SemiBold,
                        color = if (isClosed) {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        } else {
                            semantic.deadlineUrgent
                        },
                        maxLines = 1,
                    )
                }
                trailing?.invoke()
            }
        }
    }
}

@Composable
fun ContestBadgePill(badge: ContestBadge) {
    val semantic = LocalZhiYaoColors.current
    when (badge.status) {
        ContestBadgeStatus.CONFIRMED -> NoticePill(
            text = badge.label,
            containerColor = MaterialTheme.colorScheme.primary,
            contentColor = MaterialTheme.colorScheme.onPrimary,
            bold = true,
        )

        ContestBadgeStatus.UNVERIFIED -> NoticePill(
            text = badge.label,
            containerColor = MaterialTheme.colorScheme.surface,
            contentColor = semantic.warningAccent,
            borderColor = semantic.warningAccent.copy(alpha = 0.6f),
        )
    }
}

@Composable
fun NoticePill(
    text: String,
    containerColor: Color,
    contentColor: Color,
    borderColor: Color? = null,
    bold: Boolean = false,
) {
    val shape = RoundedCornerShape(6.dp)
    val baseModifier = Modifier
        .background(containerColor, shape)
        .let { m ->
            if (borderColor != null) m.border(1.dp, borderColor, shape) else m
        }
        .padding(horizontal = 7.dp, vertical = 2.dp)
    Text(
        text = text,
        style = MaterialTheme.typography.labelSmall,
        fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Medium,
        color = contentColor,
        maxLines = 1,
        modifier = baseModifier,
    )
}

private fun buildMetaLine(item: NoticeItem): String {
    val parts = buildList {
        item.sourceName?.trim()?.takeIf { it.isNotEmpty() }?.let { add(it) }
        DateDisplay.shortMonthDayDash(item.publishedAt)?.let { add(it) }
    }
    if (parts.isNotEmpty()) return parts.joinToString(" · ")
    return item.dateLabels
        .map { it.text.trim() }
        .filter { it.isNotEmpty() }
        .joinToString("　")
}

/** 一页通知列表（含离线横幅，供复用场景使用）。 */
@Composable
fun NoticeListContent(
    items: List<NoticeItem>,
    offline: Boolean,
    cachedAt: String?,
    onOpenNotice: (String) -> Unit,
    onRetry: () -> Unit,
) {
    if (items.isEmpty()) {
        MessageBox(
            title = "暂时没有通知",
            detail = "稍后刷新再看看",
            actionText = "刷新",
            onAction = onRetry,
        )
        return
    }
    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        contentPadding = PaddingValues(vertical = 12.dp),
    ) {
        if (offline) {
            item { OfflineBanner(cachedAt) }
        }
        items(items, key = { it.noticeId }) { notice ->
            NoticeCard(item = notice, onClick = { onOpenNotice(notice.noticeId) })
        }
    }
}

@Composable
fun OfflineBanner(cachedAt: String?) {
    val semantic = LocalZhiYaoColors.current
    OutlinedCard(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.dp, semantic.warningAccent.copy(alpha = 0.4f)),
        colors = CardDefaults.outlinedCardColors(
            containerColor = MaterialTheme.colorScheme.surface,
        ),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 9.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "当前离线 · 显示缓存内容",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.Medium,
                    color = semantic.warningAccent,
                )
                Text(
                    text = "缓存时间：${DateDisplay.format(cachedAt) ?: (cachedAt ?: "未知")}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(
                text = "联网后刷新",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/** 加载态。 */
@Composable
fun LoadingBox(text: String = "加载中…") {
    Column(
        modifier = Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        CircularProgressIndicator(modifier = Modifier.height(26.dp), strokeWidth = 2.dp)
        Spacer(Modifier.height(10.dp))
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** 空/错误/提示的统一版式。 */
@Composable
fun MessageBox(
    title: String,
    detail: String? = null,
    actionText: String? = null,
    onAction: (() -> Unit)? = null,
    actionSecondaryText: String? = null,
    onActionSecondary: (() -> Unit)? = null,
    danger: Boolean = false,
) {
    Column(
        modifier = Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            text = title,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
            color = if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
            textAlign = TextAlign.Center,
        )
        if (!detail.isNullOrBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(
                text = detail,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
        }
        if (actionText != null && onAction != null) {
            Spacer(Modifier.height(16.dp))
            Button(onClick = onAction) { Text(actionText) }
        }
        if (actionSecondaryText != null && onActionSecondary != null) {
            Spacer(Modifier.height(6.dp))
            TextButton(onClick = onActionSecondary) { Text(actionSecondaryText) }
        }
    }
}

/** 小节标题（详情与设置页共用）。 */
@Composable
fun SectionTitle(text: String) {
    Spacer(Modifier.height(18.dp))
    Text(
        text = text,
        style = MaterialTheme.typography.titleSmall,
        fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.onSurface,
    )
    Spacer(Modifier.height(8.dp))
}
