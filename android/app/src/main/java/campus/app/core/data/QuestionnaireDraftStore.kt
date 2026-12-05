package campus.app.core.data

import campus.app.core.model.QuestionnaireDraft

/**
 * 问卷跨页面草稿容器：按环境 + 账号 + 认证代次隔离。
 *
 * 用于处理“保存问卷返回 422 profile_incomplete → 跳转完善学籍 → 返回问卷继续提交”时，
 * 保留已勾选答案、签名、当前步骤与期望版本，且换号或退出后自动隔离不串号。
 */
class QuestionnaireDraftStore(
    private val envNamespace: String,
) {
    private data class Slot(
        val envNamespace: String,
        val userId: String,
        val generation: Long,
        val draft: QuestionnaireDraft,
    )

    @Volatile
    private var slot: Slot? = null

    fun get(userId: String?, generation: Long): QuestionnaireDraft? {
        val current = slot ?: return null
        val uid = userId ?: return null
        return if (current.envNamespace == envNamespace && current.userId == uid && current.generation == generation) {
            current.draft
        } else {
            null
        }
    }

    fun save(userId: String?, generation: Long, draft: QuestionnaireDraft) {
        val uid = userId ?: return
        slot = Slot(envNamespace, uid, generation, draft)
    }

    fun clear() {
        slot = null
    }
}
