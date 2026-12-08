package campus.app.core.data

import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.FlameLevel
import campus.app.core.model.ScheduleCategory
import campus.app.core.model.ScheduleDateLogic
import campus.app.core.model.ScheduleSourceKind
import campus.app.core.model.ScheduleUiQuery
import campus.app.core.model.ScheduleViewMode
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.JsonKit
import campus.app.core.network.PersistentCookieJar
import campus.app.core.network.ScheduleMappers
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.MemoryKeyValueStore
import campus.app.feature.schedule.buildCalendarWeeks
import campus.app.navigation.decodeScheduleQuery
import campus.app.navigation.encodeScheduleQuery
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth

class ScheduleMappersAndRepositoryTest {

    private fun loadMasterCatalog(): ScheduleMasterCatalog {
        val candidates = listOf(
            File("src/main/assets/schedule/competitions_master.json"),
            File("app/src/main/assets/schedule/competitions_master.json"),
        )
        val file = candidates.firstOrNull { it.exists() }
            ?: error("找不到随包主表文件 competitions_master.json")
        return ScheduleMasterCatalog.parse(file.readText(Charsets.UTF_8))
    }

    private val sampleItemJson = """
        {
          "contest_id": "A08",
          "name": "中南大学大学生软件创新大赛（校赛）",
          "short_name": "中南软创（校赛）",
          "categories": ["professional", "benefit"],
          "stars": 5,
          "tier": "featured",
          "user_note": null,
          "overview": "校级重点软件工程创新赛",
          "policy": {
            "status": "confirmed",
            "bonus_summary": "校级学科竞赛",
            "disclaimer": "以当届学院通知为准"
          },
          "registration_and_team": {
            "team_size": "最多4人",
            "registration_mode": "按学院通知提交",
            "prerequisites": "完整可演示软件"
          },
          "schedule_source": "live_llm",
          "edition_label": "2026年第16届",
          "flame_level": "intense",
          "next_deadline_at": "2026-12-15T23:00:00+08:00",
          "next_deadline_label": "初审材料提交截止",
          "days_until_deadline": 6,
          "primary_anchor_month": 12,
          "past_period_summary": "11月初通知 → 12月中旬截稿",
          "key_nodes_summary": "初审截止(12/15) → 答辩(12/19)",
          "live_nodes": [
            {
              "stage": "初审材料提交截止",
              "stage_type": "registration",
              "track_key": "default",
              "start_at": "2026-11-03T09:00:00+08:00",
              "end_at": "2026-12-15T23:00:00+08:00",
              "is_active": true,
              "days_left": 6,
              "source_origin": "campus_official",
              "source_notice_id": "n-a08-2026",
              "evidence_quote": "请于2026年12月15日23:00前提交"
            }
          ],
          "typical_spans": [
            {"label": "校赛报名与研发", "start_mmdd": "11-03", "end_mmdd": "12-15", "kind": "registration"}
          ],
          "homepage_url": "https://cse.csu.edu.cn/index/tzgg.htm",
          "notice_board_url": "https://cse.csu.edu.cn/index/tzgg.htm",
          "qq_groups": [{"name": "中南大学软件创新竞赛交流群", "qq": "303684690"}],
          "tips": ["优先保证主流程稳定无崩溃"],
          "related_notice_count": 2,
          "latest_notice_id": "n-a08-2026",
          "related_post_count": 4
        }
    """.trimIndent()

    @Test
    fun `随包 37 项主表加载完整且社区字典不再错配 C08 与 C11`() {
        val catalog = loadMasterCatalog()
        assertEquals(37, catalog.contests.size)
        assertEquals(16, catalog.contests.count { it.stars != null })
        assertEquals(21, catalog.contests.count { it.stars == null })
        assertEquals(setOf("A15", "C16", "N05"), catalog.removedLegacyNames.keys)

        // 核验 C08 与 C11 精确映射（回归先前错配为蓝桥杯/CCSP 的线上 Bug）
        assertTrue(catalog.allContestNames["C08"]!!.contains("三创赛"))
        assertTrue(catalog.allContestNames["C11"]!!.contains("服务外包"))
        assertTrue(catalog.allContestNames["A06"]!!.contains("蓝桥杯"))
        assertTrue(catalog.allContestNames["A17"]!!.contains("CCSP"))
        // N09 具备双轨 observed_history
        val n09 = catalog.contests.first { it.contestId == "N09" }
        assertEquals(2, n09.observedHistoryBlocks.size)
    }

    @Test
    fun `ScheduleMappers 严格对齐后端 SchedulePage 与 ScheduleDetail 契约`() {
        val pageJson = JsonKit.parseObject(
            """
            {
              "as_of": "2026-12-09T10:00:00+08:00",
              "user_preferences": ["professional", "benefit"],
              "categories_applied": ["professional", "benefit"],
              "urgent_items": ["A08"],
              "items": [$sampleItemJson]
            }
            """.trimIndent(),
        )!!
        val page = ScheduleMappers.page(pageJson)
        assertNotNull(page)
        assertEquals(listOf("A08"), page!!.urgentItems)
        val item = page.items.single()
        assertEquals("A08", item.contestId)
        assertEquals(5, item.stars)
        assertEquals(FlameLevel.INTENSE, item.flameLevel)
        assertEquals(ContestBadgeStatus.CONFIRMED, item.policy.status)
        assertEquals(4, item.relatedPostCount)
        assertEquals("n-a08-2026", item.liveNodes.single().sourceNoticeId)

        // Detail 解析
        val detailJson = JsonKit.parseObject(
            sampleItemJson.dropLast(1) + """,
              "observed_history": {
                "observed_pattern": "11月通知，12月中旬答辩",
                "observed_years": [{"year": 2026, "notice": "2026-11-03", "nodes": {"初审截止": "2026-12-15 23:00"}}]
              },
              "related_notices": [
                {
                  "notice_id": "n-a08-2026",
                  "title": "第十六届中南大学软件创新大赛通知",
                  "published_at": "2026-11-03T09:00:00+08:00",
                  "source_name": "计算机学院通知公告",
                  "source_url": "https://cse.csu.edu.cn/info/1040/11611.htm"
                }
              ],
              "archive_guide": {"past_materials_note": "学院官网查阅"}
            }
            """.trimIndent(),
        )!!
        val detail = ScheduleMappers.detail(detailJson)
        assertNotNull(detail)
        assertEquals(1, detail!!.relatedNotices.size)
        assertEquals(1, detail.observedHistoryBlocks.size)
        assertEquals("学院官网查阅", detail.pastMaterialsNote)

        // 缺失必填字段必须返回 null，禁止悄悄拼假数据
        val broken = JsonKit.parseObject("""{"as_of": "2026-12-09T10:00:00+08:00", "items": []}""")!!
        assertNull(ScheduleMappers.page(broken))
    }

    @Test
    fun `火焰分级纯函数与跨年日历区间投影正确`() {
        assertEquals(FlameLevel.NONE, FlameLevel.compute(ScheduleSourceKind.HISTORICAL_BASELINE, 3, true))
        assertEquals(FlameLevel.INTENSE, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, 0, true))
        assertEquals(FlameLevel.INTENSE, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, 7, false))
        assertEquals(FlameLevel.MEDIUM, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, 8, false))
        assertEquals(FlameLevel.MEDIUM, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, 21, false))
        assertEquals(FlameLevel.MILD, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, 35, true))
        assertEquals(FlameLevel.MILD, FlameLevel.compute(ScheduleSourceKind.LIVE_REGEX, null, true))
        assertEquals(FlameLevel.NONE, FlameLevel.compute(ScheduleSourceKind.LIVE_LLM, -2, false))

        // 验证跨年区间（10-30 至 01-15）同时投影进 12 月与次年 1 月
        val catalog = loadMasterCatalog()
        val offline = OfflineScheduleRepository(catalog, q4SelectionsProvider = { emptyList() })
        val a09 = runCatching {
            var item: campus.app.core.model.ScheduleItem? = null
            runTest {
                val res = offline.page() as SchedulePageResult.Fresh
                item = res.page.items.first { it.contestId == "A09" }
            }
            item!!
        }.getOrThrow()

        val decSpans = ScheduleDateLogic.spansForMonth(a09, YearMonth.of(2026, 12))
        val janSpans = ScheduleDateLogic.spansForMonth(a09, YearMonth.of(2027, 1))
        assertTrue(decSpans.isNotEmpty())
        assertTrue(janSpans.isNotEmpty())
        assertEquals(LocalDate.of(2027, 1, 15), janSpans.first().endDate)

        // 周一首列月历矩阵对齐校验
        val weeks = buildCalendarWeeks(YearMonth.of(2026, 12))
        assertTrue(weeks.all { it.size == 7 })
        val firstNonNull = weeks.first().indexOfFirst { it != null }
        assertEquals(DayOfWeek.TUESDAY.value - 1, firstNonNull) // 2026-12-01 是星期二
    }

    @Test
    fun `OfflineScheduleRepository 支持 Q4 映射、三档火焰与动态帖子计数`() = runTest {
        val catalog = loadMasterCatalog()
        var q4 = listOf("q4_1") // 仅选性价比
        val repo = OfflineScheduleRepository(
            catalog = catalog,
            q4SelectionsProvider = { q4 },
            postCountProvider = { id -> if (id == "A08") 7 else 0 },
            asOfProvider = { OffsetDateTime.parse("2026-12-09T10:00:00+08:00") },
        )

        val benefitOnly = (repo.page() as SchedulePageResult.Fresh).page
        assertEquals(listOf(ScheduleCategory.BENEFIT), benefitOnly.categoriesApplied)
        assertEquals(6, benefitOnly.items.size)
        val a08 = benefitOnly.items.first { it.contestId == "A08" }
        assertEquals(FlameLevel.INTENSE, a08.flameLevel)
        assertEquals(7, a08.relatedPostCount)

        // 切到三类全选，检查三档火焰同时就位
        q4 = emptyList()
        val all = (repo.page() as SchedulePageResult.Fresh).page
        assertEquals(37, all.items.size)
        assertEquals(FlameLevel.INTENSE, all.items.first { it.contestId == "A16" }.flameLevel)
        assertEquals(FlameLevel.MEDIUM, all.items.first { it.contestId == "A12" }.flameLevel)
        assertEquals(FlameLevel.MILD, all.items.first { it.contestId == "A09" }.flameLevel)
        assertEquals(FlameLevel.NONE, all.items.first { it.contestId == "C01" }.flameLevel)

        // 只看重点
        val starred = (repo.page(starredOnly = true) as SchedulePageResult.Fresh).page
        assertEquals(16, starred.items.size)
        assertTrue(starred.items.all { it.stars != null })

        // 显式空子集返回空列表
        val empty = (repo.page(categories = emptySet()) as SchedulePageResult.Fresh).page
        assertTrue(empty.items.isEmpty())

        // 档案详情与 404
        val detail = repo.detail("A08") as ScheduleDetailResult.Fresh
        assertTrue(detail.detail.observedHistoryBlocks.isNotEmpty())
        val missing = repo.detail("UNKNOWN_ID") as ScheduleDetailResult.Failed
        assertTrue(missing.error is ApiError.Unknown)
        assertEquals("contest_not_found", (missing.error as ApiError.Unknown).code)
    }

    @Test
    fun `RealScheduleRepository 对齐请求参数、断网回退缓存且服务端 500 不伪造假数据`() = runTest {
        val server = MockWebServer()
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val gen = AuthGeneration()
            val api = ApiClient(
                baseUrl = server.url("/").toString().trimEnd('/'),
                cookieJar = PersistentCookieJar(store, "test.cookie"),
                csrfProvider = { null },
                authGeneration = gen,
            )
            val repo = RealScheduleRepository(
                api = api,
                store = store,
                envNamespace = "dev",
                userIdProvider = { "u-1" },
                authGeneration = gen,
            )

            // 1. 首次请求带筛选参数成功并写入缓存
            server.enqueue(
                MockResponse()
                    .setResponseCode(200)
                    .setHeader("Content-Type", "application/json")
                    .setBody(
                        """
                        {
                          "as_of": "2026-12-09T10:00:00+08:00",
                          "user_preferences": ["professional"],
                          "categories_applied": ["benefit", "professional"],
                          "urgent_items": ["A08"],
                          "items": [$sampleItemJson]
                        }
                        """.trimIndent(),
                    ),
            )
            val filter = setOf(ScheduleCategory.BENEFIT, ScheduleCategory.PROFESSIONAL)
            val fresh = repo.page(categories = filter, starredOnly = true)
            assertTrue(fresh is SchedulePageResult.Fresh)
            val req = server.takeRequest()
            assertEquals("/v2/me/schedule?categories=benefit%2Cprofessional&starred_only=true", req.path)
            assertNotNull(repo.cachedPage(categories = filter, starredOnly = true))

            // 2. 服务端 500 必须显式报错，绝不偷偷回退旧缓存或假数据
            server.enqueue(
                MockResponse()
                    .setResponseCode(500)
                    .setHeader("Content-Type", "application/json")
                    .setBody("""{"code":"internal_error","message":"boom"}"""),
            )
            val failed = repo.page(categories = filter, starredOnly = true)
            assertTrue(failed is SchedulePageResult.Failed)
            assertTrue((failed as SchedulePageResult.Failed).error is ApiError.ServiceUnavailable)

            // 3. 断网时回退到明确标注 Cached 的本地缓存
            server.shutdown()
            val cached = repo.page(categories = filter, starredOnly = true)
            assertTrue(cached is SchedulePageResult.Cached)
            assertEquals("A08", (cached as SchedulePageResult.Cached).page.items.single().contestId)

            // 4. 失效缓存后无法再读到旧缓存
            repo.invalidateCaches()
            assertNull(repo.cachedPage(categories = filter, starredOnly = true))
        } finally {
            runCatching { server.shutdown() }
        }
    }

    @Test
    fun `跨重启修改 Q4 或学籍时，持久化的默认列表与详情缓存均彻底失效`() = runTest {
        val server = MockWebServer()
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val gen = AuthGeneration()
            val baseUrl = server.url("/").toString().trimEnd('/')

            fun newRepo(): RealScheduleRepository = RealScheduleRepository(
                api = ApiClient(
                    baseUrl = baseUrl,
                    cookieJar = PersistentCookieJar(store, "test.cookie"),
                    csrfProvider = { null },
                    authGeneration = gen,
                ),
                store = store,
                envNamespace = "dev",
                userIdProvider = { "u-1" },
                authGeneration = gen,
            )

            val detailJson = sampleItemJson.dropLast(1) + """,
              "observed_history": null,
              "related_notices": [],
              "archive_guide": {"past_materials_note": "学院官网查阅"}
            }
            """.trimIndent()

            // 重启前：缓存默认 Q4 列表与 A08 档案详情
            val beforeRestart = newRepo()
            server.enqueue(
                MockResponse()
                    .setResponseCode(200)
                    .setHeader("Content-Type", "application/json")
                    .setBody(
                        """
                        {
                          "as_of": "2026-12-09T10:00:00+08:00",
                          "user_preferences": ["benefit"],
                          "categories_applied": ["benefit"],
                          "urgent_items": ["A08"],
                          "items": [$sampleItemJson]
                        }
                        """.trimIndent(),
                    ),
            )
            server.enqueue(
                MockResponse()
                    .setResponseCode(200)
                    .setHeader("Content-Type", "application/json")
                    .setBody(detailJson),
            )
            assertTrue(beforeRestart.page() is SchedulePageResult.Fresh)
            assertTrue(beforeRestart.detail("A08") is ScheduleDetailResult.Fresh)

            // 模拟重启：新建全新实例（内存无任何旧索引），仍可读到断网缓存且带 cachedAt
            val afterRestart = newRepo()
            assertNotNull(afterRestart.cachedPage())
            server.shutdown()
            val offlineDetail = afterRestart.detail("A08")
            assertTrue(offlineDetail is ScheduleDetailResult.Cached)
            assertNotNull((offlineDetail as ScheduleDetailResult.Cached).cachedAt)

            // 重启后修改 Q4/学籍触发 invalidateCaches()：旧列表与旧详情均不得再被断网命中
            afterRestart.invalidateCaches()
            assertNull(afterRestart.cachedPage())
            val pageAfterInvalid = afterRestart.page()
            val detailAfterInvalid = afterRestart.detail("A08")
            assertTrue(pageAfterInvalid is SchedulePageResult.Failed)
            assertTrue((pageAfterInvalid as SchedulePageResult.Failed).error is ApiError.NetworkUnavailable)
            assertTrue(detailAfterInvalid is ScheduleDetailResult.Failed)
            assertTrue((detailAfterInvalid as ScheduleDetailResult.Failed).error is ApiError.NetworkUnavailable)
        } finally {
            runCatching { server.shutdown() }
        }
    }

    @Test
    fun `日历月末裁边不画假节点圆点，且纯往届月份区间保留历史标记`() = runTest {
        val catalog = loadMasterCatalog()
        val offline = OfflineScheduleRepository(
            catalog = catalog,
            q4SelectionsProvider = { emptyList() },
            asOfProvider = { OffsetDateTime.parse("2026-12-09T10:00:00+08:00") },
        )
        val items = (offline.page() as SchedulePageResult.Fresh).page.items

        // 1. 2026 年 12 月：A09(2027-01-15) 与 C08(2027-01-20) 被裁剪到 12-31，但 12-31 不能出现假节点圆点
        val decSpans = items.flatMap { ScheduleDateLogic.spansForMonth(it, YearMonth.of(2026, 12)) }
        assertNull(ScheduleDateLogic.milestoneSpanOnDate(decSpans, LocalDate.of(2026, 12, 31)))
        val dec15 = ScheduleDateLogic.milestoneSpanOnDate(decSpans, LocalDate.of(2026, 12, 15))
        assertNotNull(dec15)
        assertEquals("A08", dec15!!.item.contestId)

        // 2. 2027 年 1 月 15 日才是 A09 的真实节点，且聚合为实时区间（isHistoricalPreviewOnly = false）
        val janSpans = items.flatMap { ScheduleDateLogic.spansForMonth(it, YearMonth.of(2027, 1)) }
        val jan15 = ScheduleDateLogic.milestoneSpanOnDate(janSpans, LocalDate.of(2027, 1, 15))
        assertNotNull(jan15)
        assertEquals("A09", jan15!!.item.contestId)
        val janEntries = ScheduleDateLogic.aggregateCalendarEntries(janSpans, LocalDate.of(2027, 1, 15))
        val a09Jan = janEntries.first { it.item.contestId == "A09" }
        assertEquals(false, a09Jan.isHistoricalPreviewOnly)

        // 3. 2027 年 4 月 18 日：A09 仅有往届复赛参考区间，聚合后必须标为纯往届参考（不冒充当届实时）
        val aprSpans = items.flatMap { ScheduleDateLogic.spansForMonth(it, YearMonth.of(2027, 4)) }
        val aprEntries = ScheduleDateLogic.aggregateCalendarEntries(aprSpans, LocalDate.of(2027, 4, 18))
        val a09Apr = aprEntries.first { it.item.contestId == "A09" }
        assertEquals(true, a09Apr.isHistoricalPreviewOnly)
        assertTrue(a09Apr.stageSummary.contains("复赛"))
    }

    @Test
    fun `ScheduleUiQuery 编解码完整保留视图模式、临时筛选、空集、日历月份、选中日期与展开卡片`() {
        val defaultQuery = ScheduleUiQuery()
        assertEquals(defaultQuery, decodeScheduleQuery(encodeScheduleQuery(defaultQuery)))

        val custom = ScheduleUiQuery(
            mode = ScheduleViewMode.CALENDAR,
            customCategories = setOf(ScheduleCategory.BENEFIT, ScheduleCategory.BROAD),
            starredOnly = true,
            calendarMonthIso = "2027-04",
            selectedDateIso = "2027-04-18",
            expandedKey = "cal_A09",
        )
        assertEquals(custom, decodeScheduleQuery(encodeScheduleQuery(custom)))

        val emptyFilter = ScheduleUiQuery(
            mode = ScheduleViewMode.TIMELINE,
            customCategories = emptySet(),
            starredOnly = false,
            calendarMonthIso = null,
            selectedDateIso = null,
            expandedKey = "urgent_A08",
        )
        assertEquals(emptyFilter, decodeScheduleQuery(encodeScheduleQuery(emptyFilter)))
    }
}
