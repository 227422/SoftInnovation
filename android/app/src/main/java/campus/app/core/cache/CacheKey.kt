package campus.app.core.cache

import campus.app.core.model.NoticeQuery

/**
 * 本机缓存键（契约 08 第 7 节）。
 *
 * 至少包含：环境与规范化后端地址、用户、契约版本、类别/查询指纹；
 * 详情再含 notice_id 与展示依据的内容版本。
 * 换账号、换环境、通知改版之后，旧缓存不会被当成新结果。
 */
object CacheKey {

    fun list(
        envNamespace: String,
        userId: String,
        category: String,
        contractVersion: String,
    ): String = "feed|$envNamespace|$userId|$contractVersion|$category"

    fun syncList(envNamespace: String, userId: String, category: String): String =
        "sync|feed|$envNamespace|$userId|$category"

    fun detail(
        envNamespace: String,
        userId: String,
        noticeId: String,
        contentVersion: String?,
        factsVersion: String?,
    ): String = "detail|$envNamespace|$userId|$noticeId|${contentVersion ?: "-"}|${factsVersion ?: "-"}"

    fun syncDetail(envNamespace: String, userId: String, noticeId: String): String =
        "sync|detail|$envNamespace|$userId|$noticeId"

    fun follows(envNamespace: String, userId: String): String =
        "follows|$envNamespace|$userId"

    /** 关注状态合并记录的键：按环境 + 账号 + 通知隔离。 */
    fun followState(envNamespace: String, userId: String, noticeId: String): String =
        "follow.state|$envNamespace|$userId|$noticeId"

    /** v2 列表首屏缓存键：与旧 v1 响应格式彻底分开，包含环境、账号、视图与规范化筛选。 */
    fun listV2(envNamespace: String, userId: String, query: NoticeQuery): String {
        val norm = query.normalized()
        val cat = norm.category?.wire ?: "all"
        val q4 = if (norm.q4MatchOnly) "q4" else "any"
        val badge = norm.contestBadge?.wire ?: "any"
        return "v2.feed|$envNamespace|$userId|${norm.view.wire}|$cat|$q4|$badge"
    }

    fun syncListV2(envNamespace: String, userId: String, query: NoticeQuery): String =
        "sync|${listV2(envNamespace, userId, query)}"

    /** 记录某账号下已写入的所有 v2 列表缓存键，用于资料/问卷变更或 404 时批量失效。 */
    fun listIndexV2(envNamespace: String, userId: String): String =
        "v2.feed.index|$envNamespace|$userId"

    fun detailV2(envNamespace: String, userId: String, noticeId: String): String =
        "v2.detail|$envNamespace|$userId|$noticeId"

    fun syncDetailV2(envNamespace: String, userId: String, noticeId: String): String =
        "sync|v2.detail|$envNamespace|$userId|$noticeId"

    /** 问卷跨页草稿（按环境 + 账号隔离，用于补学籍期间旋转屏幕后恢复）。 */
    fun questionnaireDraft(envNamespace: String, userId: String): String =
        "v2.questionnaire.draft|$envNamespace|$userId"

    fun questionnaireDraftIndex(envNamespace: String): String =
        "v2.questionnaire.draft.index|$envNamespace"

    /** 社区发帖/编辑跨页草稿（按环境 + 账号 + 场景隔离，用于补学籍或旋转屏幕后恢复）。 */
    fun communityPostDraft(envNamespace: String, userId: String, scopeKey: String): String =
        "v2.community.post.draft|$envNamespace|$userId|$scopeKey"

    /** 社区评论跨页草稿（按环境 + 账号 + 帖子隔离，用于补学籍或旋转屏幕后恢复）。 */
    fun communityCommentDraft(envNamespace: String, userId: String, postId: String): String =
        "v2.community.comment.draft|$envNamespace|$userId|$postId"

    fun communityDraftIndex(envNamespace: String): String =
        "v2.community.draft.index|$envNamespace"
}
