package campus.app.feature.schedule

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import campus.app.core.model.CalendarContestSpan
import campus.app.core.model.FlameLevel
import campus.app.core.model.ScheduleDateLogic
import campus.app.core.model.ScheduleItem
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth

/**
 * 日历模式：
 * - 月历网格按周渲染连续半透明色带（同色跨天时间区间）与关键节点圆点，互不重叠；
 * - 点击任意日期可聚焦查看当日相关赛事，也可一键恢复查看全月活跃赛事。
 */
@Composable
fun ScheduleCalendarView(
    asOfDate: LocalDate,
    displayedMonthIso: String?,
    selectedDateIso: String?,
    onDisplayedMonthChange: (String?) -> Unit,
    onSelectedDateChange: (String?) -> Unit,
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
    val currentMonth = remember(asOfDate) { YearMonth.from(asOfDate) }
    val displayedMonth = remember(displayedMonthIso, currentMonth) {
        displayedMonthIso?.let { runCatching { YearMonth.parse(it) }.getOrNull() } ?: currentMonth
    }
    val selectedDate = remember(selectedDateIso, displayedMonth) {
        selectedDateIso?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
            ?.takeIf { YearMonth.from(it) == displayedMonth }
    }

    val monthSpans = remember(items, displayedMonth) {
        items.flatMap { ScheduleDateLogic.spansForMonth(it, displayedMonth) }
            .sortedWith(
                compareByDescending<CalendarContestSpan> { it.isLive }
                    .thenByDescending { it.item.flameLevel.rank }
                    .thenByDescending { it.item.stars ?: 0 }
                    .thenBy { it.startDate },
            )
    }

    val weeks = remember(displayedMonth) { buildCalendarWeeks(displayedMonth) }

    val displayedEntries = remember(monthSpans, selectedDate) {
        ScheduleDateLogic.aggregateCalendarEntries(monthSpans, selectedDate)
    }

    LazyColumn(
        state = listState,
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 14.dp, end = 14.dp, top = 8.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. 月历卡片
        item(key = "calendar_card_${displayedMonth.year}_${displayedMonth.monthValue}") {
            OutlinedCard(
                shape = RoundedCornerShape(14.dp),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
            ) {
                Column(modifier = Modifier.fillMaxWidth().padding(12.dp)) {
                    // 月份导航栏
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            MonthStepButton("‹") {
                                onDisplayedMonthChange(displayedMonth.minusMonths(1).toString())
                            }
                            Spacer(Modifier.width(8.dp))
                            Text(
                                text = "${displayedMonth.year}年${displayedMonth.monthValue}月",
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.width(8.dp))
                            MonthStepButton("›") {
                                onDisplayedMonthChange(displayedMonth.plusMonths(1).toString())
                            }
                        }
                        if (displayedMonth != currentMonth) {
                            TextButton(
                                onClick = { onDisplayedMonthChange(null) },
                                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                            ) {
                                Text("回到本月", style = MaterialTheme.typography.labelMedium)
                            }
                        } else {
                            Text(
                                text = "${displayedEntries.size} 项活跃",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }

                    Spacer(Modifier.height(8.dp))

                    // 星期表头（周一到周日）
                    Row(modifier = Modifier.fillMaxWidth()) {
                        listOf("一", "二", "三", "四", "五", "六", "日").forEach { dayName ->
                            Text(
                                text = dayName,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }

                    Spacer(Modifier.height(6.dp))

                    // 逐周渲染：日期格 + 底部最多 3 条连续色带轨道（绝不与日期数字重叠）
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        weeks.forEach { weekDays ->
                            CalendarWeekRow(
                                weekDays = weekDays,
                                displayedMonth = displayedMonth,
                                asOfDate = asOfDate,
                                selectedDate = selectedDate,
                                monthSpans = monthSpans,
                                onSelectDate = { tapped ->
                                    onSelectedDateChange(if (selectedDate == tapped) null else tapped.toString())
                                },
                            )
                        }
                    }
                }
            }
        }

        // 2. 下方列表标题（支持从单日一键恢复全月）
        item(key = "calendar_list_header") {
            val picked = selectedDate
            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                val title = if (picked != null) {
                    "${picked.monthValue}月${picked.dayOfMonth}日 相关赛事（${displayedEntries.size}）"
                } else {
                    "${displayedMonth.monthValue}月 活跃赛事（${displayedEntries.size}）"
                }
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                if (picked != null) {
                    TextButton(
                        onClick = { onSelectedDateChange(null) },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                    ) {
                        Text("看全月", style = MaterialTheme.typography.labelMedium)
                    }
                }
            }
        }

        // 3. 当月/当日竞赛卡片
        if (displayedEntries.isEmpty()) {
            item(key = "calendar_empty") {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f))
                        .padding(vertical = 22.dp, horizontal = 16.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = if (selectedDate != null) "这一天暂无活跃赛程，可点击「看全月」或切换其他月份。" else "当前筛选条件下本月暂无活跃赛事。",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        } else {
            items(displayedEntries, key = { "cal_${displayedMonth}_${it.item.contestId}" }) { entry ->
                val label = if (entry.isHistoricalPreviewOnly) {
                    "往届参考 · ${entry.stageSummary}"
                } else {
                    entry.stageSummary
                }
                ContestExpandCard(
                    item = entry.item,
                    expanded = expandedContestId == "cal_${entry.item.contestId}",
                    onToggleExpand = { onToggleExpand("cal_${entry.item.contestId}") },
                    onOpenArchive = onOpenArchive,
                    onOpenDiscussions = onOpenDiscussions,
                    onOpenNotice = onOpenNotice,
                    onCopyQQ = onCopyQQ,
                    subTag = label,
                    historicalPreviewOnly = entry.isHistoricalPreviewOnly,
                )
            }
        }
    }
}

@Composable
private fun CalendarWeekRow(
    weekDays: List<LocalDate?>,
    displayedMonth: YearMonth,
    asOfDate: LocalDate,
    selectedDate: LocalDate?,
    monthSpans: List<CalendarContestSpan>,
    onSelectDate: (LocalDate) -> Unit,
) {
    val firstDay = weekDays.firstNotNullOfOrNull { it } ?: return
    val lastDay = weekDays.lastOrNull { it != null } ?: return

    // 本周内活跃的前 3 条代表性区间，按无重叠轨道铺排连续色带
    val weekSpans = remember(weekDays, monthSpans) {
        monthSpans.filter { it.endDate >= firstDay && it.startDate <= lastDay }
            .distinctBy { it.item.contestId }
            .take(3)
    }

    Column(modifier = Modifier.fillMaxWidth()) {
        // 第 1 层：7 天数字 + 关键节点小圆点
        Row(modifier = Modifier.fillMaxWidth()) {
            weekDays.forEach { date ->
                if (date == null || YearMonth.from(date) != displayedMonth) {
                    Spacer(Modifier.weight(1f).height(34.dp))
                } else {
                    val isToday = date == asOfDate
                    val isSelected = date == selectedDate
                    val deadlineSpan = ScheduleDateLogic.milestoneSpanOnDate(monthSpans, date)
                    val dotColor: Color? = when {
                        deadlineSpan != null && deadlineSpan.isLive && deadlineSpan.item.flameLevel != FlameLevel.NONE ->
                            deadlineSpan.item.flameLevel.accentColor()
                        deadlineSpan != null ->
                            deadlineSpan.item.primaryCategory.accentColor()
                        else -> null
                    }

                    Column(
                        modifier = Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(8.dp))
                            .clickable { onSelectDate(date) }
                            .padding(vertical = 2.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Box(
                            modifier = Modifier
                                .size(24.dp)
                                .clip(CircleShape)
                                .background(
                                    when {
                                        isSelected -> MaterialTheme.colorScheme.primary
                                        isToday -> MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.65f)
                                        else -> Color.Transparent
                                    },
                                )
                                .let { mod ->
                                    if (isToday && !isSelected) {
                                        mod.border(1.dp, MaterialTheme.colorScheme.primary, CircleShape)
                                    } else mod
                                },
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = date.dayOfMonth.toString(),
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = if (isToday || isSelected) FontWeight.Bold else FontWeight.Normal,
                                color = when {
                                    isSelected -> MaterialTheme.colorScheme.onPrimary
                                    isToday -> MaterialTheme.colorScheme.primary
                                    else -> MaterialTheme.colorScheme.onSurface
                                },
                            )
                        }
                        Spacer(Modifier.height(2.dp))
                        Box(
                            modifier = Modifier
                                .size(4.dp)
                                .clip(CircleShape)
                                .background(dotColor ?: Color.Transparent),
                        )
                    }
                }
            }
        }

        // 第 2 层：本周连续半透明时间色带（呼应手绘稿荧光涂抹区间，最多 3 条永不重叠）
        if (weekSpans.isNotEmpty()) {
            Spacer(Modifier.height(2.dp))
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                weekSpans.forEach { span ->
                    val bandColor = if (span.isLive && span.item.flameLevel != FlameLevel.NONE) {
                        span.item.flameLevel.accentColor().copy(alpha = 0.55f)
                    } else {
                        span.item.primaryCategory.accentColor().copy(alpha = 0.36f)
                    }
                    Row(modifier = Modifier.fillMaxWidth().height(4.dp)) {
                        weekDays.forEach { date ->
                            val active = date != null && date >= span.startDate && date <= span.endDate
                            val isRawStart = date != null && date == span.rawStartDate
                            val isRawEnd = date != null && date == span.rawEndDate
                            val shape = RoundedCornerShape(
                                topStart = if (isRawStart) 4.dp else 0.dp,
                                bottomStart = if (isRawStart) 4.dp else 0.dp,
                                topEnd = if (isRawEnd) 4.dp else 0.dp,
                                bottomEnd = if (isRawEnd) 4.dp else 0.dp,
                            )
                            Box(
                                modifier = Modifier
                                    .weight(1f)
                                    .height(4.dp)
                                    .padding(
                                        start = if (isRawStart) 2.dp else 0.dp,
                                        end = if (isRawEnd) 2.dp else 0.dp,
                                    )
                                    .clip(shape)
                                    .background(if (active) bandColor else Color.Transparent),
                            )
                        }
                    }
                }
            }
            Spacer(Modifier.height(2.dp))
        }
    }
}

@Composable
private fun MonthStepButton(
    symbol: String,
    onClick: () -> Unit,
) {
    Box(
        modifier = Modifier
            .size(28.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.7f))
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = symbol,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.onSurface,
        )
    }
}

internal fun buildCalendarWeeks(month: YearMonth): List<List<LocalDate?>> {
    val firstDay = month.atDay(1)
    val leadingBlanks = (firstDay.dayOfWeek.value - DayOfWeek.MONDAY.value + 7) % 7
    val totalDays = month.lengthOfMonth()
    val cells = mutableListOf<LocalDate?>()
    repeat(leadingBlanks) { cells += null }
    for (d in 1..totalDays) {
        cells += month.atDay(d)
    }
    while (cells.size % 7 != 0) {
        cells += null
    }
    return cells.chunked(7)
}
