package campus.app.core.ui

import campus.app.core.model.OpenState
import campus.app.core.model.TimeWindowRow
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/**
 * 时间显示。
 *
 * 后端给的是 ISO 8601 日期（YYYY-MM-DD）或带时区时刻（...T HH:mm +08:00），
 * 界面统一显示北京时间。**只做格式转换，不做"是否已截止"的推算**：
 * 截止状态由后端给的 state / date_labels 决定。
 */
object DateDisplay {

    private val datePattern = Regex("""^(\d{4})-(\d{2})-(\d{2})$""")
    private val dateTimePattern = Regex("""^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})""")

    /** "2026-11-08" → "2026年11月8日"；"2026-11-12T17:00:00+08:00" → "2026年11月12日 17:00"。 */
    fun format(raw: String?): String? {
        val value = raw?.trim().orEmpty()
        if (value.isEmpty()) return null
        datePattern.matchEntire(value)?.let { match ->
            val (year, month, day) = match.destructured
            return "${year}年${month.toInt()}月${day.toInt()}日"
        }
        dateTimePattern.find(value)?.let { match ->
            val (year, month, day, hour, minute) = match.destructured
            return "${year}年${month.toInt()}月${day.toInt()}日 ${hour}:${minute}"
        }
        return value
    }

    /** 卡片简短日期："2026-11-29" 或 "2026-11-29T17:00:00+08:00" → "11-29"。 */
    fun shortMonthDayDash(raw: String?): String? {
        val value = raw?.trim().orEmpty()
        if (value.isEmpty()) return null
        datePattern.matchEntire(value)?.let { m ->
            val (_, month, day) = m.destructured
            return "$month-$day"
        }
        dateTimePattern.find(value)?.let { m ->
            val (_, month, day) = m.destructured
            return "$month-$day"
        }
        return value
    }

    /** 卡片截止短标："2026-12-03T17:00:00+08:00" → "12/03"。 */
    fun shortMonthDaySlash(raw: String?): String? =
        shortMonthDayDash(raw)?.replace('-', '/')

    /**
     * 卡片上的截止提示。严格以服务端 openState 与 closesAt 为准，绝不凭本机时间自行推断。
     */
    fun cardDeadline(openState: OpenState, closesAt: String?): String? = when {
        openState == OpenState.CLOSED -> "已截止"
        !closesAt.isNullOrBlank() -> "${shortMonthDaySlash(closesAt)} 截止"
        else -> null
    }

    /** 详情页截止提示：有精确时刻时保留到分钟，已截止明确标明。 */
    fun detailDeadline(openState: OpenState, closesAt: String?): String? {
        val formatted = format(closesAt)
        return when {
            openState == OpenState.CLOSED && formatted != null -> "已截止（$formatted）"
            openState == OpenState.CLOSED -> "已截止"
            formatted != null -> "截止时间：$formatted"
            else -> null
        }
    }

    /** 发布时间：日期显示到日，带时刻显示到分钟。 */
    fun published(raw: String?): String = format(raw) ?: "发布时间未知"

    private val beijingZone: ZoneId = ZoneId.of("Asia/Shanghai")
    private val monthDayTimeFmt: DateTimeFormatter = DateTimeFormatter.ofPattern("MM-dd HH:mm")
    private val fullDateTimeFmt: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")

    /**
     * 社区发帖/评论时间：将服务端 ISO-8601（含 UTC Z 或 +08:00）转为北京时间，
     * 近期显示相对时间（刚刚 / X分钟前 / X小时前），较早显示月日或完整日期。
     */
    fun communityTime(raw: String?, now: Instant = Instant.now()): String {
        val value = raw?.trim().orEmpty()
        if (value.isEmpty()) return ""
        val instant = runCatching { OffsetDateTime.parse(value).toInstant() }
            .recoverCatching { Instant.parse(value) }
            .getOrNull() ?: return format(value) ?: value

        val minutes = ChronoUnit.MINUTES.between(instant, now)
        if (minutes in 0..0) return "刚刚"
        if (minutes in 1..59) return "${minutes}分钟前"
        val hours = ChronoUnit.HOURS.between(instant, now)
        if (hours in 1..23) return "${hours}小时前"

        val zoned = instant.atZone(beijingZone)
        val nowZoned = now.atZone(beijingZone)
        return if (zoned.year == nowZoned.year) {
            monthDayTimeFmt.format(zoned)
        } else {
            fullDateTimeFmt.format(zoned)
        }
    }

    /** 时间窗口的起止描述，保留原文明示的单端与精度。 */
    fun window(w: TimeWindowRow): String {
        val start = format(w.start)
        val end = format(w.end)
        return when {
            w.explicitLongTerm -> "长期有效"
            start != null && end != null -> "$start 至 $end"
            end != null -> "截至 $end"
            start != null -> "自 $start"
            w.verified -> "时间未注明"
            else -> "时间待确认"
        }
    }
}
