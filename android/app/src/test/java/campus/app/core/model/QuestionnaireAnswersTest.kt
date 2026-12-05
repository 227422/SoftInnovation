package campus.app.core.model

import campus.app.core.data.QuestionnaireDraftStore
import campus.app.core.network.ApiResult
import campus.app.core.session.FakeSessionRepository
import campus.app.core.session.SessionState
import campus.app.core.storage.MemoryKeyValueStore
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class QuestionnaireAnswersTest {
    @Test
    fun `订阅计数只包含已选通知类别`() {
        fun count(vararg selections: String) =
            QuestionnaireAnswers(answers = mapOf("q2" to selections.toList())).subscribedCategoryCount

        assertEquals(0, count())
        assertEquals(0, count("q2_7"))
        assertEquals(2, count("q2_3", "q2_6"))
        assertEquals(4, count("q2_1", "q2_3", "q2_4", "q2_6"))
    }

    @Test
    fun `签名按 Unicode 码点限长 60，支持补充平面 emoji 且不归一化组合字符`() {
        val sixtyAscii = "a".repeat(60)
        assertTrue(SignatureRules.validate(sixtyAscii).valid)
        assertEquals(60, SignatureRules.validate(sixtyAscii).codePoints)

        val sixtyOneAscii = "a".repeat(61)
        assertFalse(SignatureRules.validate(sixtyOneAscii).valid)
        assertEquals(61, SignatureRules.validate(sixtyOneAscii).codePoints)

        // 每个 🚀 在 UTF-16 中占 2 个 char（length=120），但码点数为 60，必须合法
        val sixtyEmoji = "\uD83D\uDE80".repeat(60)
        assertEquals(120, sixtyEmoji.length)
        val emojiOk = SignatureRules.validate(sixtyEmoji)
        assertTrue(emojiOk.valid)
        assertEquals(60, emojiOk.codePoints)
        assertEquals(sixtyEmoji, emojiOk.normalized)

        val sixtyOneEmoji = "\uD83D\uDE80".repeat(61)
        val emojiTooLong = SignatureRules.validate(sixtyOneEmoji)
        assertFalse(emojiTooLong.valid)
        assertEquals(61, emojiTooLong.codePoints)

        // 组合字符 e + U+0301 按 2 个码点计数，不做 NFC 归一化
        val decomposed = "e\u0301"
        val combinedRes = SignatureRules.validate(decomposed)
        assertTrue(combinedRes.valid)
        assertEquals(2, combinedRes.codePoints)
        assertEquals(decomposed, combinedRes.normalized)
    }

    @Test
    fun `签名严格按 25 个 Unicode White_Space 去首尾空白且保留内部空白与控制符`() {
        // 首尾全角空格、NBSP、换行、制表符全部去掉；内部双空格保留
        val raw = "\u3000\u00A0\t  中南  计算机 \u2003\u2028\n"
        val result = SignatureRules.validate(raw)
        assertTrue(result.valid)
        assertEquals("中南  计算机", result.normalized)
        assertEquals(7, result.codePoints)

        // 纯契约空白自动转 null
        val blankOnly = " \t\n\r\u0085\u00A0\u1680\u2000\u200A\u2028\u2029\u202F\u205F\u3000"
        val blankResult = SignatureRules.validate(blankOnly)
        assertTrue(blankResult.valid)
        assertNull(blankResult.normalized)
        assertEquals(0, blankResult.codePoints)

        // 契约明确不包含 U+001C–001F（与 Python str.strip 区别），不能被误删
        val withFs = "\u001Cabc\u001F"
        val fsResult = SignatureRules.validate(withFs)
        assertEquals(withFs, fsResult.normalized)
        assertEquals(5, fsResult.codePoints)
    }

    @Test
    fun `问卷跨页草稿按账号隔离，旋转屏幕重建实例后可完整恢复并在退出后清除`() {
        val backingStore = campus.app.core.storage.MemoryKeyValueStore()
        val drafts = QuestionnaireDraftStore("LOCAL:http://127.0.0.1:8000", backingStore)
        val draft = QuestionnaireDraft(
            questionnaireVersion = 1,
            version = 2L,
            answers = mapOf("q2" to listOf("q2_1", "q2_4"), "q4" to listOf("q4_2")),
            signature = "热爱编程 \uD83D\uDE80",
            initialSignature = "",
            step = 3,
        )
        drafts.save("user-a", draft = draft)

        // 模拟旋转屏幕 / Activity 重建导致 AppContainer 和 DraftStore 重新创建
        val recreated = QuestionnaireDraftStore("LOCAL:http://127.0.0.1:8000", backingStore)
        assertEquals(draft, recreated.get("user-a"))
        assertNull("切号不能读到旧账号草稿", recreated.get("user-b"))

        val otherEnv = QuestionnaireDraftStore("REAL:https://example.org", backingStore)
        assertNull("不同环境不共享草稿", otherEnv.get("user-a"))

        recreated.clearFor("user-a")
        assertNull(recreated.get("user-a"))

        recreated.save("user-a", draft)
        recreated.clearAll()
        assertNull("退出登录 clearAll 必须彻底清除持久化草稿", recreated.get("user-a"))
    }

    @Test
    fun `demo 旋转屏幕重建会话后保持登录不误清草稿，主动退出后才清空`() = runBlocking {
        val backingStore = MemoryKeyValueStore()
        val envNamespace = "MOCK:"
        val sessionKey = "demo.session.$envNamespace"

        val sessionBefore = FakeSessionRepository(backingStore, sessionKey)
        val login = sessionBefore.login("demo@csu.edu.cn", "12345678")
        assertTrue(login is ApiResult.Success)
        val userId = (login as ApiResult.Success).value.userId

        val draft = QuestionnaireDraft(
            questionnaireVersion = 1,
            version = 0L,
            answers = mapOf("q2" to listOf("q2_1")),
            signature = "演示草稿",
            initialSignature = "",
            step = 2,
        )
        val draftsBefore = QuestionnaireDraftStore(envNamespace, backingStore)
        draftsBefore.save(userId, draft)

        // 模拟 demo 补学籍期间旋转屏幕：重建容器并执行 session.restore()
        val sessionAfter = FakeSessionRepository(backingStore, sessionKey)
        sessionAfter.restore()
        val restoredState = sessionAfter.state.value
        assertTrue("demo 重建后应恢复演示会话而不是回 LoggedOut", restoredState is SessionState.LoggedIn)
        assertEquals(userId, (restoredState as SessionState.LoggedIn).session.userId)

        val draftsAfter = QuestionnaireDraftStore(envNamespace, backingStore)
        assertEquals("未发生退出登录，持久化草稿必须保留", draft, draftsAfter.get(userId))

        // 主动退出登录后再重建，才返回 LoggedOut 并清除草稿
        sessionAfter.logout()
        assertTrue(sessionAfter.state.value is SessionState.LoggedOut)
        draftsAfter.clearAll()
        assertNull(draftsAfter.get(userId))

        val sessionAfterLogout = FakeSessionRepository(backingStore, sessionKey)
        sessionAfterLogout.restore()
        assertTrue("主动退出后再次恢复应停在 LoggedOut", sessionAfterLogout.state.value is SessionState.LoggedOut)
    }
}
