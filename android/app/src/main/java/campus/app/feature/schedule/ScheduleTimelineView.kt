package campus.app.feature.schedule

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.model.FlameLevel
import campus.app.core.model.ScheduleDateLogic
import campus.app.core.model.ScheduleItem
import campus.app.ui.theme.LocalZhiYaoColors
import java.time.LocalDate
import java.time.YearMonth

/**
 * 时间轴模式（严格忠于用户手绘稿）：
 * - 顶部仅在存在红/橙火焰赛事时出现「近期紧迫」区块；
 * - 主体左侧贯穿竖向时间轴，按当前月起滚动展示未来 12 个月，底部以向下箭头收尾。
 */
@Composable
fun ScheduleTimelineView(
    asOfDate: LocalDate,
    urgentIds: List<String>,
    items: List<ScheduleItem>,
    expandedContestId: String?,
    onToggleExpand: (String) -> Unit,
    onOpenArchive: (String, String) -> Unit,
    onOpenDiscussions: (String, String) -> Unit,
    onOpenNotice: (String) -> Unit,
    onCopyQQ: (String, String) -> Unit,
    modifier: Modifier = Modifier,
    listState: LazyListState = rememberLazyListState(),
) {
    val semantic = LocalZhiYaoColors.current
    val spineColor = MaterialTheme.colorScheme.outlineVariant
    val primaryColor = MaterialTheme.colorScheme.primary

    val itemById = remember(items) { items.associateBy { it.contestId } }
    val urgentList = remember(urgentIds, itemById) {
        urgentIds.mapNotNull { itemById[it] }
    }

    val monthGroups = remember(asOfDate, items) {
        val rolling = ScheduleDateLogic.rollingTwelveMonths(asOfDate)
        val grouped = items.groupBy { it.primaryAnchorMonth.coerceIn(1, 12) }
        rolling.mapNotNull { ym ->
            val list = grouped[ym.monthValue]?.sortedWith(ScheduleDateLogic.itemComparator)
            if (list.isNullOrEmpty()) null else ym to list
        }
    }

    LazyColumn(
        state = listState,
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 14.dp, end = 14.dp, top = 8.dp, bottom = 28.dp),
    ) {
        // 1. 近期紧迫区（仅当有红/橙火焰赛事时展示）
        if (urgentList.isNotEmpty()) {
            item(key = "urgent_header") {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    FlameIndicator(level = FlameLevel.INTENSE, size = 16.dp)
                    Text(
                        text = "近期紧迫",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                        color = semantic.flameIntense,
                    )
                    Text(
                        text = "${urgentList.size} 项即将截止",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(urgentList, key = { "urgent_${it.contestId}" }) { item ->
                Box(modifier = Modifier.padding(bottom = 8.dp)) {
                    ContestExpandCard(
                        item = item,
                        expanded = expandedContestId == "urgent_${item.contestId}",
                        onToggleExpand = { onToggleExpand("urgent_${item.contestId}") },
                        onOpenArchive = onOpenArchive,
                        onOpenDiscussions = onOpenDiscussions,
                        onOpenNotice = onOpenNotice,
                        onCopyQQ = onCopyQQ,
                    )
                }
            }
            item(key = "urgent_spacer") {
                Spacer(Modifier.height(8.dp))
            }
        }

        // 2. 滚动 12 个月竖向时间轴
        monthGroups.forEachIndexed { groupIdx, (ym, monthItems) ->
            val isFirstMonth = groupIdx == 0
            val isCurrentMonth = ym == YearMonth.from(asOfDate)

            item(key = "month_hdr_${ym.year}_${ym.monthValue}") {
                TimelineMonthHeader(
                    ym = ym,
                    isCurrentMonth = isCurrentMonth,
                    count = monthItems.size,
                    showTopSpine = !isFirstMonth,
                    spineColor = spineColor,
                    nodeColor = if (isCurrentMonth) primaryColor else MaterialTheme.colorScheme.outline,
                )
            }

            items(monthItems, key = { "tl_${ym.monthValue}_${it.contestId}" }) { item ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(IntrinsicSize.Min),
                ) {
                    TimelineSpineSegment(
                        spineColor = spineColor,
                        modifier = Modifier.width(24.dp).fillMaxHeight(),
                    )
                    Spacer(Modifier.width(6.dp))
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .padding(bottom = 8.dp),
                    ) {
                        ContestExpandCard(
                            item = item,
                            expanded = expandedContestId == "tl_${item.contestId}",
                            onToggleExpand = { onToggleExpand("tl_${item.contestId}") },
                            onOpenArchive = onOpenArchive,
                            onOpenDiscussions = onOpenDiscussions,
                            onOpenNotice = onOpenNotice,
                            onCopyQQ = onCopyQQ,
                        )
                    }
                }
            }
        }

        // 3. 底部时间轴向下箭头收尾（呼应手绘稿竖向箭头）
        if (monthGroups.isNotEmpty()) {
            item(key = "timeline_arrow_footer") {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(top = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TimelineArrowCap(
                        spineColor = spineColor,
                        modifier = Modifier.width(24.dp).height(22.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = "按学年滚动展示全部匹配竞赛",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.72f),
                    )
                }
            }
        }
    }
}

@Composable
private fun TimelineMonthHeader(
    ym: YearMonth,
    isCurrentMonth: Boolean,
    count: Int,
    showTopSpine: Boolean,
    spineColor: Color,
    nodeColor: Color,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(IntrinsicSize.Min)
            .padding(top = if (showTopSpine) 4.dp else 0.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier.width(24.dp).fillMaxHeight(),
            contentAlignment = Alignment.Center,
        ) {
            Canvas(modifier = Modifier.fillMaxSize()) {
                val cx = size.width / 2f
                val cy = size.height / 2f
                if (showTopSpine) {
                    drawLine(
                        color = spineColor,
                        start = Offset(cx, 0f),
                        end = Offset(cx, cy),
                        strokeWidth = 2.dp.toPx(),
                    )
                }
                drawLine(
                    color = spineColor,
                    start = Offset(cx, cy),
                    end = Offset(cx, size.height),
                    strokeWidth = 2.dp.toPx(),
                )
            }
            Box(
                modifier = Modifier
                    .size(if (isCurrentMonth) 11.dp else 9.dp)
                    .clip(CircleShape)
                    .background(nodeColor),
            )
        }
        Spacer(Modifier.width(6.dp))
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = "${ym.year}年${ym.monthValue}月",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
                color = if (isCurrentMonth) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
            )
            if (isCurrentMonth) {
                Text(
                    text = "本月",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier
                        .clip(RoundedCornerShape(5.dp))
                        .background(MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.7f))
                        .padding(horizontal = 6.dp, vertical = 1.dp),
                )
            }
            Text(
                text = "$count 项",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun TimelineSpineSegment(
    spineColor: Color,
    modifier: Modifier = Modifier,
) {
    Canvas(modifier = modifier) {
        val cx = size.width / 2f
        drawLine(
            color = spineColor,
            start = Offset(cx, 0f),
            end = Offset(cx, size.height),
            strokeWidth = 2.dp.toPx(),
        )
    }
}

@Composable
private fun TimelineArrowCap(
    spineColor: Color,
    modifier: Modifier = Modifier,
) {
    Canvas(modifier = modifier) {
        val cx = size.width / 2f
        val stroke = 2.dp.toPx()
        val tipY = size.height * 0.85f
        drawLine(
            color = spineColor,
            start = Offset(cx, 0f),
            end = Offset(cx, tipY - 2.dp.toPx()),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
        val arrow = Path().apply {
            moveTo(cx - 5.dp.toPx(), tipY - 6.dp.toPx())
            lineTo(cx, tipY)
            lineTo(cx + 5.dp.toPx(), tipY - 6.dp.toPx())
        }
        drawPath(
            path = arrow,
            color = spineColor,
            style = androidx.compose.ui.graphics.drawscope.Stroke(
                width = stroke,
                cap = StrokeCap.Round,
            ),
        )
    }
}
