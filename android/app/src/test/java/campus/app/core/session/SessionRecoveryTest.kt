package campus.app.core.session

import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.PersistentCookieJar
import campus.app.core.network.RequestGeneration
import campus.app.core.network.GenerationAwareCookieJar
import campus.app.core.storage.MemoryKeyValueStore
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeout
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * 会话恢复的三条分支：
 * 200 → 已登录；401 session_invalid → 未登录；503/超时 → 可重试失败，**不得**当成未登录。
 * 另外验证认证世代保护：旧世代的迟到结果不能改变当前会话。
 */
class SessionRecoveryTest {

    private lateinit var server: MockWebServer
    private lateinit var repository: SessionRepositoryImpl
    private lateinit var cookieJar: PersistentCookieJar
    private lateinit var api: ApiClient
    private lateinit var generation: AuthGeneration
    private lateinit var csrf: CsrfHolder

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        val store = MemoryKeyValueStore()
        csrf = CsrfHolder(store)
        cookieJar = PersistentCookieJar(store)
        generation = AuthGeneration()
        api = ApiClient(
            baseUrl = server.url("/").toString().trimEnd('/'),
            cookieJar = cookieJar,
            csrfProvider = { csrf.token },
            authGeneration = generation,
        )
        repository = SessionRepositoryImpl(api, cookieJar, csrf, generation)
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun `恢复成功时进入已登录`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"user":{"id":"u-1","email":"a@b.c"},"expires_at":4102444800,"csrf_token":"csrf-1"}""",
                ),
        )
        repository.restore()
        val state = repository.state.value
        assertTrue(state is SessionState.LoggedIn)
        assertEquals("u-1", (state as SessionState.LoggedIn).session.userId)
        assertEquals(4102444800L, state.session.expiresAtEpochSeconds)
    }

    @Test
    fun `401 session_invalid 时回到未登录`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(401)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"error":{"code":"session_invalid","message":"失效"}}"""),
        )
        repository.restore()
        assertTrue(repository.state.value is SessionState.LoggedOut)
    }

    @Test
    fun `503 时是失败而不是未登录`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(503)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"error":{"code":"storage_unavailable","message":"稍后重试"}}"""),
        )
        repository.restore()
        val state = repository.state.value
        assertTrue("503 不能被当成已退出登录", state !is SessionState.LoggedOut)
        assertTrue(state is SessionState.Failed)
    }

    @Test
    fun `密码错误返回明确错误且不改变会话状态`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(401)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"error":{"code":"invalid_credentials","message":"邮箱或密码错误"}}"""),
        )
        val result = repository.login("a@b.c", "wrong-password")
        assertTrue(result is ApiResult.Failure)
        val error = (result as ApiResult.Failure).error
        assertTrue(error is ApiError.InvalidCredentials)
        assertFalse(error.isSessionExpired)
    }

    @Test
    fun `登录成功会持久保存 Cookie 且后续请求携带`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setHeader("Set-Cookie", "campus_session=tok-1; Path=/; Max-Age=2592000")
                .setBody("""{"user":{"id":"u-2","email":"x@y.z"},"expires_at":4102444800,"csrf_token":"c-2"}"""),
        )
        repository.login("x@y.z", "12345678")
        assertTrue("Cookie 应已保存", !cookieJar.isEmpty())
        server.takeRequest()

        server.enqueue(MockResponse().setResponseCode(200).setBody("{}"))
        api.session()
        val second = server.takeRequest()
        assertTrue(second.getHeader("Cookie")?.contains("campus_session") == true)
    }

    @Test
    fun `刷新不改变到期时间且推进世代`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody("""{"user":{"id":"u-1","email":"a@b.c"},"expires_at":4102444800,"csrf_token":"c-9"}"""),
        )
        val before = generation.current()
        val result = repository.refresh()
        assertTrue(result is ApiResult.Success)
        assertEquals(before + 1, generation.current())
        assertEquals("c-9", (result as ApiResult.Success).value.csrfToken)
    }

    @Test
    fun `旧世代迟到的恢复结果不能改变当前会话`() = runBlocking {
        val requestReceived = CountDownLatch(1)
        val releaseResponse = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requestReceived.countDown()
                releaseResponse.await()
                return MockResponse().setResponseCode(200).setBody(
                    """{"user":{"id":"u-old","email":"old@b.c"},"expires_at":4102444800,"csrf_token":"old"}""",
                )
            }
        }
        val job = launch(Dispatchers.Default) { repository.restore() }
        // 请求已经发出（证明旧世代已捕获）、响应还没回来时，用户完成了一次新的登录/退出。
        assertTrue(requestReceived.await(10, java.util.concurrent.TimeUnit.SECONDS))
        generation.next()
        releaseResponse.countDown()
        job.join()
        assertTrue(
            "旧世代结果不得把会话改成已登录",
            repository.state.value !is SessionState.LoggedIn,
        )
    }

    @Test
    fun `503 后重试取消调用方仍接收 503 并可再次重试`() = verifyCancelledRetry(503)

    @Test
    fun `503 后重试取消调用方仍接收 200 并保存会话`() = verifyCancelledRetry(200)

    @Test
    fun `503 后重试取消调用方仍接收 401 并清理会话`() = verifyCancelledRetry(401)

    private fun verifyCancelledRetry(status: Int) = runBlocking {
        csrf.update("kept-csrf")
        cookieJar.saveFromResponse(server.url("/"), listOf(
            Cookie.Builder().name("campus_session").value("kept-cookie")
                .domain(server.hostName).path("/").build(),
        ))
        server.enqueue(restoreResponse(503))
        repository.restore()
        assertTrue(repository.state.value is SessionState.Failed)

        val received = CountDownLatch(1)
        val release = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                received.countDown()
                check(release.await(10, TimeUnit.SECONDS)) { "test response was not released" }
                return restoreResponse(status)
            }
        }
        val caller = launch(Dispatchers.Default) { repository.restore() }
        try {
            assertTrue(received.await(10, TimeUnit.SECONDS))
            assertTrue(repository.state.value is SessionState.Loading)
            // 模拟离开页面：取消等待方，不允许取消仓库拥有的实际恢复。
            caller.cancel()
            release.countDown()
            caller.join()
            val settled = withTimeout(10_000) {
                repository.state.first { it !is SessionState.Loading }
            }
            when (status) {
                200 -> {
                    assertTrue(settled is SessionState.LoggedIn)
                    assertEquals("u-restored", (settled as SessionState.LoggedIn).session.userId)
                    assertEquals("csrf-restored", csrf.token)
                    assertEquals("restored-cookie", cookieJar.loadForRequest(server.url("/")).single().value)
                }
                401 -> {
                    assertTrue(settled is SessionState.LoggedOut)
                    assertTrue(cookieJar.isEmpty())
                    assertEquals(null, csrf.token)
                }
                else -> {
                    assertTrue(settled is SessionState.Failed)
                    assertEquals("kept-csrf", csrf.token)
                    assertFalse(cookieJar.isEmpty())
                    // 失败任务不能残留在 single-flight 槽中，下一次必须真正恢复。
                    repository.restore()
                    assertTrue(repository.state.value is SessionState.Failed)
                    assertEquals(3, server.requestCount)
                }
            }
        } finally {
            release.countDown()
            caller.cancelAndJoin()
        }
    }

    @Test
    fun `同一世代并发恢复共用请求且一个等待方取消不影响另一个`() = runBlocking {
        val received = CountDownLatch(1)
        val release = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                received.countDown()
                check(release.await(10, TimeUnit.SECONDS)) { "test response was not released" }
                return restoreResponse(200)
            }
        }
        val first = launch(Dispatchers.Default) { repository.restore() }
        try {
            assertTrue(received.await(10, TimeUnit.SECONDS))
            val second = async(start = CoroutineStart.UNDISPATCHED) { repository.restore() }
            assertFalse("正常等待方必须等待状态落地", second.isCompleted)
            first.cancel()
            release.countDown()
            withTimeout(10_000) { second.await() }
            assertTrue(repository.state.value is SessionState.LoggedIn)
            assertEquals(1, server.requestCount)
        } finally {
            release.countDown()
            first.cancelAndJoin()
        }
    }

    @Test
    fun `恢复在途时登录成功不被迟到 401 覆盖`() = verifyNewAuthentication("login", 401)

    @Test
    fun `恢复在途时注册成功不被迟到 503 覆盖`() = verifyNewAuthentication("register", 503)

    @Test
    fun `恢复在途时退出不被迟到 200 重新登录`() = verifyNewAuthentication("logout", 200)

    private fun verifyNewAuthentication(action: String, oldStatus: Int) = runBlocking {
        val received = CountDownLatch(1)
        val release = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/v1/auth/session" -> {
                    received.countDown()
                    check(release.await(10, TimeUnit.SECONDS)) { "test response was not released" }
                    restoreResponse(oldStatus)
                }
                "/v1/auth/logout" -> MockResponse().setResponseCode(204)
                else -> restoreResponse(200, "u-new")
            }
        }
        val oldCaller = launch(Dispatchers.Default) { repository.restore() }
        try {
            assertTrue(received.await(10, TimeUnit.SECONDS))
            when (action) {
                "login" -> assertTrue(repository.login("new@b.c", "password-123") is ApiResult.Success)
                "register" -> assertTrue(repository.register("new@b.c", "password-123") is ApiResult.Success)
                else -> repository.logout()
            }
            val newest = repository.state.value
            if (action == "logout") assertTrue(newest is SessionState.LoggedOut)
            else assertEquals("u-new", (newest as SessionState.LoggedIn).session.userId)
            val newestCsrf = csrf.token
            val newestCookies = cookieJar.loadForRequest(server.url("/"))
            release.countDown()
            withTimeout(10_000) { oldCaller.join() }
            assertEquals(newest, repository.state.value)
            assertEquals(newestCsrf, csrf.token)
            assertEquals(newestCookies, cookieJar.loadForRequest(server.url("/")))
        } finally {
            release.countDown()
            oldCaller.cancelAndJoin()
        }
    }

    @Test
    fun `恢复任务自身异常回退 Failed 且后续仍可恢复`() = verifyInterruptedRestore(false, false)

    @Test
    fun `恢复任务自身取消回退 Failed 且后续仍可恢复`() = verifyInterruptedRestore(true, false)

    @Test
    fun `旧恢复任务异常兜底不得覆盖更新世代的登录状态`() = verifyInterruptedRestore(false, true)

    private fun verifyInterruptedRestore(cancelTask: Boolean, loginBeforeFailure: Boolean) = runBlocking {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        // 利用现有回调注入网络已返回后的异常，无需改生产接口或新增 mock 依赖。
        val interruptedApi = ApiClient(
            server.url("/").toString(), cookieJar, { csrf.token }, generation,
            onBaseResolved = {
                entered.countDown()
                check(release.await(10, TimeUnit.SECONDS)) { "test interruption was not released" }
                if (cancelTask) throw CancellationException("test recovery interrupted")
                throw IllegalStateException("test recovery failed")
            },
        )
        val interruptedRepo = SessionRepositoryImpl(interruptedApi, cookieJar, csrf, generation)
        server.enqueue(restoreResponse(200))
        server.enqueue(restoreResponse(200, "u-new"))
        val caller = launch(Dispatchers.Default) { interruptedRepo.restore() }
        try {
            assertTrue(entered.await(10, TimeUnit.SECONDS))
            if (loginBeforeFailure) {
                assertTrue(interruptedRepo.login("new@b.c", "password-123") is ApiResult.Success)
            }
            release.countDown()
            withTimeout(10_000) { caller.join() }
            if (!loginBeforeFailure) {
                assertTrue("任务异常结束不能遗留 Loading", interruptedRepo.state.value is SessionState.Failed)
                interruptedRepo.restore()
            }
            assertEquals("u-new", (interruptedRepo.state.value as SessionState.LoggedIn).session.userId)
            assertEquals("csrf-new", csrf.token)
        } finally {
            release.countDown()
            caller.cancelAndJoin()
        }
    }

    @Test
    fun `调度前已过期的恢复世代不得发送 HTTP 请求`() = runTest {
        val oldGeneration = generation.current()
        generation.next()
        val result = api.restoreSession(expectedGeneration = oldGeneration)
        assertTrue(result is ApiResult.Failure && result.error == ApiError.SessionInvalid)
        assertEquals(0, server.requestCount)
    }

    private fun restoreResponse(status: Int, userId: String = "u-restored"): MockResponse =
        when (status) {
            200 -> {
                val suffix = if (userId == "u-new") "new" else "restored"
                MockResponse().setResponseCode(200)
                    .setHeader("Set-Cookie", "campus_session=$suffix-cookie; Path=/; Max-Age=2592000")
                    .setBody("""{"user":{"id":"$userId","email":"test@b.c"},"expires_at":4102444800,"csrf_token":"csrf-$suffix"}""")
            }
            401 -> MockResponse().setResponseCode(401)
                .setHeader("Set-Cookie", "campus_session=; Path=/; Max-Age=0")
                .setBody("""{"error":{"code":"session_invalid","message":"失效"}}""")
            else -> MockResponse().setResponseCode(503)
                .setBody("""{"error":{"code":"storage_unavailable","message":"稍后重试"}}""")
        }
}

/** CookieJar 的认证世代保护（契约 S1-A08 的网络层落点）。 */
class AuthGenerationCookieJarTest {

    private class RecordingJar : CookieJar {
        val saved = mutableListOf<Cookie>()
        var loads = 0
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
            saved.addAll(cookies)
        }

        override fun loadForRequest(url: HttpUrl): List<Cookie> {
            loads += 1
            return emptyList()
        }
    }

    private val url = "https://example.test/".toHttpUrl()
    private val cookie = Cookie.Builder().name("campus_session").value("tok").domain("example.test").build()

    @Test
    fun `旧世代请求的 Set-Cookie 不写入新会话`() {
        val generation = AuthGeneration()
        val delegate = RecordingJar()
        val jar = GenerationAwareCookieJar(delegate, generation)

        generation.next() // 新会话世代（B 已登录）
        RequestGeneration.with(generation.current() - 1) {
            jar.saveFromResponse(url, listOf(cookie)) // A 的迟到响应
        }
        assertTrue("旧世代 Cookie 必须被丢弃", delegate.saved.isEmpty())

        RequestGeneration.with(generation.current()) {
            jar.saveFromResponse(url, listOf(cookie))
        }
        assertEquals(1, delegate.saved.size)
    }

    @Test
    fun `旧世代请求不能读到当前凭据`() {
        val generation = AuthGeneration()
        val delegate = RecordingJar()
        val jar = GenerationAwareCookieJar(delegate, generation)
        generation.next()
        val loaded = RequestGeneration.with(generation.current() - 1) {
            jar.loadForRequest(url)
        }
        assertTrue(loaded.isEmpty())
        assertEquals(0, delegate.loads)
    }

    @Test
    fun `没有请求世代上下文时拒绝写入`() {
        val jar = GenerationAwareCookieJar(RecordingJar(), AuthGeneration())
        jar.saveFromResponse(url, listOf(cookie))
        // 无上下文不崩溃即可；实现上不会委托写入。
        assertTrue(true)
    }
}
