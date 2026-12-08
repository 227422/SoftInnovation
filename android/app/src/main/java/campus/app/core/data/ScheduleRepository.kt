package campus.app.core.data

import android.content.Context
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.ContestTier
import campus.app.core.model.FlameLevel
import campus.app.core.model.LiveNodeOrigin
import campus.app.core.model.ObservedHistoryBlock
import campus.app.core.model.ScheduleCategory
import campus.app.core.model.ScheduleDateLogic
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
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.JsonKit
import campus.app.core.network.ScheduleMappers
import campus.app.core.network.int
import campus.app.core.network.obj
import campus.app.core.network.objList
import campus.app.core.network.str
import campus.app.core.network.strList
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.KeyValueStore
import kotlinx.serialization.json.JsonObject
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

sealed interface SchedulePageResult {
    data class Fresh(val page: SchedulePage) : SchedulePageResult
    data class Cached(val page: SchedulePage, val cachedAt: String?) : SchedulePageResult
    data class Failed(val error: ApiError) : SchedulePageResult
}

sealed interface ScheduleDetailResult {
    data class Fresh(val detail: ScheduleDetail) : ScheduleDetailResult
    data class Cached(val detail: ScheduleDetail, val cachedAt: String?) : ScheduleDetailResult
    data class Failed(val error: ApiError) : ScheduleDetailResult
}

interface ScheduleRepository {
    /**
     * 读取个性化竞赛日程表。
     * @param categories 传入 null 时交由服务端/本地读取问卷 Q4 默认偏好；传入非空集合时仅作临时视图筛选。
     */
    suspend fun page(
        categories: Set<ScheduleCategory>? = null,
        starredOnly: Boolean = false,
    ): SchedulePageResult

    suspend fun detail(contestId: String): ScheduleDetailResult

    fun cachedPage(
        categories: Set<ScheduleCategory>? = null,
        starredOnly: Boolean = false,
    ): SchedulePage? = null

    fun invalidateCaches() = Unit
}

/** 随包附带的 37 项竞赛统一主表加载器（Demo 离线日程 + 社区名称字典共用同一真源）。 */
data class MasterContestRecord(
    val seq: String,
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
    val anchorMonth: Int,
    val pastPeriodSummary: String,
    val keyNodesSummary: String,
    val typicalSpans: List<ScheduleTypicalSpan>,
    val observedHistoryBlocks: List<ObservedHistoryBlock>,
    val homepageUrl: String,
    val noticeBoardUrl: String,
    val qqGroups: List<ScheduleQQGroup>,
    val tips: List<String>,
    val pastMaterialsNote: String?,
)

data class ScheduleMasterCatalog(
    val contests: List<MasterContestRecord>,
    val removedLegacyNames: Map<String, String>,
) {
    /** 全部 37 项现行赛事 + 3 项已删旧 ID 只读展示名。 */
    val allContestNames: Map<String, String> = buildMap {
        removedLegacyNames.forEach { (id, name) -> put(id, name) }
        contests.forEach { put(it.contestId, it.name) }
    }

    companion object {
        const val ASSET_PATH = "schedule/competitions_master.json"

        fun load(context: Context): ScheduleMasterCatalog =
            parse(context.assets.open(ASSET_PATH).bufferedReader().use { it.readText() })

        fun parse(text: String): ScheduleMasterCatalog {
            val root = JsonKit.parseObject(text) ?: error("37 项竞赛主表 JSON 无法解析")
            val removed = root.objList("removed_from_legacy_28").mapNotNull { row ->
                val id = row.str("legacy_id") ?: return@mapNotNull null
                val name = row.str("name") ?: return@mapNotNull null
                id to name
            }.toMap()

            val contests = root.objList("competitions").mapNotNull { parseContest(it) }
            return ScheduleMasterCatalog(contests = contests, removedLegacyNames = removed)
        }

        private fun parseContest(obj: JsonObject): MasterContestRecord? {
            val contestId = obj.str("contest_id")?.takeIf { it.isNotBlank() } ?: return null
            val name = obj.str("name")?.takeIf { it.isNotBlank() } ?: return null
            val shortName = obj.str("short_name")?.takeIf { it.isNotBlank() } ?: name
            val categories = obj.strList("categories").mapNotNull { ScheduleCategory.from(it) }
            if (categories.isEmpty()) return null
            val stars = obj.int("stars")
            val tier = ContestTier.from(obj.str("tier"))
                ?: if (stars != null) ContestTier.FEATURED else ContestTier.STANDARD
            val policyObj = obj.obj("policy")
            val policy = SchedulePolicy(
                status = ContestBadgeStatus.from(policyObj?.str("default_policy_status"))
                    ?: ContestBadgeStatus.UNVERIFIED,
                bonusSummary = policyObj?.str("bonus_summary").orEmpty(),
                disclaimer = policyObj?.str("disclaimer").orEmpty(),
            )
            val regObj = obj.obj("registration_and_team")
            val registration = ScheduleRegistration(
                teamSize = regObj?.str("team_size").orEmpty(),
                registrationMode = regObj?.str("registration_mode").orEmpty(),
                prerequisites = regObj?.str("prerequisites").orEmpty(),
            )
            val schedObj = obj.obj("schedule")
            val spans = schedObj?.objList("typical_spans").orEmpty().mapNotNull { s ->
                val label = s.str("label") ?: return@mapNotNull null
                val start = s.str("start_mmdd") ?: return@mapNotNull null
                val end = s.str("end_mmdd") ?: return@mapNotNull null
                val kind = s.str("kind").orEmpty()
                ScheduleTypicalSpan(label = label, startMmdd = start, endMmdd = end, kind = kind)
            }
            val sourcesObj = obj.obj("official_sources")
            val archiveObj = obj.obj("archive_guide")
            val qqGroups = archiveObj?.objList("qq_groups").orEmpty().mapNotNull { g ->
                val gName = g.str("name") ?: return@mapNotNull null
                val qq = g.str("qq") ?: return@mapNotNull null
                ScheduleQQGroup(name = gName, qq = qq)
            }
            return MasterContestRecord(
                seq = obj.str("seq").orEmpty(),
                contestId = contestId,
                name = name,
                shortName = shortName,
                categories = categories,
                stars = stars,
                tier = tier,
                userNote = obj.str("user_note")?.takeIf { it.isNotBlank() },
                overview = obj.str("overview").orEmpty(),
                policy = policy,
                registrationAndTeam = registration,
                anchorMonth = (schedObj?.int("anchor_month") ?: 1).coerceIn(1, 12),
                pastPeriodSummary = schedObj?.str("past_period_summary").orEmpty(),
                keyNodesSummary = schedObj?.str("key_nodes_summary").orEmpty(),
                typicalSpans = spans,
                observedHistoryBlocks = ScheduleMappers.parseObservedHistory(schedObj?.obj("observed_history")),
                homepageUrl = sourcesObj?.str("homepage_url").orEmpty(),
                noticeBoardUrl = sourcesObj?.str("notice_board_url").orEmpty(),
                qqGroups = qqGroups,
                tips = archiveObj?.strList("tips").orEmpty(),
                pastMaterialsNote = archiveObj?.str("past_materials_note")?.takeIf { it.isNotBlank() },
            )
        }
    }
}

/**
 * 正式环境（dev）个性化日程表仓库：
 * - 严格调用后端 `/v2/me/schedule` 与 `/v2/me/schedule/{contest_id}`；
 * - 按 (envNamespace, userId, authGeneration, cacheEpoch) 隔离缓存，切号不串数据；
 * - 持久化缓存代次（cacheEpoch）与已写入键清单（列表 + 详情），应用重启后再改学籍/Q4 同样能彻底失效旧缓存；
 * - 仅在断网（NetworkUnavailable）时回退显式标注的本地缓存，绝不偷偷用演示假数据冒充实时数据。
 */
class RealScheduleRepository(
    private val api: ApiClient,
    private val store: KeyValueStore,
    private val envNamespace: String,
    private val userIdProvider: () -> String?,
    private val authGeneration: AuthGeneration,
    private val nowProvider: () -> OffsetDateTime = { OffsetDateTime.now(ScheduleDateLogic.BEIJING_ZONE) },
) : ScheduleRepository {

    private val lock = Any()

    override suspend fun page(
        categories: Set<ScheduleCategory>?,
        starredOnly: Boolean,
    ): SchedulePageResult {
        val uid = userIdProvider()
        val gen = authGeneration.current()
        val epoch = currentEpoch(uid)
        val cacheKey = pageCacheKey(uid, epoch, categories, starredOnly)
        val categoriesParam = categories?.let { set ->
            ScheduleCategory.defaultOrder.filter { it in set }.joinToString(",") { it.wire }
        }
        val res = api.schedule(categories = categoriesParam, starredOnly = starredOnly)
        if (authGeneration.current() != gen || userIdProvider() != uid) {
            return SchedulePageResult.Failed(ApiError.SessionInvalid)
        }
        return when (res) {
            is ApiResult.Success -> {
                val parsed = ScheduleMappers.page(res.value)
                    ?: return SchedulePageResult.Failed(
                        ApiError.Unknown("invalid_schedule_page", "日程表数据格式不完整，请稍后重试", null),
                    )
                if (uid != null && currentEpoch(uid) == epoch) {
                    writeCache(uid, cacheKey, res.value.toString())
                }
                SchedulePageResult.Fresh(parsed)
            }

            is ApiResult.Failure -> {
                if (res.error is ApiError.NetworkUnavailable && uid != null) {
                    val liveKey = pageCacheKey(uid, currentEpoch(uid), categories, starredOnly)
                    readCachedPage(liveKey)?.let { (cached, at) ->
                        return SchedulePageResult.Cached(cached, at)
                    }
                }
                SchedulePageResult.Failed(res.error)
            }
        }
    }

    override suspend fun detail(contestId: String): ScheduleDetailResult {
        val uid = userIdProvider()
        val gen = authGeneration.current()
        val epoch = currentEpoch(uid)
        val cacheKey = detailCacheKey(uid, epoch, contestId)
        val res = api.scheduleDetail(contestId)
        if (authGeneration.current() != gen || userIdProvider() != uid) {
            return ScheduleDetailResult.Failed(ApiError.SessionInvalid)
        }
        return when (res) {
            is ApiResult.Success -> {
                val parsed = ScheduleMappers.detail(res.value)
                    ?: return ScheduleDetailResult.Failed(
                        ApiError.Unknown("invalid_schedule_detail", "竞赛档案数据格式不完整，请稍后重试", null),
                    )
                if (uid != null && currentEpoch(uid) == epoch) {
                    writeCache(uid, cacheKey, res.value.toString())
                }
                ScheduleDetailResult.Fresh(parsed)
            }

            is ApiResult.Failure -> {
                if (res.error is ApiError.NetworkUnavailable && uid != null) {
                    val liveKey = detailCacheKey(uid, currentEpoch(uid), contestId)
                    readCachedDetail(liveKey)?.let { (cached, at) ->
                        return ScheduleDetailResult.Cached(cached, at)
                    }
                }
                ScheduleDetailResult.Failed(res.error)
            }
        }
    }

    override fun cachedPage(
        categories: Set<ScheduleCategory>?,
        starredOnly: Boolean,
    ): SchedulePage? {
        val uid = userIdProvider() ?: return null
        val key = pageCacheKey(uid, currentEpoch(uid), categories, starredOnly)
        return readCachedPage(key)?.first
    }

    override fun invalidateCaches() {
        val uid = userIdProvider() ?: return
        synchronized(lock) {
            // 1. 立即递增持久化代次：即使重启后或新增任何缓存形态，旧列表与旧详情均即时作废
            val nextEpoch = currentEpochLocked(uid) + 1L
            store.putString(epochStoreKey(uid), nextEpoch.toString())
            // 2. 清理所有持久化记录的列表与详情键，避免本地存储残留膨胀
            val indexKey = keyIndexStoreKey(uid)
            val savedKeys = store.getString(indexKey)
                ?.split("\n")
                ?.filter { it.isNotBlank() }
                .orEmpty()
            savedKeys.forEach { key ->
                store.remove(key)
                store.remove("$key.at")
            }
            store.remove(indexKey)
        }
    }

    private fun epochStoreKey(uid: String): String = "sched.epoch.$envNamespace.$uid"

    private fun keyIndexStoreKey(uid: String): String = "sched.keys.$envNamespace.$uid"

    private fun currentEpoch(uid: String?): Long {
        if (uid == null) return 0L
        return synchronized(lock) { currentEpochLocked(uid) }
    }

    private fun currentEpochLocked(uid: String): Long =
        store.getString(epochStoreKey(uid))?.toLongOrNull() ?: 0L

    private fun pageCacheKey(
        uid: String?,
        epoch: Long,
        categories: Set<ScheduleCategory>?,
        starredOnly: Boolean,
    ): String {
        val catSig = if (categories == null) {
            "q4"
        } else {
            ScheduleCategory.defaultOrder.filter { it in categories }.joinToString("_") { it.wire }
        }
        return "sched.page.$envNamespace.${uid ?: "anon"}.e$epoch.$catSig.${if (starredOnly) "star" else "all"}"
    }

    private fun detailCacheKey(uid: String?, epoch: Long, contestId: String): String =
        "sched.detail.$envNamespace.${uid ?: "anon"}.e$epoch.$contestId"

    private fun writeCache(uid: String, key: String, rawJson: String) {
        synchronized(lock) {
            store.putString(key, rawJson)
            store.putString("$key.at", nowProvider().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME))
            val indexKey = keyIndexStoreKey(uid)
            val existing = store.getString(indexKey)
                ?.split("\n")
                ?.filter { it.isNotBlank() }
                ?.toMutableSet()
                ?: mutableSetOf()
            if (existing.add(key)) {
                store.putString(indexKey, existing.joinToString("\n"))
            }
        }
    }

    private fun readCachedPage(key: String): Pair<SchedulePage, String?>? {
        val raw = store.getString(key) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val parsed = ScheduleMappers.page(obj) ?: return null
        return parsed to store.getString("$key.at")
    }

    private fun readCachedDetail(key: String): Pair<ScheduleDetail, String?>? {
        val raw = store.getString(key) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val parsed = ScheduleMappers.detail(obj) ?: return null
        return parsed to store.getString("$key.at")
    }
}

/**
 * 离线演示包（demo）日程表仓库：
 * - 数据源为随包打包的 37 项终审主表 `assets/schedule/competitions_master.json`；
 * - 默认偏好动态读取演示问卷 Q4 选择；社区帖子数实时统计演示社区中的帖子；
 * - 内置 2026 年 12 月真实校赛/国赛时间演示节点，确保答辩现场断网也可展示完整三档火焰与联动闭环。
 */
class OfflineScheduleRepository(
    private val catalog: ScheduleMasterCatalog,
    private val q4SelectionsProvider: () -> List<String>,
    private val postCountProvider: (String) -> Int = { 0 },
    private val demoNoticesProvider: (String) -> List<ScheduleRelatedNotice> = { emptyList() },
    private val asOfProvider: () -> OffsetDateTime = {
        OffsetDateTime.parse("2026-12-09T10:00:00+08:00")
    },
) : ScheduleRepository {

    private data class DemoLiveSpec(
        val editionLabel: String,
        val source: ScheduleSourceKind,
        val nodes: List<DemoNodeSpec>,
    )

    private data class DemoNodeSpec(
        val stage: String,
        val stageType: String,
        val trackKey: String = "default",
        val startAt: String?,
        val endAt: String?,
        val origin: LiveNodeOrigin,
        val evidenceQuote: String,
    )

    private val demoLiveSpecs: Map<String, DemoLiveSpec> = mapOf(
        "A08" to DemoLiveSpec(
            editionLabel = "2026年第16届",
            source = ScheduleSourceKind.LIVE_LLM,
            nodes = listOf(
                DemoNodeSpec(
                    stage = "初审材料提交截止",
                    stageType = "registration",
                    startAt = "2026-11-03T09:00:00+08:00",
                    endAt = "2026-12-15T23:00:00+08:00",
                    origin = LiveNodeOrigin.CAMPUS_OFFICIAL,
                    evidenceQuote = "请各参赛团队于2026年12月15日23:00前提交初审材料与源码包",
                ),
                DemoNodeSpec(
                    stage = "校赛现场答辩",
                    stageType = "school_round",
                    startAt = "2026-12-19T08:30:00+08:00",
                    endAt = "2026-12-19T18:00:00+08:00",
                    origin = LiveNodeOrigin.CAMPUS_OFFICIAL,
                    evidenceQuote = "校赛现场答辩暂定2026年12月19日举行",
                ),
            ),
        ),
        "A16" to DemoLiveSpec(
            editionLabel = "第44次认证",
            source = ScheduleSourceKind.LIVE_LLM,
            nodes = listOf(
                DemoNodeSpec(
                    stage = "第44次CCF-CSP认证考试",
                    stageType = "exam",
                    trackKey = "round_44",
                    startAt = "2026-12-13T13:30:00+08:00",
                    endAt = "2026-12-13T17:30:00+08:00",
                    origin = LiveNodeOrigin.CONTEST_OFFICIAL,
                    evidenceQuote = "第44次CCF CSP认证将于2026年12月13日13:30—17:30在中南大学考点举行",
                ),
            ),
        ),
        "A12" to DemoLiveSpec(
            editionLabel = "2026年第20届",
            source = ScheduleSourceKind.LIVE_LLM,
            nodes = listOf(
                DemoNodeSpec(
                    stage = "校赛报名截止",
                    stageType = "registration",
                    startAt = "2026-12-02T09:00:00+08:00",
                    endAt = "2026-12-19T22:00:00+08:00",
                    origin = LiveNodeOrigin.CAMPUS_OFFICIAL,
                    evidenceQuote = "校内选拔报名截止时间为2026年12月19日22:00",
                ),
                DemoNodeSpec(
                    stage = "校内CTF实战选拔赛",
                    stageType = "school_round",
                    startAt = "2026-12-20T09:00:00+08:00",
                    endAt = "2026-12-20T17:00:00+08:00",
                    origin = LiveNodeOrigin.CAMPUS_OFFICIAL,
                    evidenceQuote = "实践能力赛校赛定于2026年12月20日09:00—17:00",
                ),
            ),
        ),
        "A09" to DemoLiveSpec(
            editionLabel = "第20届全国赛",
            source = ScheduleSourceKind.LIVE_LLM,
            nodes = listOf(
                DemoNodeSpec(
                    stage = "区域赛初赛作品提交截止",
                    stageType = "preliminary",
                    startAt = "2026-10-30T09:00:00+08:00",
                    endAt = "2027-01-15T18:00:00+08:00",
                    origin = LiveNodeOrigin.CONTEST_OFFICIAL,
                    evidenceQuote = "第二十届全国大学生软件创新大赛报名及初赛提交截至2027年1月15日18:00",
                ),
                DemoNodeSpec(
                    stage = "全国总决赛答辩",
                    stageType = "final",
                    startAt = "2027-05-22T09:00:00+08:00",
                    endAt = "2027-05-23T18:00:00+08:00",
                    origin = LiveNodeOrigin.CONTEST_OFFICIAL,
                    evidenceQuote = "全国总决赛与颁奖拟于2027年5月22日至23日举行",
                ),
            ),
        ),
        "C08" to DemoLiveSpec(
            editionLabel = "第17届三创赛",
            source = ScheduleSourceKind.LIVE_LLM,
            nodes = listOf(
                DemoNodeSpec(
                    stage = "官网注册报名截止",
                    stageType = "registration",
                    startAt = "2026-11-01T00:00:00+08:00",
                    endAt = "2027-01-20T23:59:00+08:00",
                    origin = LiveNodeOrigin.CAMPUS_OFFICIAL,
                    evidenceQuote = "第十七届三创赛团队报名时间为2026年11月1日至2027年1月20日",
                ),
            ),
        ),
    )

    override suspend fun page(
        categories: Set<ScheduleCategory>?,
        starredOnly: Boolean,
    ): SchedulePageResult {
        val now = asOfProvider()
        val userPrefs = ScheduleCategory.fromQ4OptionIds(q4SelectionsProvider())
        val applied = when {
            categories != null -> ScheduleCategory.defaultOrder.filter { it in categories }
            userPrefs.isNotEmpty() -> userPrefs
            else -> ScheduleCategory.defaultOrder
        }
        val appliedSet = applied.toSet()

        val allItems = catalog.contests
            .map { buildItem(it, now) }
            .filter { item ->
                (appliedSet.isNotEmpty() && item.categories.any { it in appliedSet }) &&
                    (!starredOnly || item.isStarred)
            }
            .sortedWith(ScheduleDateLogic.itemComparator)

        val urgent = allItems
            .filter { it.flameLevel.isUrgent }
            .sortedBy { it.daysUntilDeadline ?: Int.MAX_VALUE }
            .map { it.contestId }

        return SchedulePageResult.Fresh(
            SchedulePage(
                asOf = now.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME),
                userPreferences = userPrefs,
                categoriesApplied = applied,
                urgentItems = urgent,
                items = allItems,
            ),
        )
    }

    override suspend fun detail(contestId: String): ScheduleDetailResult {
        val record = catalog.contests.firstOrNull { it.contestId == contestId }
            ?: return ScheduleDetailResult.Failed(
                ApiError.Unknown("contest_not_found", "未找到该赛事档案", null),
            )
        val now = asOfProvider()
        val item = buildItem(record, now)
        val notices = demoNoticesProvider(contestId).take(5)
        return ScheduleDetailResult.Fresh(
            ScheduleDetail(
                item = item,
                observedHistoryBlocks = record.observedHistoryBlocks,
                relatedNotices = notices,
                pastMaterialsNote = record.pastMaterialsNote,
            ),
        )
    }

    private fun buildItem(record: MasterContestRecord, now: OffsetDateTime): ScheduleItem {
        val nowDate = now.atZoneSameInstant(ScheduleDateLogic.BEIJING_ZONE).toLocalDate()
        val relatedNotices = demoNoticesProvider(record.contestId)
        val latestNoticeId = relatedNotices.firstOrNull()?.noticeId
        val liveSpec = demoLiveSpecs[record.contestId]

        val liveNodes = liveSpec?.nodes.orEmpty().map { spec ->
            val start = spec.startAt?.let { OffsetDateTime.parse(it) }
            val end = spec.endAt?.let { OffsetDateTime.parse(it) }
            val endDate = end?.atZoneSameInstant(ScheduleDateLogic.BEIJING_ZONE)?.toLocalDate()
            val daysLeft = endDate?.let { ChronoUnit.DAYS.between(nowDate, it).toInt() }
            val isActive = when {
                start != null && end != null -> !now.isBefore(start) && !now.isAfter(end)
                end != null -> !now.isAfter(end)
                else -> false
            }
            ScheduleLiveNode(
                stage = spec.stage,
                stageType = spec.stageType,
                trackKey = spec.trackKey,
                startAt = spec.startAt,
                endAt = spec.endAt,
                isActive = isActive,
                daysLeft = daysLeft,
                sourceOrigin = spec.origin,
                sourceNoticeId = latestNoticeId,
                evidenceQuote = spec.evidenceQuote,
            )
        }

        val upcoming = liveNodes
            .filter { it.endAt != null && (it.daysLeft ?: -1) >= 0 }
            .minByOrNull { it.daysLeft ?: Int.MAX_VALUE }
        val hasOngoing = liveNodes.any { it.isActive }
        val sourceKind = if (liveSpec != null && (upcoming != null || hasOngoing)) {
            liveSpec.source
        } else {
            ScheduleSourceKind.HISTORICAL_BASELINE
        }
        val flame = FlameLevel.compute(
            source = sourceKind,
            daysUntilDeadline = upcoming?.daysLeft,
            hasOngoingLiveWindow = hasOngoing,
        )
        val anchorMonth = upcoming?.endAt?.let { ScheduleDateLogic.parseBeijingDate(it)?.monthValue }
            ?: record.anchorMonth

        return ScheduleItem(
            contestId = record.contestId,
            name = record.name,
            shortName = record.shortName,
            categories = record.categories,
            stars = record.stars,
            tier = record.tier,
            userNote = record.userNote,
            overview = record.overview,
            policy = record.policy,
            registrationAndTeam = record.registrationAndTeam,
            scheduleSource = sourceKind,
            editionLabel = if (sourceKind.isLive) liveSpec?.editionLabel else null,
            flameLevel = flame,
            nextDeadlineAt = upcoming?.endAt,
            nextDeadlineLabel = upcoming?.stage,
            daysUntilDeadline = upcoming?.daysLeft,
            primaryAnchorMonth = anchorMonth,
            pastPeriodSummary = record.pastPeriodSummary,
            keyNodesSummary = record.keyNodesSummary,
            liveNodes = if (sourceKind.isLive) liveNodes else emptyList(),
            typicalSpans = record.typicalSpans,
            homepageUrl = record.homepageUrl,
            noticeBoardUrl = record.noticeBoardUrl,
            qqGroups = record.qqGroups,
            tips = record.tips,
            relatedNoticeCount = relatedNotices.size,
            latestNoticeId = latestNoticeId,
            relatedPostCount = postCountProvider(record.contestId),
        )
    }
}
