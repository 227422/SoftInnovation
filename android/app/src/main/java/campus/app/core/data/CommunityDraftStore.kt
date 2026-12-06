package campus.app.core.data

import campus.app.core.cache.CacheKey
import campus.app.core.model.CommunityTopics
import campus.app.core.model.PostType
import campus.app.core.network.JsonKit
import campus.app.core.network.long
import campus.app.core.network.obj
import campus.app.core.network.str
import campus.app.core.network.strList
import campus.app.core.storage.KeyValueStore
import campus.app.core.storage.MemoryKeyValueStore
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * 发帖/编辑页跨页与旋转草稿。
 */
data class PostComposerDraft(
    val body: String = "",
    val topicTags: List<String> = emptyList(),
    val postType: PostType? = null,
    val expectedVersion: Long = 1L,
    val idempotencyKey: String? = null,
)

/**
 * 评论回复目标的轻量持久化摘要（避免恢复草稿时依赖原评论已加载）。
 */
data class CommentReplyTarget(
    val commentId: String,
    val authorNickname: String,
    val bodyPreview: String,
)

/**
 * 帖子评论输入区跨页与旋转草稿。
 */
data class CommentComposerDraft(
    val body: String = "",
    val replyTarget: CommentReplyTarget? = null,
    val idempotencyKey: String? = null,
)

/**
 * 社区跨页草稿容器：持久化到 [KeyValueStore]，严格按环境 + 账号隔离。
 *
 * - 支持触发 422 profile_incomplete 后跳转补学籍并返回、或旋转屏幕 / Activity 重建时恢复未提交输入与幂等键；
 * - 提交成功、主动取消、账号切换或退出登录时及时清除，不串号。
 */
class CommunityDraftStore(
    private val envNamespace: String,
    private val store: KeyValueStore = MemoryKeyValueStore(),
) {

    fun getPostDraft(userId: String?, scopeKey: String): PostComposerDraft? {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return null
        val raw = store.getString(CacheKey.communityPostDraft(envNamespace, uid, scopeKey)) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        return PostComposerDraft(
            body = obj.str("body").orEmpty(),
            topicTags = obj.strList("topic_tags").filter { CommunityTopics.isValid(it) }.distinct().take(3),
            postType = obj.str("post_type")?.let { PostType.from(it) },
            expectedVersion = obj.long("expected_version") ?: 1L,
            idempotencyKey = obj.str("idempotency_key")?.takeIf { it.isNotBlank() },
        )
    }

    fun savePostDraft(userId: String?, scopeKey: String, draft: PostComposerDraft) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        val key = CacheKey.communityPostDraft(envNamespace, uid, scopeKey)
        val payload = buildJsonObject {
            put("body", draft.body)
            put("topic_tags", JsonArray(draft.topicTags.map { JsonPrimitive(it) }))
            if (draft.postType != null) put("post_type", draft.postType.wire) else put("post_type", JsonNull)
            put("expected_version", draft.expectedVersion)
            if (draft.idempotencyKey != null) {
                put("idempotency_key", draft.idempotencyKey)
            } else {
                put("idempotency_key", JsonNull)
            }
        }
        store.putString(key, payload.toString())
        rememberKey(key)
    }

    fun clearPostDraft(userId: String?, scopeKey: String) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        removeKey(CacheKey.communityPostDraft(envNamespace, uid, scopeKey))
    }

    fun getCommentDraft(userId: String?, postId: String): CommentComposerDraft? {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return null
        val raw = store.getString(CacheKey.communityCommentDraft(envNamespace, uid, postId)) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val replyObj = obj.obj("reply_target")
        val reply = if (replyObj != null) {
            val cid = replyObj.str("comment_id")?.takeIf { it.isNotBlank() }
            val nick = replyObj.str("author_nickname").orEmpty()
            val preview = replyObj.str("body_preview").orEmpty()
            if (cid != null) CommentReplyTarget(cid, nick.ifBlank { "校园同学" }, preview) else null
        } else {
            null
        }
        return CommentComposerDraft(
            body = obj.str("body").orEmpty(),
            replyTarget = reply,
            idempotencyKey = obj.str("idempotency_key")?.takeIf { it.isNotBlank() },
        )
    }

    fun saveCommentDraft(userId: String?, postId: String, draft: CommentComposerDraft) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        if (draft.body.isEmpty() && draft.replyTarget == null && draft.idempotencyKey == null) {
            clearCommentDraft(uid, postId)
            return
        }
        val key = CacheKey.communityCommentDraft(envNamespace, uid, postId)
        val payload = buildJsonObject {
            put("body", draft.body)
            val reply = draft.replyTarget
            if (reply != null) {
                put(
                    "reply_target",
                    buildJsonObject {
                        put("comment_id", reply.commentId)
                        put("author_nickname", reply.authorNickname)
                        put("body_preview", reply.bodyPreview)
                    },
                )
            } else {
                put("reply_target", JsonNull)
            }
            if (draft.idempotencyKey != null) {
                put("idempotency_key", draft.idempotencyKey)
            } else {
                put("idempotency_key", JsonNull)
            }
        }
        store.putString(key, payload.toString())
        rememberKey(key)
    }

    fun clearCommentDraft(userId: String?, postId: String) {
        val uid = userId?.takeIf { it.isNotBlank() } ?: return
        removeKey(CacheKey.communityCommentDraft(envNamespace, uid, postId))
    }

    fun clearAll() {
        val indexKey = CacheKey.communityDraftIndex(envNamespace)
        for (key in readIndex(indexKey)) {
            store.remove(key)
        }
        store.remove(indexKey)
    }

    private fun removeKey(key: String) {
        store.remove(key)
        val indexKey = CacheKey.communityDraftIndex(envNamespace)
        val kept = readIndex(indexKey).filterNot { it == key }
        if (kept.isEmpty()) {
            store.remove(indexKey)
        } else {
            store.putString(indexKey, JsonArray(kept.map { JsonPrimitive(it) }).toString())
        }
    }

    private fun rememberKey(key: String) {
        val indexKey = CacheKey.communityDraftIndex(envNamespace)
        val current = readIndex(indexKey)
        if (key in current) return
        store.putString(indexKey, JsonArray((current + key).map { JsonPrimitive(it) }).toString())
    }

    private fun readIndex(indexKey: String): List<String> {
        val raw = store.getString(indexKey) ?: return emptyList()
        val arr = JsonKit.parseElement(raw) as? JsonArray ?: return emptyList()
        return arr.mapNotNull { (it as? JsonPrimitive)?.content }
    }

    companion object {
        fun postScopeKey(
            editPostId: String?,
            linkedNoticeId: String?,
            linkedContestId: String?,
        ): String = if (editPostId != null) {
            "edit:$editPostId"
        } else {
            "new:${linkedNoticeId.orEmpty()}:${linkedContestId.orEmpty()}"
        }
    }
}
