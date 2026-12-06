package campus.app.feature.community

import campus.app.core.model.CommunityComment
import campus.app.core.model.CommunityPost
import campus.app.core.model.PostBookmarkResult
import campus.app.core.model.PostLikeResult

internal data class CommentCreateOutcome(
    val localNewComments: List<CommunityComment>,
    val updatedPost: CommunityPost?,
    val needsServerCountCalibration: Boolean,
)

/**
 * 帖子详情页的纯状态合并逻辑（无 Compose/Android 依赖，便于单测覆盖并发与幂等重放竞态）。
 */
internal object PostDetailStateLogic {

    /** 合并分页评论与本页新建评论，剔除已确认删除的评论，保持顺序且不重复。 */
    fun displayedComments(
        pagedComments: List<CommunityComment>,
        localNewComments: List<CommunityComment>,
        deletedCommentIds: Set<String>,
    ): List<CommunityComment> {
        val visiblePaged = pagedComments.filterNot { it.commentId in deletedCommentIds }
        val pagedIds = visiblePaged.map { it.commentId }.toSet()
        val visibleNew = localNewComments.filterNot {
            it.commentId in deletedCommentIds || it.commentId in pagedIds
        }
        return visiblePaged + visibleNew
    }

    /** 仅合并点赞字段，避免覆写并行收藏或评论总数。 */
    fun mergeLike(current: CommunityPost?, result: PostLikeResult): CommunityPost? {
        if (current == null || current.postId != result.postId) return current
        return current.copy(liked = result.liked, likeCount = result.likeCount)
    }

    /** 仅合并收藏字段，避免覆写并行点赞或评论总数。 */
    fun mergeBookmark(current: CommunityPost?, result: PostBookmarkResult): CommunityPost? {
        if (current == null || current.postId != result.postId) return current
        return current.copy(bookmarked = result.bookmarked, bookmarkCount = result.bookmarkCount)
    }

    /** 仅用服务端权威详情校准评论总数，避免覆写并行点赞/收藏状态。 */
    fun calibrateCommentCount(current: CommunityPost?, authoritative: CommunityPost): CommunityPost? {
        if (current == null || current.postId != authoritative.postId) return current
        return current.copy(commentCount = authoritative.commentCount)
    }

    /**
     * 处理发表评论成功后的本地合并：
     * - 复用幂等键（恢复草稿或断网重放）或本地已含该评论 ID 时，不盲目 +1，标记需拉取服务端权威总数，
     *   仅以已展示条数作为下界保底；
     * - 全新提交且本地尚无该 ID 时即时 +1。
     */
    fun onCommentCreated(
        currentPost: CommunityPost?,
        pagedComments: List<CommunityComment>,
        localNewComments: List<CommunityComment>,
        deletedCommentIds: Set<String>,
        created: CommunityComment,
        reusedIdempotencyKey: Boolean,
    ): CommentCreateOutcome {
        val alreadyVisible = pagedComments.any { it.commentId == created.commentId } ||
            localNewComments.any { it.commentId == created.commentId }
        val nextLocalNew = if (!alreadyVisible && created.commentId !in deletedCommentIds) {
            localNewComments + created
        } else {
            localNewComments
        }
        val visibleCount = displayedComments(pagedComments, nextLocalNew, deletedCommentIds).size
        val needsCalibration = reusedIdempotencyKey || alreadyVisible
        val nextPost = if (currentPost == null || currentPost.postId != created.postId) {
            currentPost
        } else if (needsCalibration) {
            currentPost.copy(commentCount = maxOf(currentPost.commentCount, visibleCount))
        } else {
            currentPost.copy(commentCount = maxOf(currentPost.commentCount + 1, visibleCount))
        }
        return CommentCreateOutcome(
            localNewComments = nextLocalNew,
            updatedPost = nextPost,
            needsServerCountCalibration = needsCalibration,
        )
    }

    /**
     * 处理删除评论成功后的本地状态：同一 commentId 至多扣减一次总数，不受并发评论重载影响。
     */
    fun onCommentDeleted(
        currentPost: CommunityPost?,
        postId: String,
        commentId: String,
        deletedCommentIds: Set<String>,
    ): Pair<Set<String>, CommunityPost?> {
        if (commentId in deletedCommentIds) return deletedCommentIds to currentPost
        val nextDeleted = deletedCommentIds + commentId
        val nextPost = if (currentPost != null && currentPost.postId == postId) {
            currentPost.copy(commentCount = (currentPost.commentCount - 1).coerceAtLeast(0))
        } else {
            currentPost
        }
        return nextDeleted to nextPost
    }
}
