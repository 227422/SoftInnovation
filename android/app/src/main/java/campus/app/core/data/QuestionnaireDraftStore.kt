package campus.app.core.data

import campus.app.core.cache.CacheKey
import campus.app.core.model.QuestionnaireDraft
import campus.app.core.network.JsonKit
import campus.app.core.network.int
import campus.app.core.network.long
import campus.app.core.network.obj
import campus.app.core.network.str
import campus.app.core.network.strList
import campus.app.core.storage.KeyValueStore
import campus.app.core.storage.MemoryKeyValueStore
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * 问卷跨页面草稿容器：持久化到 [KeyValueStore]，按环境 + 账号隔离。
 *
 * - 支持补学籍期间旋转屏幕 / Activity 重建后完整恢复未提交的答案、签名、步骤与期望版本；
 * - 严格按环境与 userId 隔离，不串号；提交成功、主动退出问卷或账号退出/切换时立即清除。
 */
class QuestionnaireDraftStore(
    private val envNamespace: String,
    private val store: KeyValueStore = MemoryKeyValueStore(),
) {

    fun get(userId: String?): QuestionnaireDraft? {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return null
        val raw = store.getString(CacheKey.questionnaireDraft(envNamespace, uid)) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val answersObj = obj.obj("answers")
        val answers = if (answersObj == null) {
            emptyMap()
        } else {
            answersObj.keys.associateWith { key -> answersObj.strList(key) }
        }
        return QuestionnaireDraft(
            questionnaireVersion = obj.int("questionnaire_version") ?: return null,
            version = obj.long("version") ?: return null,
            answers = answers,
            signature = obj.str("signature").orEmpty(),
            initialSignature = obj.str("initial_signature").orEmpty(),
            step = obj.int("step") ?: 0,
        )
    }

    fun save(userId: String?, draft: QuestionnaireDraft) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        val key = CacheKey.questionnaireDraft(envNamespace, uid)
        val payload = buildJsonObject {
            put("questionnaire_version", draft.questionnaireVersion)
            put("version", draft.version)
            put("answers", buildJsonObject {
                draft.answers.forEach { (qid, options) ->
                    put(qid, JsonArray(options.map { JsonPrimitive(it) }))
                }
            })
            put("signature", draft.signature)
            put("initial_signature", draft.initialSignature)
            put("step", draft.step)
        }
        store.putString(key, payload.toString())
        rememberKey(key)
    }

    fun clearFor(userId: String?) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        val key = CacheKey.questionnaireDraft(envNamespace, uid)
        store.remove(key)
        val indexKey = CacheKey.questionnaireDraftIndex(envNamespace)
        val kept = readIndex(indexKey).filterNot { it == key }
        if (kept.isEmpty()) {
            store.remove(indexKey)
        } else {
            store.putString(indexKey, JsonArray(kept.map { JsonPrimitive(it) }).toString())
        }
    }

    fun clearAll() {
        val indexKey = CacheKey.questionnaireDraftIndex(envNamespace)
        for (key in readIndex(indexKey)) {
            store.remove(key)
        }
        store.remove(indexKey)
    }

    private fun rememberKey(key: String) {
        val indexKey = CacheKey.questionnaireDraftIndex(envNamespace)
        val current = readIndex(indexKey)
        if (key in current) return
        store.putString(indexKey, JsonArray((current + key).map { JsonPrimitive(it) }).toString())
    }

    private fun readIndex(indexKey: String): List<String> {
        val raw = store.getString(indexKey) ?: return emptyList()
        val arr = JsonKit.parseElement(raw) as? JsonArray ?: return emptyList()
        return arr.mapNotNull { (it as? JsonPrimitive)?.content }
    }
}
