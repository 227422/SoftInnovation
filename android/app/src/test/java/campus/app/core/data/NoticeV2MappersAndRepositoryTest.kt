package campus.app.core.data

import campus.app.core.model.AttachmentStatus
import campus.app.core.model.BodyStatus
import campus.app.core.model.Category
import campus.app.core.model.ContestBadgeStatus
import campus.app.core.model.NoticeItem
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.model.OpenState
import campus.app.core.model.ProfileEdit
import campus.app.core.model.ReadState
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.JsonKit
import campus.app.core.network.Mappers
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.MemoryKeyValueStore
import campus.app.core.ui.DateDisplay
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.atomic.AtomicReference

/**
 * 模块 5 安卓 v2 专项单测：
 * 覆盖严格映射、查询参数约束、切号迟到响应隔离、关注 GET 持久化、
 * 已读串行协调与旧 GET 防覆盖、404/资料修改缓存失效、以及服务端截止时间展示。
 */
class NoticeV2MappersAndRepositoryTest {

    private class NoopCookieJar : CookieJar {
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) = Unit
        override fun loadForRequest(url: HttpUrl): List<Cookie> = emptyList()
    }

    private fun sampleCardJson(
        noticeId: String = "n1",
        starred: Boolean = false,
        followVersion: Long = 0L,
        read: Boolean = false,
        q4Match: Boolean = true,
        badgeJson: String = """{"college_id":"csu-college-70de3a80ef24d4d4","contest_id":"C01","status":"confirmed","label":"本院已核实"}""",
        openState: String = "open",
        closesAt: String? = "2026-12-03T17:00:00+08:00",
        updating: Boolean = false,
        bodyStatus: String = "complete",
    ): String {
        val closesLiteral = if (closesAt == null) "null" else "\"$closesAt\""
        return """
        {
          "notice_id": "$noticeId",
          "content_version": "v1",
          "category": "competition",
          "title": "全国大学生数学建模竞赛报名",
          "source_name": "本科生院",
          "source_url": "https://csu.edu.cn/notices/$noticeId",
          "published_at": "2026-11-29",
          "body_status": "$bodyStatus",
          "updating": $updating,
          "starred": $starred,
          "follow_version": $followVersion,
          "read": $read,
          "contest_badge": $badgeJson,
          "q4_match": $q4Match,
          "open_state": "$openState",
          "closes_at": $closesLiteral
        }
        """.trimIndent()
    }

    private fun samplePageJson(
        cards: List<String> = listOf(sampleCardJson()),
        nextCursor: String? = null,
    ): String {
        val cursorLiteral = if (nextCursor == null) "null" else "\"$nextCursor\""
        return """{"items":[${cards.joinToString(",")}],"next_cursor":$cursorLiteral}"""
    }

    private fun sampleDetailJson(
        noticeId: String = "n1",
        starred: Boolean = false,
        followVersion: Long = 0L,
        read: Boolean = false,
        content: String = "面向中南大学全体本科生，报名截止 2026 年 12 月 3 日 17 时。",
        accessReason: String? = "部分正文或附件暂不可用，请查看官方原文",
    ): String {
        val cardInner = sampleCardJson(
            noticeId = noticeId,
            starred = starred,
            followVersion = followVersion,
            read = read,
        ).trim().removePrefix("{").removeSuffix("}")
        val reasonLiteral = if (accessReason == null) "null" else "\"$accessReason\""
        return """
        {
          $cardInner,
          "content": "$content",
          "assets": [
            {"filename": "报名表.docx", "url": "https://csu.edu.cn/files/a.docx", "status": "available"},
            {"filename": "章程.pdf", "url": "https://csu.edu.cn/files/b.pdf", "status": "unavailable"}
          ],
          "access_reason": $reasonLiteral
        }
        """.trimIndent()
    }

    @Test
    fun `v2 卡片与详情严格解析并拒绝缺失必填字段的残缺结构`() {
        val page = Mappers.noticePageV2(JsonKit.parseObject(samplePageJson(nextCursor = "cur-1"))!!)
        assertNotNull(page)
        assertEquals("cur-1", page!!.nextCursor)
        assertEquals(1, page.items.size)
        val item = page.items[0]
        assertEquals("n1", item.noticeId)
        assertEquals("本科生院", item.sourceName)
        assertEquals(BodyStatus.FULL, item.bodyStatus)
        assertEquals(ContestBadgeStatus.CONFIRMED, item.contestBadge?.status)
        assertEquals("本院已核实", item.contestBadge?.label)
        assertTrue(item.q4Match)
        assertEquals(OpenState.OPEN, item.openState)
        assertEquals("2026-12-03T17:00:00+08:00", item.closesAt)
        assertFalse(item.read)
        assertFalse(item.updating)

        // 详情：正文非空时仍保留 access_reason 中文提示，附件 unavailable 即使有 URL 也正确解析
        val detail = Mappers.noticeDetailV2(JsonKit.parseObject(sampleDetailJson())!!)
        assertNotNull(detail)
        assertEquals("面向中南大学全体本科生，报名截止 2026 年 12 月 3 日 17 时。", detail!!.body)
        assertEquals("部分正文或附件暂不可用，请查看官方原文", detail.accessReasonText)
        assertEquals(2, detail.attachments.size)
        assertEquals(AttachmentStatus.AVAILABLE, detail.attachments[0].status)
        assertEquals(AttachmentStatus.UNAVAILABLE, detail.attachments[1].status)
        assertEquals("https://csu.edu.cn/files/b.pdf", detail.attachments[1].url)

        // 缺失必填字段（如缺少 follow_version 或 read）不得静默补默认值，应返回 null
        val missingRead = JsonKit.parseObject(sampleCardJson().replace("\"read\": false,", ""))!!
        assertNull(Mappers.noticeCardV2(missingRead))

        // 缺少 next_cursor 键的页面应返回 null
        assertNull(Mappers.noticePageV2(JsonKit.parseObject("""{"items":[]}""")!!))
    }

    @Test
    fun `v2 查询参数严格省略不限值，切离竞赛自动清理隐藏筛选，已读写入不带版本和幂等键`() = runBlocking {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson()))
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson()))
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"notice_id":"n1","read":true}"""))
        server.start()
        try {
            val api = ApiClient(
                baseUrl = server.url("/").toString(),
                cookieJar = NoopCookieJar(),
                csrfProvider = { "csrf-token-123" },
            )
            // 非竞赛分类 normalized() 会清空隐藏的竞赛二级筛选
            val dailyQuery = NoticeQuery(
                view = NoticeView.SUBSCRIBED,
                category = Category.DAILY,
                q4MatchOnly = true,
                contestBadge = ContestBadgeStatus.CONFIRMED,
            ).normalized()
            assertFalse(dailyQuery.q4MatchOnly)
            assertNull(dailyQuery.contestBadge)

            api.noticesV2(
                viewWire = dailyQuery.view.wire,
                categoryWire = dailyQuery.category?.wire,
                q4MatchOnly = dailyQuery.q4MatchOnly,
                contestBadgeWire = dailyQuery.contestBadge?.wire,
            )
            val req1 = server.takeRequest()
            assertEquals("/v2/me/notices", req1.requestUrl!!.encodedPath)
            assertEquals("subscribed", req1.requestUrl!!.queryParameter("view"))
            assertEquals("daily", req1.requestUrl!!.queryParameter("category"))
            assertNull("q4_match 不限时必须省略，绝不传 false", req1.requestUrl!!.queryParameter("q4_match"))
            assertNull(req1.requestUrl!!.queryParameter("contest_badge"))

            api.noticesV2(
                viewWire = "browse",
                categoryWire = "competition",
                cursor = "cur-abc",
                q4MatchOnly = true,
                contestBadgeWire = "unverified",
            )
            val req2 = server.takeRequest()
            assertEquals("true", req2.requestUrl!!.queryParameter("q4_match"))
            assertEquals("unverified", req2.requestUrl!!.queryParameter("contest_badge"))
            assertEquals("cur-abc", req2.requestUrl!!.queryParameter("cursor"))

            api.putNoticeRead("n1", true)
            val req3 = server.takeRequest()
            assertEquals("PUT", req3.method)
            assertEquals("/v2/me/notices/n1/read", req3.requestUrl!!.encodedPath)
            assertEquals("csrf-token-123", req3.getHeader("X-CSRF-Token"))
            assertNull("已读 PUT 不要求 Idempotency-Key", req3.getHeader("Idempotency-Key"))
            assertEquals("""{"read":true}""", req3.body.readUtf8())
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `切号后迟到响应不污染新账号缓存和关注状态`() = runBlocking {
        val requestStarted = CompletableDeferred<Unit>()
        val gate = CompletableDeferred<Unit>()
        val server = MockWebServer()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requestStarted.complete(Unit)
                runBlocking { gate.await() }
                return MockResponse().setResponseCode(200)
                    .setBody(samplePageJson(listOf(sampleCardJson(noticeId = "n-from-a", starred = true, followVersion = 3))))
            }
        }
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val activeUser = AtomicReference("user-a")
            val authGen = AuthGeneration()
            val followStore = FollowStore(store, "TEST") { activeUser.get() }
            val api = ApiClient(server.url("/").toString(), NoopCookieJar(), { "csrf" }, authGen)
            val repo = RealNoticeRepository(api, store, "TEST", { activeUser.get() }, followStore, authGen)

            val query = NoticeQuery(view = NoticeView.SUBSCRIBED)
            val inFlight = async(Dispatchers.IO) { repo.page(query) }
            requestStarted.await()

            // 请求已发出、响应到达前切换到账号 B 并递增认证代次
            activeUser.set("user-b")
            authGen.next()
            gate.complete(Unit)

            val result = inFlight.await()
            assertTrue("迟到响应必须作废", result is PageResult.Failed && result.error == ApiError.SessionInvalid)
            assertNull("不能写入 B 的列表缓存", repo.cachedPage(query))
            assertNull("不能写入 B 的关注状态", followStore.knownFor("user-b", "n-from-a"))
            assertNull("也不应写入已切离的 A 缓存", followStore.knownFor("user-a", "n-from-a"))
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `有效 GET 持久化高版本关注，离线回退不倒退且 404 与资料修改主动清理缓存`() = runBlocking {
        val server = MockWebServer()
        // 1. 首屏 GET 返回 v1 starred=true
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson(listOf(sampleCardJson("n1", starred = true, followVersion = 1)))))
        // 2. 再次 GET 返回其他设备取消关注后的 v2 starred=false
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson(listOf(sampleCardJson("n1", starred = false, followVersion = 2)))))
        // 3. 详情 GET 成功写入详情缓存
        server.enqueue(MockResponse().setResponseCode(200).setBody(sampleDetailJson("n1", starred = false, followVersion = 2)))
        // 4. 管理员撤下后详情返回 404
        server.enqueue(MockResponse().setResponseCode(404).setBody("""{"error":{"code":"notice_not_found","message":"未找到"}}"""))
        // 5. 422 profile_incomplete 不得回退旧缓存
        server.enqueue(MockResponse().setResponseCode(422).setBody("""{"error":{"code":"profile_incomplete","message":"请先完善学籍"}}"""))
        // 6. 列表成功后再保存资料，应清空列表缓存
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson(listOf(sampleCardJson("n2")))))
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"completed":true,"version":1,"profile":{"school_id":"csu","school_name":"中南大学","college_id":"c1","college_name":"计算机学院","major_id":"m1","major_name":"计科","grade":2,"version":1}}"""))
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val authGen = AuthGeneration()
            val followStore = FollowStore(store, "TEST") { "user-1" }
            val api = ApiClient(server.url("/").toString(), NoopCookieJar(), { "csrf" }, authGen)
            val notices = RealNoticeRepository(api, store, "TEST", { "user-1" }, followStore, authGen)
            val profiles = RealProfileRepository(api, onIdentityOrPreferenceChanged = { notices.invalidateListCaches() })

            val subQuery = NoticeQuery(view = NoticeView.SUBSCRIBED)
            val first = notices.page(subQuery) as PageResult.Fresh
            assertTrue(first.page.items[0].follow.starred)
            assertEquals(1L, followStore.knownFor("user-1", "n1")?.version)

            val second = notices.page(subQuery) as PageResult.Fresh
            assertFalse(second.page.items[0].follow.starred)
            assertEquals(2L, followStore.knownFor("user-1", "n1")?.version)

            // 缓存详情
            assertTrue(notices.detail("n1") is DetailResult.Fresh)
            assertNotNull(notices.cachedDetail("n1"))

            // 明确 404 后立即清除详情与列表缓存
            val missing = notices.detail("n1")
            assertTrue(missing is DetailResult.Failed && missing.error == ApiError.NoticeNotFound)
            assertNull("404 后必须清除详情缓存", notices.cachedDetail("n1"))
            assertNull("404 后必须清除列表缓存", notices.cachedPage(subQuery))

            // 422 profile_incomplete 即使有网络错误外逻辑也绝不回退缓存
            val gateErr = notices.page(subQuery)
            assertTrue(gateErr is PageResult.Failed && gateErr.error == ApiError.ProfileIncomplete)

            // 重新拉通后保存资料，自动失效所有 v2 列表缓存
            assertTrue(notices.page(subQuery) is PageResult.Fresh)
            assertNotNull(notices.cachedPage(subQuery))
            val saved = profiles.save(ProfileEdit("csu", "c1", "m1", 2, expectedVersion = 0), "idem-profile-01")
            assertTrue(saved is ApiResult.Success)
            assertNull("保存资料后列表缓存必须失效", notices.cachedPage(subQuery))
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `已读协调器保证自动已读后手动未读串行生效，旧 GET 不覆盖，新刷新接受跨设备值`() = runBlocking {
        val coordinator = ReadStateCoordinator()
        val firstEntered = CompletableDeferred<Unit>()
        val firstWriteGate = CompletableDeferred<Unit>()
        val executionOrder = mutableListOf<Boolean>()

        // 先发起一个旧 GET 的 epoch
        val staleGetEpoch = coordinator.currentEpoch()

        val autoRead = async(Dispatchers.IO) {
            coordinator.write(
                userId = "u1",
                expectedGeneration = 1,
                currentUser = { "u1" },
                currentGeneration = { 1 },
                noticeId = "n1",
                targetRead = true,
            ) {
                firstEntered.complete(Unit)
                firstWriteGate.await()
                executionOrder.add(true)
                ApiResult.Success(ReadState("n1", true))
            }
        }
        firstEntered.await()
        val manualUnread = async(Dispatchers.IO) {
            coordinator.write(
                userId = "u1",
                expectedGeneration = 1,
                currentUser = { "u1" },
                currentGeneration = { 1 },
                noticeId = "n1",
                targetRead = false,
            ) {
                executionOrder.add(false)
                ApiResult.Success(ReadState("n1", false))
            }
        }

        firstWriteGate.complete(Unit)
        assertTrue(autoRead.await() is ApiResult.Success)
        assertTrue(manualUnread.await() is ApiResult.Success)
        assertEquals("同通知写入必须按顺序串行完成", listOf(true, false), executionOrder)

        // 旧 GET（epoch 早于写操作）迟到返回 read=true，不得覆盖用户刚点的未读
        val afterStaleGet = coordinator.reconcileFetch("u1", 1, "n1", serverRead = true, fetchEpoch = staleGetEpoch)
        assertFalse("旧 GET 不得把手动未读改回已读", afterStaleGet)

        // 写完成之后发起的新 GET 返回其他设备已读 read=true，应正常接受
        val freshGetEpoch = coordinator.currentEpoch()
        val afterFreshGet = coordinator.reconcileFetch("u1", 1, "n1", serverRead = true, fetchEpoch = freshGetEpoch)
        assertTrue("之后的有效刷新应接受其他设备的最新已读状态", afterFreshGet)

        // 写入失败（如网络/503）不污染本地状态，后续有效刷新仍可反映服务端状态
        val failedWrite = coordinator.write(
            userId = "u1",
            expectedGeneration = 1,
            currentUser = { "u1" },
            currentGeneration = { 1 },
            noticeId = "n1",
            targetRead = false,
        ) {
            ApiResult.Failure(ApiError.ServiceUnavailable("临时不可用"))
        }
        assertTrue(failedWrite is ApiResult.Failure)
        val afterFailedWrite = coordinator.reconcileFetch("u1", 1, "n1", serverRead = true, fetchEpoch = coordinator.currentEpoch())
        assertTrue("失败写入不能伪造未读状态", afterFailedWrite)
    }

    @Test
    fun `截止日期展示严格遵循服务端 open_state，不凭本机时间二次过滤`() {
        assertEquals("12/03 截止", DateDisplay.cardDeadline(OpenState.OPEN, "2026-12-03T17:00:00+08:00"))
        assertEquals("已截止", DateDisplay.cardDeadline(OpenState.CLOSED, "2099-12-03T17:00:00+08:00"))
        assertNull(DateDisplay.cardDeadline(OpenState.UNKNOWN, null))
        assertEquals("截止时间：2026年12月3日 17:00", DateDisplay.detailDeadline(OpenState.OPEN, "2026-12-03T17:00:00+08:00"))
        assertEquals("已截止（2026年11月20日）", DateDisplay.detailDeadline(OpenState.CLOSED, "2026-11-20"))
    }

    @Test
    fun `取消关注立即失效 following 列表缓存，且同态写入保持原版本号`() = runBlocking {
        val server = MockWebServer()
        // 1. 拉取关注列表缓存
        server.enqueue(MockResponse().setResponseCode(200).setBody(samplePageJson(listOf(sampleCardJson("n1", starred = true, followVersion = 1)))))
        // 2. 取消关注成功返回 v2 starred=false
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"notice_id":"n1","starred":false,"followed_at":null,"version":2}"""))
        // 3. 初始未关注条目同态提交 starred=false 返回 version=0
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"notice_id":"n2","starred":false,"followed_at":null,"version":0}"""))
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val authGen = AuthGeneration()
            val followStore = FollowStore(store, "TEST") { "user-1" }
            val api = ApiClient(server.url("/").toString(), NoopCookieJar(), { "csrf" }, authGen)
            val notices = RealNoticeRepository(api, store, "TEST", { "user-1" }, followStore, authGen)

            val followingQuery = NoticeQuery(view = NoticeView.FOLLOWING)
            assertTrue(notices.page(followingQuery) is PageResult.Fresh)
            assertNotNull(notices.cachedPage(followingQuery))

            val unfollowed = notices.setFollow("n1", starred = false, expectedVersion = 1L, idempotencyKey = "k-unfollow-1")
            assertTrue(unfollowed is ApiResult.Success && !unfollowed.value.starred && unfollowed.value.version == 2L)
            assertNull("取消关注后 following 列表缓存应失效，避免离线再现已取消条目", notices.cachedPage(followingQuery))

            val idempotentZero = notices.setFollow("n2", starred = false, expectedVersion = 0L, idempotencyKey = "k-unfollow-2")
            assertTrue(idempotentZero is ApiResult.Success)
            val stateZero = (idempotentZero as ApiResult.Success).value
            assertFalse(stateZero.starred)
            assertEquals(0L, stateZero.version)
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `刷新关注页与取消关注交叠回包时，新鲜列表仍按高版本剔除已取消条目`() = runBlocking {
        val getStarted = CompletableDeferred<Unit>()
        val releaseGet = CompletableDeferred<Unit>()
        val server = MockWebServer()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                return when {
                    request.method == "GET" && request.path?.startsWith("/v2/me/notices") == true -> {
                        getStarted.complete(Unit)
                        runBlocking { releaseGet.await() }
                        // 延迟返回取消关注前的旧快照（v1 starred=true）
                        MockResponse().setResponseCode(200)
                            .setBody(samplePageJson(listOf(sampleCardJson("n1", starred = true, followVersion = 1))))
                    }

                    request.method == "PUT" && request.path == "/v1/me/notices/n1/follow" -> {
                        MockResponse().setResponseCode(200)
                            .setBody("""{"notice_id":"n1","starred":false,"followed_at":null,"version":2}""")
                    }

                    else -> MockResponse().setResponseCode(404)
                }
            }
        }
        server.start()
        try {
            val store = MemoryKeyValueStore()
            val authGen = AuthGeneration()
            val followStore = FollowStore(store, "TEST") { "user-1" }
            val api = ApiClient(server.url("/").toString(), NoopCookieJar(), { "csrf" }, authGen)
            val notices = RealNoticeRepository(api, store, "TEST", { "user-1" }, followStore, authGen)

            val refreshJob = async(Dispatchers.IO) { notices.page(NoticeQuery(view = NoticeView.FOLLOWING)) }
            getStarted.await()

            // 在刷新 GET 回包前，取消关注先成功写入 v2 starred=false
            val cancelResult = notices.setFollow("n1", starred = false, expectedVersion = 1L, idempotencyKey = "k-race-1")
            assertTrue(cancelResult is ApiResult.Success && !cancelResult.value.starred)

            releaseGet.complete(Unit)
            val pageResult = refreshJob.await() as PageResult.Fresh
            assertTrue("合并高版本后已取消关注的条目不得残留在关注页", pageResult.page.items.isEmpty())
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `demo 实际装配的 OfflineNoticeRepository 强制执行学籍门禁与 Q2 类别筛选`() = runBlocking {
        var profileCompleted = false
        var q2Selections: List<String> = emptyList()
        val samples = listOf(
            NoticeItem(noticeId = "c1", title = "数模竞赛", category = Category.COMPETITION, publishedAt = "2026-11-29", openState = OpenState.OPEN),
            NoticeItem(noticeId = "d1", title = "奖学金通知", category = Category.DAILY, publishedAt = "2026-11-28", openState = OpenState.OPEN),
            NoticeItem(noticeId = "c2", title = "已截止比赛", category = Category.COMPETITION, publishedAt = "2026-11-20", openState = OpenState.CLOSED),
        )
        val repo = OfflineNoticeRepository(
            assetReader = { null },
            profileCompletedProvider = { profileCompleted },
            subscribedCategoriesProvider = { OfflineNoticeRepository.q2ToCategories(q2Selections) },
            itemsOverride = samples,
        )

        // 未完成学籍时：订阅视图报 422 profile_incomplete，但全部视图仍可浏览
        val blocked = repo.page(NoticeQuery(view = NoticeView.SUBSCRIBED))
        assertTrue(blocked is PageResult.Failed && blocked.error == ApiError.ProfileIncomplete)
        val browseWhileIncomplete = repo.page(NoticeQuery(view = NoticeView.BROWSE)) as PageResult.Fresh
        assertEquals(3, browseWhileIncomplete.page.items.size)

        // 完善学籍后：Q2 选「暂不需要」(q2_7) 时订阅为空
        profileCompleted = true
        q2Selections = listOf("q2_7")
        val muted = repo.page(NoticeQuery(view = NoticeView.SUBSCRIBED)) as PageResult.Fresh
        assertTrue(muted.page.items.isEmpty())

        // Q2 只订阅「竞赛」(q2_1)：只返回未截止的竞赛 c1，不含日常 d1 和已截止 c2
        q2Selections = listOf("q2_1")
        val compOnly = repo.page(NoticeQuery(view = NoticeView.SUBSCRIBED)) as PageResult.Fresh
        assertEquals(listOf("c1"), compOnly.page.items.map { it.noticeId })
    }
}
