package campus.app.core.model

import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/** 个性化日程表三色偏好分类（与后端 Q4 枚举完全一致）。 */
enum class ScheduleCategory(val wire: String, val label: String) {
    BENEFIT("benefit", "性价比"),
    PROFESSIONAL("professional", "本专业能力"),
    BROAD("broad", "跨学科"),
    ;

    companion object {
        val defaultOrder: List<ScheduleCategory> = listOf(BENEFIT, PROFESSIONAL, BROAD)

        fun from(wire: String?): ScheduleCategory? = when (wire) {
            "benefit" -> BENEFIT
            "professional" -> PROFESSIONAL
            "broad" -> BROAD
            else -> null
        }

        /** 将问卷 Q4 选项 ID 映射为三类竞赛偏好。 */
        fun fromQ4OptionIds(optionIds: Collection<String>): List<ScheduleCategory> {
            if ("q4_4" in optionIds) return emptyList()
            val result = mutableListOf<ScheduleCategory>()
            if ("q4_1" in optionIds) result += BENEFIT
            if ("q4_2" in optionIds) result += PROFESSIONAL
            if ("q4_3" in optionIds) result += BROAD
            return result
        }
    }
}

enum class ContestTier(val wire: String) {
    FEATURED("featured"),
    STANDARD("standard"),
    ;

    companion object {
        fun from(wire: String?): ContestTier? = when (wire) {
            "featured" -> FEATURED
            "standard" -> STANDARD
            else -> null
        }
    }
}

enum class ScheduleSourceKind(val wire: String, val label: String) {
    LIVE_LLM("live_llm", "实时抓取"),
    LIVE_REGEX("live_regex", "正文识别"),
    HISTORICAL_BASELINE("historical_baseline", "往届参考"),
    ;

    val isLive: Boolean get() = this != HISTORICAL_BASELINE

    companion object {
        fun from(wire: String?): ScheduleSourceKind? = when (wire) {
            "live_llm" -> LIVE_LLM
            "live_regex" -> LIVE_REGEX
            "historical_baseline" -> HISTORICAL_BASELINE
            else -> null
        }
    }
}

/** 火焰紧急度分级：仅当届真实抓取且未结束时触发，严禁由往届基线触发。 */
enum class FlameLevel(val wire: String, val rank: Int) {
    INTENSE("intense", 3),
    MEDIUM("medium", 2),
    MILD("mild", 1),
    NONE("none", 0),
    ;

    val isUrgent: Boolean get() = this == INTENSE || this == MEDIUM

    companion object {
        fun from(wire: String?): FlameLevel? = when (wire) {
            "intense" -> INTENSE
            "medium" -> MEDIUM
            "mild" -> MILD
            "none" -> NONE
            else -> null
        }

        fun compute(
            source: ScheduleSourceKind,
            daysUntilDeadline: Int?,
            hasOngoingLiveWindow: Boolean,
        ): FlameLevel {
            if (!source.isLive) return NONE
            if (daysUntilDeadline != null) {
                return when {
                    daysUntilDeadline in 0..7 -> INTENSE
                    daysUntilDeadline in 8..21 -> MEDIUM
                    daysUntilDeadline > 21 -> MILD
                    else -> if (hasOngoingLiveWindow) MILD else NONE
                }
            }
            return if (hasOngoingLiveWindow) MILD else NONE
        }
    }
}

enum class LiveNodeOrigin(val wire: String, val label: String) {
    MANUAL_OVERRIDE("manual_override", "人工核验"),
    CAMPUS_OFFICIAL("campus_official", "校内通知"),
    CONTEST_OFFICIAL("contest_official", "赛事官网"),
    LIVE_REGEX("live_regex", "正文识别"),
    ;

    companion object {
        fun from(wire: String?): LiveNodeOrigin? = when (wire) {
            "manual_override" -> MANUAL_OVERRIDE
            "campus_official" -> CAMPUS_OFFICIAL
            "contest_official" -> CONTEST_OFFICIAL
            "live_regex" -> LIVE_REGEX
            else -> null
        }
    }
}

data class SchedulePolicy(
    val status: ContestBadgeStatus,
    val bonusSummary: String,
    val disclaimer: String,
)

data class ScheduleRegistration(
    val teamSize: String,
    val registrationMode: String,
    val prerequisites: String,
)

data class ScheduleLiveNode(
    val stage: String,
    val stageType: String,
    val trackKey: String,
    val startAt: String?,
    val endAt: String?,
    val isActive: Boolean,
    val daysLeft: Int?,
    val sourceOrigin: LiveNodeOrigin,
    val sourceNoticeId: String?,
    val evidenceQuote: String,
)

data class ScheduleTypicalSpan(
    val label: String,
    val startMmdd: String,
    val endMmdd: String,
    val kind: String,
)

data class ScheduleQQGroup(
    val name: String,
    val qq: String,
)

data class ScheduleItem(
    val contestId: String,
    val name: String,
    val shortName: String,
    val categories: List<ScheduleCategory>,
    val stars: Int?,
    val tier: ContestTier,
    val userNote: String?,
    val overview: String,
    val policy: SchedulePolicy,
    val registrationAndTeam: ScheduleRegistration,
    val scheduleSource: ScheduleSourceKind,
    val editionLabel: String?,
    val flameLevel: FlameLevel,
    val nextDeadlineAt: String?,
    val nextDeadlineLabel: String?,
    val daysUntilDeadline: Int?,
    val primaryAnchorMonth: Int,
    val pastPeriodSummary: String,
    val keyNodesSummary: String,
    val liveNodes: List<ScheduleLiveNode>,
    val typicalSpans: List<ScheduleTypicalSpan>,
    val homepageUrl: String,
    val noticeBoardUrl: String,
    val qqGroups: List<ScheduleQQGroup>,
    val tips: List<String>,
    val relatedNoticeCount: Int,
    val latestNoticeId: String?,
    val relatedPostCount: Int,
) {
    val primaryCategory: ScheduleCategory
        get() = categories.firstOrNull() ?: ScheduleCategory.PROFESSIONAL

    val isStarred: Boolean
        get() = stars != null
}

data class SchedulePage(
    val asOf: String,
    val userPreferences: List<ScheduleCategory>,
    val categoriesApplied: List<ScheduleCategory>,
    val urgentItems: List<String>,
    val items: List<ScheduleItem>,
)

data class ScheduleRelatedNotice(
    val noticeId: String,
    val title: String,
    val publishedAt: String?,
    val sourceName: String,
    val sourceUrl: String,
)

data class ObservedYearRecord(
    val year: Int,
    val noticeDate: String?,
    val nodes: List<Pair<String, String>>,
)

data class NationalCrossCheck(
    val verified: String?,
    val source: String?,
    val stages: List<Pair<String, String>>,
    val note: String?,
)

data class ObservedHistoryBlock(
    val label: String?,
    val pattern: String,
    val observedYears: List<ObservedYearRecord>,
    val crossCheck: NationalCrossCheck?,
    val correctionNote: String?,
)

data class ScheduleDetail(
    val item: ScheduleItem,
    val observedHistoryBlocks: List<ObservedHistoryBlock>,
    val relatedNotices: List<ScheduleRelatedNotice>,
    val pastMaterialsNote: String?,
)

/** 日程主视图模式（抬升至导航状态保存，跨页返回与旋转不丢失）。 */
enum class ScheduleViewMode(val label: String, val wire: String) {
    TIMELINE("时间轴", "timeline"),
    CALENDAR("日历", "calendar"),
    ;

    companion object {
        fun from(wire: String?): ScheduleViewMode =
            entries.firstOrNull { it.wire == wire } ?: TIMELINE
    }
}

/**
 * 个性化日程表视图状态：由 AppRoot 统一通过 Saver 持久化，
 * 仅在真正切号或退出登录时重置，旋转重建与跨页返回均保持原状（含选中日期与展开项）。
 */
data class ScheduleUiQuery(
    val mode: ScheduleViewMode = ScheduleViewMode.TIMELINE,
    /** null 表示未做临时筛选，跟随问卷 Q4 默认偏好；非 null 表示临时选中的分类子集（允许为空集）。 */
    val customCategories: Set<ScheduleCategory>? = null,
    val starredOnly: Boolean = false,
    /** 日历当前查看的月份（YYYY-MM），null 表示跟随当前月份。 */
    val calendarMonthIso: String? = null,
    /** 日历当前选中的日期（YYYY-MM-DD），null 表示查看全月。 */
    val selectedDateIso: String? = null,
    /** 当前展开的竞赛卡片键（如 urgent_A08 / tl_A08 / cal_A08）。 */
    val expandedKey: String? = null,
)

/**
 * 日历单月内的赛事区间投影：
 * - [startDate]/[endDate] 为当月绘制裁剪边界；
 * - [rawStartDate]/[rawEndDate] 为裁剪前的真实起止日期，关键节点圆点严格对齐真实日期而非月末裁边。
 */
data class CalendarContestSpan(
    val item: ScheduleItem,
    val label: String,
    val startDate: LocalDate,
    val endDate: LocalDate,
    val rawStartDate: LocalDate = startDate,
    val rawEndDate: LocalDate = endDate,
    val isLive: Boolean,
    val isMilestone: Boolean,
) {
    val isClippedStart: Boolean get() = startDate > rawStartDate
    val isClippedEnd: Boolean get() = endDate < rawEndDate
}

/** 日历单日或全月聚合后的一条竞赛展示项，明确保留所选区间是否为纯往届参考。 */
data class CalendarDisplayEntry(
    val item: ScheduleItem,
    val stageSummary: String,
    val isHistoricalPreviewOnly: Boolean,
)

object ScheduleDateLogic {

    val BEIJING_ZONE: ZoneId = ZoneId.of("Asia/Shanghai")

    fun parseBeijingDate(iso: String?): LocalDate? {
        if (iso.isNullOrBlank()) return null
        return runCatching {
            OffsetDateTime.parse(iso).atZoneSameInstant(BEIJING_ZONE).toLocalDate()
        }.getOrElse {
            runCatching { LocalDate.parse(iso.take(10)) }.getOrNull()
        }
    }

    fun parseAsOfDate(asOfIso: String?): LocalDate =
        parseBeijingDate(asOfIso) ?: LocalDate.now(BEIJING_ZONE)

    fun parseMmdd(mmdd: String, year: Int): LocalDate? {
        val parts = mmdd.split("-")
        if (parts.size != 2) return null
        val month = parts[0].toIntOrNull() ?: return null
        val day = parts[1].toIntOrNull() ?: return null
        if (month !in 1..12) return null
        val maxDay = YearMonth.of(year, month).lengthOfMonth()
        return LocalDate.of(year, month, day.coerceIn(1, maxDay))
    }

    /** 将一项赛事投影到目标 [month] 的有效区间列表（优先使用真实 liveNodes，回退到 typicalSpans）。 */
    fun spansForMonth(item: ScheduleItem, month: YearMonth): List<CalendarContestSpan> {
        val monthStart = month.atDay(1)
        val monthEnd = month.atEndOfMonth()
        val result = mutableListOf<CalendarContestSpan>()

        if (item.liveNodes.isNotEmpty()) {
            for (node in item.liveNodes) {
                val start = parseBeijingDate(node.startAt)
                val end = parseBeijingDate(node.endAt)
                val effectiveStart = start ?: end ?: continue
                val effectiveEnd = end ?: start ?: continue
                if (effectiveEnd < monthStart || effectiveStart > monthEnd) continue
                result += CalendarContestSpan(
                    item = item,
                    label = node.stage,
                    startDate = maxOf(effectiveStart, monthStart),
                    endDate = minOf(effectiveEnd, monthEnd),
                    rawStartDate = effectiveStart,
                    rawEndDate = effectiveEnd,
                    isLive = true,
                    isMilestone = start == null || effectiveStart == effectiveEnd,
                )
            }
            if (result.isNotEmpty()) return result
        }

        val candidateYears = listOf(month.year - 1, month.year)
        for (span in item.typicalSpans) {
            for (startYear in candidateYears) {
                val rawStart = parseMmdd(span.startMmdd, startYear) ?: continue
                var rawEnd = parseMmdd(span.endMmdd, startYear) ?: continue
                if (rawEnd < rawStart) {
                    rawEnd = parseMmdd(span.endMmdd, startYear + 1) ?: continue
                }
                if (rawEnd < monthStart || rawStart > monthEnd) continue
                val clippedStart = maxOf(rawStart, monthStart)
                val clippedEnd = minOf(rawEnd, monthEnd)
                val duplicate = result.any {
                    it.label == span.label && it.startDate == clippedStart && it.endDate == clippedEnd
                }
                if (!duplicate) {
                    result += CalendarContestSpan(
                        item = item,
                        label = span.label,
                        startDate = clippedStart,
                        endDate = clippedEnd,
                        rawStartDate = rawStart,
                        rawEndDate = rawEnd,
                        isLive = false,
                        isMilestone = ChronoUnit.DAYS.between(rawStart, rawEnd) <= 2,
                    )
                }
            }
        }
        return result
    }

    /** 判断某日是否存在真实节点/截止圆点（严格匹配未裁剪的 rawEndDate，绝不把月末裁边当成节点）。 */
    fun milestoneSpanOnDate(monthSpans: List<CalendarContestSpan>, date: LocalDate): CalendarContestSpan? =
        monthSpans.firstOrNull { it.rawEndDate == date && (it.isLive || it.isMilestone) }

    /** 将目标月/日命中的区间聚合成卡片项，明确区分当届实时区间与纯往届参考区间。 */
    fun aggregateCalendarEntries(
        monthSpans: List<CalendarContestSpan>,
        selectedDate: LocalDate?,
    ): List<CalendarDisplayEntry> {
        val filtered = if (selectedDate != null) {
            monthSpans.filter { selectedDate >= it.startDate && selectedDate <= it.endDate }
        } else {
            monthSpans
        }
        return filtered.groupBy { it.item.contestId }
            .values
            .map { group ->
                val item = group.first().item
                val labels = group.map { it.label }.distinct().joinToString(" · ")
                val isHistoricalOnly = group.none { it.isLive }
                CalendarDisplayEntry(
                    item = item,
                    stageSummary = labels,
                    isHistoricalPreviewOnly = isHistoricalOnly,
                )
            }
            .sortedWith(
                compareBy<CalendarDisplayEntry> { it.isHistoricalPreviewOnly }
                    .thenComparator { a, b -> itemComparator.compare(a.item, b.item) },
            )
    }

    /** 计算从 [baseDate] 所在月份起滚动 12 个月顺序（如 12月, 1月, ..., 11月）。 */
    fun rollingTwelveMonths(baseDate: LocalDate): List<YearMonth> {
        val start = YearMonth.from(baseDate)
        return (0 until 12).map { start.plusMonths(it.toLong()) }
    }

    /** 同月内排序：高火焰优先 → 高星级优先 → 名称稳定排序。 */
    val itemComparator: Comparator<ScheduleItem> = Comparator { a, b ->
        val flameCmp = b.flameLevel.rank.compareTo(a.flameLevel.rank)
        if (flameCmp != 0) return@Comparator flameCmp
        val starA = a.stars ?: 0
        val starB = b.stars ?: 0
        val starCmp = starB.compareTo(starA)
        if (starCmp != 0) return@Comparator starCmp
        val dlA = a.daysUntilDeadline ?: Int.MAX_VALUE
        val dlB = b.daysUntilDeadline ?: Int.MAX_VALUE
        val dlCmp = dlA.compareTo(dlB)
        if (dlCmp != 0) return@Comparator dlCmp
        a.contestId.compareTo(b.contestId)
    }

    /** 格式化收起态右侧精简时间标签。 */
    fun compactDateLabel(item: ScheduleItem): String {
        val days = item.daysUntilDeadline
        if (item.scheduleSource.isLive && days != null && days >= 0) {
            val shortDate = parseBeijingDate(item.nextDeadlineAt)?.let { "${it.monthValue}/${it.dayOfMonth}" }
            return when {
                days == 0 -> if (shortDate != null) "今天截止 · $shortDate" else "今天截止"
                days <= 7 -> if (shortDate != null) "剩 ${days} 天 · $shortDate" else "剩 ${days} 天"
                days <= 21 -> if (shortDate != null) "${shortDate} 截 · 剩${days}天" else "剩 ${days} 天"
                shortDate != null -> "$shortDate 截止"
                else -> "进行中"
            }
        }
        val activeLive = item.liveNodes.firstOrNull { it.isActive }
        if (item.scheduleSource.isLive && activeLive != null) {
            return "${activeLive.stage} · 进行中"
        }
        val month = item.primaryAnchorMonth.coerceIn(1, 12)
        return "往届约 ${month} 月"
    }
}
