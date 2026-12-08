package campus.app.feature.schedule

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.FlameLevel
import campus.app.core.model.ScheduleDateLogic
import campus.app.core.model.ScheduleItem
import campus.app.core.model.ScheduleLiveNode
import campus.app.feature.common.StarIcon
import campus.app.ui.theme.LocalZhiYaoColors

/**
 * 竞赛日程卡片（严格忠于手绘稿的极简设计）：
 * - 收起态最多 2 行：左侧分类色条 + 赛事简称 + 打星项才显示的星标 + 实时火焰 + 右侧紧迫色日期；
 * - 点击平滑展开 6 项核心字段 + 底部双按钮（往届比赛文件 / 相关社区讨论）。
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContestExpandCard(
    item: ScheduleItem,
    expanded: Boolean,
    onToggleExpand: () -> Unit,
    onOpenArchive: (contestId: String, contestName: String) -> Unit,
    onOpenDiscussions: (contestId: String, contestName: String) -> Unit,
    onOpenNotice: (noticeId: String) -> Unit,
    onCopyQQ: (groupName: String, qq: String) -> Unit,
    modifier: Modifier = Modifier,
    subTag: String? = null,
    historicalPreviewOnly: Boolean = false,
) {
    val semantic = LocalZhiYaoColors.current
    val primaryCatColor = item.primaryCategory.accentColor()
    val effectiveFlame = if (historicalPreviewOnly) FlameLevel.NONE else item.flameLevel
    val urgencyColor = effectiveFlame.accentColor()
    val borderColor = when {
        expanded -> primaryCatColor.copy(alpha = 0.55f)
        effectiveFlame == FlameLevel.INTENSE -> semantic.flameIntense.copy(alpha = 0.42f)
        effectiveFlame == FlameLevel.MEDIUM -> semantic.flameMedium.copy(alpha = 0.34f)
        else -> MaterialTheme.colorScheme.outlineVariant
    }

    OutlinedCard(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(if (expanded || effectiveFlame.isUrgent) 1.25.dp else 1.dp, borderColor),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            // 收起态头部：清爽克制
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(IntrinsicSize.Min)
                    .clickable(onClick = onToggleExpand)
                    .padding(horizontal = 12.dp, vertical = 11.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CategoryStrip(
                    categories = item.categories,
                    modifier = Modifier.fillMaxHeight(),
                )
                Spacer(Modifier.width(10.dp))

                Column(modifier = Modifier.weight(1f)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                    ) {
                        Text(
                            text = item.shortName,
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f, fill = false),
                        )
                        // 仅打星赛事显示星级，未打星项绝不伪造星标
                        item.stars?.let { stars ->
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier
                                    .clip(RoundedCornerShape(6.dp))
                                    .background(semantic.starAccent.copy(alpha = 0.11f))
                                    .padding(horizontal = 5.dp, vertical = 1.dp),
                            ) {
                                StarIcon(filled = true, tint = semantic.starAccent, size = 10.dp)
                                Spacer(Modifier.width(2.dp))
                                Text(
                                    text = "$stars",
                                    style = MaterialTheme.typography.labelSmall,
                                    fontWeight = FontWeight.SemiBold,
                                    color = semantic.starAccent,
                                )
                            }
                        }
                        if (effectiveFlame != FlameLevel.NONE) {
                            FlameIndicator(level = effectiveFlame, size = 15.dp)
                        }
                    }

                    // 副行仅在日历阶段说明或实时阶段名时轻量展示一行
                    val subline = subTag
                        ?: item.nextDeadlineLabel?.takeIf { item.scheduleSource.isLive && !historicalPreviewOnly }
                        ?: item.userNote
                    if (!subline.isNullOrBlank()) {
                        Spacer(Modifier.height(2.dp))
                        Text(
                            text = subline,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }

                Spacer(Modifier.width(8.dp))

                Column(horizontalAlignment = Alignment.End) {
                    val dateLabel = if (historicalPreviewOnly) {
                        "往届参考"
                    } else {
                        ScheduleDateLogic.compactDateLabel(item)
                    }
                    val chipBg = if (effectiveFlame != FlameLevel.NONE) {
                        urgencyColor.copy(alpha = 0.12f)
                    } else {
                        MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.75f)
                    }
                    Text(
                        text = dateLabel,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = if (effectiveFlame != FlameLevel.NONE) FontWeight.SemiBold else FontWeight.Medium,
                        color = urgencyColor,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .background(chipBg)
                            .padding(horizontal = 7.dp, vertical = 3.dp),
                    )
                    Spacer(Modifier.height(2.dp))
                    Text(
                        text = if (expanded) "收起 ▲" else "展开 ▾",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.72f),
                    )
                }
            }

            // 展开态：严格 6 项核心信息 + 2 个底部主操作按钮
            AnimatedVisibility(
                visible = expanded,
                enter = expandVertically() + fadeIn(),
                exit = shrinkVertically() + fadeOut(),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(start = 14.dp, end = 14.dp, bottom = 14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    // 顶行精简分类标识与完整赛事名称
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            text = item.name,
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            item.categories.forEach { cat ->
                                val c = cat.accentColor()
                                Text(
                                    text = cat.label,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = c,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(c.copy(alpha = 0.11f))
                                        .padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            }
                            if (historicalPreviewOnly) {
                                Text(
                                    text = "所选日期为往届参考（尚无当届实测节点）",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(MaterialTheme.colorScheme.surfaceVariant)
                                        .padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            } else if (!item.editionLabel.isNullOrBlank() && item.scheduleSource.isLive) {
                                Text(
                                    text = "${item.editionLabel} · ${item.scheduleSource.label}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = urgencyColor,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(urgencyColor.copy(alpha = 0.11f))
                                        .padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            }
                            item.userNote?.let { note ->
                                Text(
                                    text = note,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(6.dp))
                                        .background(MaterialTheme.colorScheme.surfaceVariant)
                                        .padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            }
                        }
                    }

                    // 1. 赛事简介
                    ExpandSection(title = "1. 赛事简介") {
                        Text(
                            text = item.overview,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }

                    // 2. 加分参考
                    ExpandSection(
                        title = "2. 加分参考",
                        badge = if (item.policy.status == ContestBadgeStatus.CONFIRMED) "本院已核实" else "在册待核",
                        badgeColor = if (item.policy.status == ContestBadgeStatus.CONFIRMED) {
                            semantic.scheduleBenefit
                        } else {
                            semantic.warningAccent
                        },
                    ) {
                        Text(
                            text = item.policy.bonusSummary,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        if (item.policy.disclaimer.isNotBlank()) {
                            Spacer(Modifier.height(3.dp))
                            Text(
                                text = item.policy.disclaimer,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }

                    // 3. 时间段（日历纯往届预览时先标明所选区间仅为往届规律，再诚实列其他已抓取阶段）
                    ExpandSection(
                        title = when {
                            historicalPreviewOnly && item.liveNodes.isNotEmpty() -> "3. 往届规律与本届其他已抓取阶段"
                            item.liveNodes.isNotEmpty() -> "3. 当届实时时间"
                            else -> "3. 往届时间规律"
                        },
                    ) {
                        if (historicalPreviewOnly) {
                            Text(
                                text = "往届规律：${item.pastPeriodSummary}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            if (item.liveNodes.isNotEmpty()) {
                                Spacer(Modifier.height(6.dp))
                                Text(
                                    text = "本届已抓取的其他阶段（不含当前所选月份）：",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Spacer(Modifier.height(4.dp))
                                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    item.liveNodes.forEach { node ->
                                        LiveNodeRow(node = node, onOpenNotice = onOpenNotice)
                                    }
                                }
                            }
                        } else if (item.liveNodes.isNotEmpty()) {
                            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                item.liveNodes.forEach { node ->
                                    LiveNodeRow(node = node, onOpenNotice = onOpenNotice)
                                }
                            }
                        } else {
                            Text(
                                text = item.pastPeriodSummary,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                        }
                    }

                    // 4. 关键节点
                    ExpandSection(title = "4. 关键节点") {
                        Text(
                            text = item.keyNodesSummary,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }

                    // 5. 报名与组队
                    ExpandSection(title = "5. 报名与组队") {
                        Text(
                            text = "组队：${item.registrationAndTeam.teamSize}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Spacer(Modifier.height(2.dp))
                        Text(
                            text = "方式：${item.registrationAndTeam.registrationMode}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }

                    // 6. 备赛提示与学院交流群
                    ExpandSection(title = "6. 备赛提示与交流群") {
                        item.tips.take(2).forEach { tip ->
                            Text(
                                text = "• $tip",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.height(2.dp))
                        }
                        if (item.qqGroups.isNotEmpty()) {
                            Spacer(Modifier.height(4.dp))
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                item.qqGroups.forEach { group ->
                                    Surface(
                                        shape = RoundedCornerShape(8.dp),
                                        color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f),
                                        modifier = Modifier.clickable { onCopyQQ(group.name, group.qq) },
                                    ) {
                                        Text(
                                            text = "QQ群 ${group.qq} · ${group.name}（点此复制）",
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                        )
                                    }
                                }
                            }
                        } else if (item.tips.isEmpty()) {
                            Text(
                                text = "更多备赛要点请进入往届档案或相关社区讨论查看。",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }

                    // 底部双核心按钮：往届档案 + 跳转该赛事社区讨论
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(top = 2.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        OutlinedButton(
                            onClick = { onOpenArchive(item.contestId, item.shortName) },
                            modifier = Modifier.weight(1f),
                            shape = RoundedCornerShape(10.dp),
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                        ) {
                            Text(
                                text = "往届比赛文件",
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Button(
                            onClick = { onOpenDiscussions(item.contestId, item.shortName) },
                            modifier = Modifier.weight(1.15f),
                            shape = RoundedCornerShape(10.dp),
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                        ) {
                            val label = if (item.relatedPostCount > 0) {
                                "社区讨论 (${item.relatedPostCount})"
                            } else {
                                "相关社区讨论"
                            }
                            Text(
                                text = label,
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ExpandSection(
    title: String,
    badge: String? = null,
    badgeColor: Color = MaterialTheme.colorScheme.primary,
    content: @Composable () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = title,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (badge != null) {
                Text(
                    text = badge,
                    style = MaterialTheme.typography.labelSmall,
                    color = badgeColor,
                    modifier = Modifier
                        .clip(RoundedCornerShape(5.dp))
                        .background(badgeColor.copy(alpha = 0.12f))
                        .padding(horizontal = 6.dp, vertical = 1.dp),
                )
            }
        }
        Spacer(Modifier.height(4.dp))
        content()
    }
}

@Composable
private fun LiveNodeRow(
    node: ScheduleLiveNode,
    onOpenNotice: (String) -> Unit,
) {
    val startStr = ScheduleDateLogic.parseBeijingDate(node.startAt)?.let { "${it.year}-${it.monthValue.toString().padStart(2, '0')}-${it.dayOfMonth.toString().padStart(2, '0')}" }
    val endStr = node.endAt?.let { raw ->
        val d = ScheduleDateLogic.parseBeijingDate(raw)
        val hhmm = Regex("T(\\d{2}:\\d{2})").find(raw)?.groupValues?.get(1)
        if (d != null) {
            val base = "${d.year}-${d.monthValue.toString().padStart(2, '0')}-${d.dayOfMonth.toString().padStart(2, '0')}"
            if (hhmm != null && hhmm != "00:00") "$base $hhmm" else base
        } else raw
    }
    val timeText = when {
        startStr != null && endStr != null && !endStr.startsWith(startStr) -> "$startStr 至 $endStr"
        endStr != null -> endStr
        startStr != null -> "$startStr 起"
        else -> "待定"
    }

    val noticeId = node.sourceNoticeId?.takeIf { it.isNotBlank() }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(9.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f))
            .border(
                width = 0.75.dp,
                color = MaterialTheme.colorScheme.outlineVariant,
                shape = RoundedCornerShape(9.dp),
            )
            .let { mod ->
                if (noticeId != null) mod.clickable { onOpenNotice(noticeId) } else mod
            }
            .padding(horizontal = 10.dp, vertical = 8.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = node.stage,
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = node.sourceOrigin.label,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.primary,
            )
        }
        Spacer(Modifier.height(2.dp))
        Text(
            text = timeText,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (node.evidenceQuote.isNotBlank()) {
            Spacer(Modifier.height(3.dp))
            Text(
                text = "“${node.evidenceQuote}”",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.85f),
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        if (!node.sourceNoticeId.isNullOrBlank()) {
            Spacer(Modifier.height(2.dp))
            Text(
                text = "查看原文通知 ›",
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.primary,
            )
        }
    }
}
