package campus.app.core.network

import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.ContestTier
import campus.app.core.model.FlameLevel
import campus.app.core.model.LiveNodeOrigin
import campus.app.core.model.NationalCrossCheck
import campus.app.core.model.ObservedHistoryBlock
import campus.app.core.model.ObservedYearRecord
import campus.app.core.model.ScheduleCategory
import campus.app.core.model.ScheduleDetail
import campus.app.core.model.ScheduleItem
import campus.app.core.model.ScheduleLiveNode
import campus.app.core.model.SchedulePage
import campus.app.core.model.SchedulePolicy
import campus.app.core.model.ScheduleQQGroup
import campus.app.core.model.ScheduleRegistration
import campus.app.core.model.ScheduleRelatedNotice
import campus.app.core.model.ScheduleSourceKind
import campus.app.core.model.ScheduleTypicalSpan
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * 个性化日程表严格 JSON 映射器，与后端 `schedule/schemas.py` 一一对应。
 * 必填字段缺失或类型不符一律返回 null，不静默拼凑假数据。
 */
object ScheduleMappers {

    fun page(json: JsonObject): SchedulePage? {
        val asOf = strictStr(json, "as_of")?.takeIf { it.isNotBlank() } ?: return null
        val userPrefs = strictCategoryList(json, "user_preferences") ?: return null
        val applied = strictCategoryList(json, "categories_applied") ?: return null
        val urgent = strictStringList(json, "urgent_items") ?: return null
        val rawItems = json["items"] as? JsonArray ?: return null
        val items = mutableListOf<ScheduleItem>()
        for (el in rawItems) {
            val obj = el as? JsonObject ?: return null
            items += item(obj) ?: return null
        }
        return SchedulePage(
            asOf = asOf,
            userPreferences = userPrefs,
            categoriesApplied = applied,
            urgentItems = urgent,
            items = items,
        )
    }

    fun item(json: JsonObject): ScheduleItem? {
        val contestId = strictStr(json, "contest_id")?.takeIf { it.isNotBlank() } ?: return null
        val name = strictStr(json, "name")?.takeIf { it.isNotBlank() } ?: return null
        val shortName = strictStr(json, "short_name")?.takeIf { it.isNotBlank() } ?: return null
        val categories = strictCategoryList(json, "categories") ?: return null
        if (categories.isEmpty()) return null
        val stars = optInt(json, "stars") ?: return null
        val tier = ContestTier.from(strictStr(json, "tier")) ?: return null
        val userNote = optStr(json, "user_note") ?: return null
        val overview = strictStr(json, "overview") ?: return null
        val policyObj = json.obj("policy") ?: return null
        val policy = policy(policyObj) ?: return null
        val regObj = json.obj("registration_and_team") ?: return null
        val registration = registration(regObj) ?: return null
        val scheduleSource = ScheduleSourceKind.from(strictStr(json, "schedule_source")) ?: return null
        val editionLabel = optStr(json, "edition_label") ?: return null
        val flameLevel = FlameLevel.from(strictStr(json, "flame_level")) ?: return null
        val nextDeadlineAt = optStr(json, "next_deadline_at") ?: return null
        val nextDeadlineLabel = optStr(json, "next_deadline_label") ?: return null
        val daysUntilDeadline = optInt(json, "days_until_deadline") ?: return null
        val anchorMonth = strictInt(json, "primary_anchor_month") ?: return null
        val pastPeriodSummary = strictStr(json, "past_period_summary") ?: return null
        val keyNodesSummary = strictStr(json, "key_nodes_summary") ?: return null

        val rawLiveNodes = json["live_nodes"] as? JsonArray ?: return null
        val liveNodes = mutableListOf<ScheduleLiveNode>()
        for (el in rawLiveNodes) {
            val obj = el as? JsonObject ?: return null
            liveNodes += liveNode(obj) ?: return null
        }

        val rawSpans = json["typical_spans"] as? JsonArray ?: return null
        val spans = mutableListOf<ScheduleTypicalSpan>()
        for (el in rawSpans) {
            val obj = el as? JsonObject ?: return null
            spans += typicalSpan(obj) ?: return null
        }

        val homepageUrl = strictStr(json, "homepage_url") ?: return null
        val noticeBoardUrl = strictStr(json, "notice_board_url") ?: return null

        val rawGroups = json["qq_groups"] as? JsonArray ?: return null
        val qqGroups = mutableListOf<ScheduleQQGroup>()
        for (el in rawGroups) {
            val obj = el as? JsonObject ?: return null
            qqGroups += qqGroup(obj) ?: return null
        }

        val tips = strictStringList(json, "tips") ?: return null
        val relatedNoticeCount = strictInt(json, "related_notice_count") ?: return null
        val latestNoticeId = optStr(json, "latest_notice_id") ?: return null
        val relatedPostCount = strictInt(json, "related_post_count") ?: return null

        return ScheduleItem(
            contestId = contestId,
            name = name,
            shortName = shortName,
            categories = categories,
            stars = stars.value,
            tier = tier,
            userNote = userNote.value,
            overview = overview,
            policy = policy,
            registrationAndTeam = registration,
            scheduleSource = scheduleSource,
            editionLabel = editionLabel.value,
            flameLevel = flameLevel,
            nextDeadlineAt = nextDeadlineAt.value,
            nextDeadlineLabel = nextDeadlineLabel.value,
            daysUntilDeadline = daysUntilDeadline.value,
            primaryAnchorMonth = anchorMonth,
            pastPeriodSummary = pastPeriodSummary,
            keyNodesSummary = keyNodesSummary,
            liveNodes = liveNodes,
            typicalSpans = spans,
            homepageUrl = homepageUrl,
            noticeBoardUrl = noticeBoardUrl,
            qqGroups = qqGroups,
            tips = tips,
            relatedNoticeCount = relatedNoticeCount,
            latestNoticeId = latestNoticeId.value,
            relatedPostCount = relatedPostCount,
        )
    }

    fun detail(json: JsonObject): ScheduleDetail? {
        val base = item(json) ?: return null
        val observedObj = when (val raw = json["observed_history"]) {
            null, is JsonNull -> null
            is JsonObject -> raw
            else -> return null
        }
        val rawRelated = json["related_notices"] as? JsonArray ?: return null
        val related = mutableListOf<ScheduleRelatedNotice>()
        for (el in rawRelated) {
            val obj = el as? JsonObject ?: return null
            related += relatedNotice(obj) ?: return null
        }
        val archiveGuide = json.obj("archive_guide") ?: return null
        val pastMaterialsNote = archiveGuide.str("past_materials_note")?.takeIf { it.isNotBlank() }

        return ScheduleDetail(
            item = base,
            observedHistoryBlocks = parseObservedHistory(observedObj),
            relatedNotices = related,
            pastMaterialsNote = pastMaterialsNote,
        )
    }

    private fun policy(json: JsonObject): SchedulePolicy? {
        val status = ContestBadgeStatus.from(strictStr(json, "status")) ?: return null
        val summary = strictStr(json, "bonus_summary") ?: return null
        val disclaimer = strictStr(json, "disclaimer") ?: return null
        return SchedulePolicy(status = status, bonusSummary = summary, disclaimer = disclaimer)
    }

    private fun registration(json: JsonObject): ScheduleRegistration? {
        val teamSize = strictStr(json, "team_size") ?: return null
        val mode = strictStr(json, "registration_mode") ?: return null
        val prereq = strictStr(json, "prerequisites") ?: return null
        return ScheduleRegistration(teamSize = teamSize, registrationMode = mode, prerequisites = prereq)
    }

    private fun liveNode(json: JsonObject): ScheduleLiveNode? {
        val stage = strictStr(json, "stage")?.takeIf { it.isNotBlank() } ?: return null
        val stageType = strictStr(json, "stage_type")?.takeIf { it.isNotBlank() } ?: return null
        val trackKey = strictStr(json, "track_key")?.takeIf { it.isNotBlank() } ?: return null
        val startAt = optStr(json, "start_at") ?: return null
        val endAt = optStr(json, "end_at") ?: return null
        val isActive = strictBool(json, "is_active") ?: return null
        val daysLeft = optInt(json, "days_left") ?: return null
        val origin = LiveNodeOrigin.from(strictStr(json, "source_origin")) ?: return null
        val noticeId = optStr(json, "source_notice_id") ?: return null
        val quote = strictStr(json, "evidence_quote") ?: return null
        return ScheduleLiveNode(
            stage = stage,
            stageType = stageType,
            trackKey = trackKey,
            startAt = startAt.value,
            endAt = endAt.value,
            isActive = isActive,
            daysLeft = daysLeft.value,
            sourceOrigin = origin,
            sourceNoticeId = noticeId.value,
            evidenceQuote = quote,
        )
    }

    private fun typicalSpan(json: JsonObject): ScheduleTypicalSpan? {
        val label = strictStr(json, "label") ?: return null
        val start = strictStr(json, "start_mmdd") ?: return null
        val end = strictStr(json, "end_mmdd") ?: return null
        val kind = strictStr(json, "kind") ?: return null
        return ScheduleTypicalSpan(label = label, startMmdd = start, endMmdd = end, kind = kind)
    }

    private fun qqGroup(json: JsonObject): ScheduleQQGroup? {
        val name = strictStr(json, "name") ?: return null
        val qq = strictStr(json, "qq") ?: return null
        return ScheduleQQGroup(name = name, qq = qq)
    }

    private fun relatedNotice(json: JsonObject): ScheduleRelatedNotice? {
        val id = strictStr(json, "notice_id")?.takeIf { it.isNotBlank() } ?: return null
        val title = strictStr(json, "title") ?: return null
        val publishedAt = optStr(json, "published_at") ?: return null
        val sourceName = strictStr(json, "source_name") ?: return null
        val sourceUrl = strictStr(json, "source_url") ?: return null
        return ScheduleRelatedNotice(
            noticeId = id,
            title = title,
            publishedAt = publishedAt.value,
            sourceName = sourceName,
            sourceUrl = sourceUrl,
        )
    }

    /** 兼容单轨与双轨（如 N09 含 iot_national + iot_school_creative）两种 observed_history 结构。 */
    fun parseObservedHistory(raw: JsonObject?): List<ObservedHistoryBlock> {
        if (raw == null) return emptyList()
        if ("observed_years" in raw || "observed_pattern" in raw) {
            return listOfNotNull(parseSingleHistoryBlock(null, raw))
        }
        val labels = mapOf(
            "iot_national" to "全国大学生物联网设计竞赛（国赛）",
            "iot_school_creative" to "中南大学物联网创意赛（校赛）",
        )
        return raw.entries.mapNotNull { (key, value) ->
            val sub = value as? JsonObject ?: return@mapNotNull null
            parseSingleHistoryBlock(labels[key] ?: key, sub)
        }
    }

    private fun parseSingleHistoryBlock(label: String?, obj: JsonObject): ObservedHistoryBlock? {
        val pattern = obj.str("observed_pattern").orEmpty()
        val years = obj.objList("observed_years").mapNotNull { row ->
            val year = row.int("year") ?: return@mapNotNull null
            val notice = row.str("notice")
            val nodesObj = row.obj("nodes")
            val pairs = nodesObj?.entries?.mapNotNull { (k, v) ->
                val text = (v as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                k to text
            }.orEmpty()
            ObservedYearRecord(year = year, noticeDate = notice, nodes = pairs)
        }
        val ccObj = obj.obj("national_cross_check")
        val crossCheck = ccObj?.let { cc ->
            val stages = cc.objList("national").mapNotNull { st ->
                val stage = st.str("stage") ?: return@mapNotNull null
                val date = st.str("date") ?: return@mapNotNull null
                stage to date
            }
            NationalCrossCheck(
                verified = cc.str("verified"),
                source = cc.str("source"),
                stages = stages,
                note = cc.str("note"),
            )
        }
        val correction = obj.str("correction_note")?.takeIf { it.isNotBlank() }
        if (pattern.isBlank() && years.isEmpty() && crossCheck == null) return null
        return ObservedHistoryBlock(
            label = label,
            pattern = pattern,
            observedYears = years,
            crossCheck = crossCheck,
            correctionNote = correction,
        )
    }

    private data class Opt<T>(val value: T?)

    private fun strictStr(json: JsonObject, key: String): String? {
        val p = json[key] as? JsonPrimitive ?: return null
        return if (p.isString) p.content else null
    }

    private fun optStr(json: JsonObject, key: String): Opt<String>? {
        val el = json[key] ?: return Opt(null)
        if (el is JsonNull) return Opt(null)
        val p = el as? JsonPrimitive ?: return null
        return if (p.isString) Opt(p.content) else null
    }

    private fun strictInt(json: JsonObject, key: String): Int? {
        val p = json[key] as? JsonPrimitive ?: return null
        if (p.isString) return null
        return p.content.toIntOrNull()
    }

    private fun optInt(json: JsonObject, key: String): Opt<Int>? {
        val el = json[key] ?: return Opt(null)
        if (el is JsonNull) return Opt(null)
        val p = el as? JsonPrimitive ?: return null
        if (p.isString) return null
        return p.content.toIntOrNull()?.let { Opt(it) }
    }

    private fun strictBool(json: JsonObject, key: String): Boolean? {
        val p = json[key] as? JsonPrimitive ?: return null
        if (p.isString) return null
        return when (p.content) {
            "true" -> true
            "false" -> false
            else -> null
        }
    }

    private fun strictStringList(json: JsonObject, key: String): List<String>? {
        val arr = json[key] as? JsonArray ?: return null
        val out = mutableListOf<String>()
        for (el in arr) {
            val p = el as? JsonPrimitive ?: return null
            if (!p.isString) return null
            out += p.content
        }
        return out
    }

    private fun strictCategoryList(json: JsonObject, key: String): List<ScheduleCategory>? {
        val raw = strictStringList(json, key) ?: return null
        val out = mutableListOf<ScheduleCategory>()
        for (wire in raw) {
            out += ScheduleCategory.from(wire) ?: return null
        }
        return out
    }
}
