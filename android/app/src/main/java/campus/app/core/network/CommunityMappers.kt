package campus.app.core.network

import campus.app.core.model.CommunityAuthor
import campus.app.core.model.CommunityComment
import campus.app.core.model.CommunityPage
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityStatus
import campus.app.core.model.CommunityUserPage
import campus.app.core.model.PostBookmarkResult
import campus.app.core.model.PostLikeResult
import campus.app.core.model.PostType
import campus.app.core.model.PreviewComment
import campus.app.core.model.PublicProfile
import campus.app.core.model.ReportResult
import campus.app.core.model.UserFollowResult
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * 模块 6 社区与公开资料 JSON 严格映射，与后端 `community/schemas.py` 一一对应。
 * 必填字段缺失或类型不符返回 null，交由上层报结构异常而非静默拼凑假数据。
 */
object CommunityMappers {

    fun publicProfile(json: JsonObject): PublicProfile? {
        val available = strictStringList(json, "available_avatar_keys") ?: return null
        if (available.isEmpty()) return null
        val nickname = optionalStrictString(json, "nickname") ?: return null
        val avatarKey = optionalStrictString(json, "avatar_key") ?: return null
        return PublicProfile(
            nickname = nickname.value,
            avatarKey = avatarKey.value,
            availableAvatarKeys = available,
        )
    }

    fun author(json: JsonObject): CommunityAuthor? {
        val authorId = strictString(json, "author_id")?.takeIf { it.isNotBlank() } ?: return null
        val nickname = strictString(json, "nickname")?.takeIf { it.isNotBlank() } ?: return null
        val avatarKey = optionalStrictString(json, "avatar_key") ?: return null
        val grade = optionalStrictInt(json, "grade") ?: return null
        val stage = optionalStrictString(json, "education_stage") ?: return null
        val region = optionalStrictString(json, "region_name") ?: return null
        return CommunityAuthor(
            authorId = authorId,
            nickname = nickname,
            avatarKey = avatarKey.value,
            grade = grade.value,
            educationStage = stage.value,
            regionName = region.value,
        )
    }

    fun previewComment(json: JsonObject): PreviewComment? {
        val commentId = strictString(json, "comment_id")?.takeIf { it.isNotBlank() } ?: return null
        val authorId = strictString(json, "author_id")?.takeIf { it.isNotBlank() } ?: return null
        val nickname = strictString(json, "nickname")?.takeIf { it.isNotBlank() } ?: return null
        val body = strictString(json, "body") ?: return null
        val createdAt = strictString(json, "created_at")?.takeIf { it.isNotBlank() } ?: return null
        return PreviewComment(
            commentId = commentId,
            authorId = authorId,
            nickname = nickname,
            body = body,
            createdAt = createdAt,
        )
    }

    fun post(json: JsonObject, expectPreview: Boolean = false): CommunityPost? {
        val postId = strictString(json, "post_id")?.takeIf { it.isNotBlank() } ?: return null
        val authorObj = json.obj("author") ?: return null
        val author = author(authorObj) ?: return null
        val body = strictString(json, "body") ?: return null
        val topicTags = strictStringList(json, "topic_tags") ?: return null
        val postTypeRaw = optionalStrictString(json, "post_type") ?: return null
        val postType = if (postTypeRaw.value == null) {
            null
        } else {
            PostType.from(postTypeRaw.value) ?: return null
        }
        val noticeId = optionalStrictString(json, "notice_id") ?: return null
        val contestId = optionalStrictString(json, "contest_id") ?: return null
        val noticeTitle = optionalStrictString(json, "notice_title") ?: return null
        val contestName = optionalStrictString(json, "contest_name") ?: return null
        val status = CommunityStatus.from(strictString(json, "status")) ?: return null
        val createdAt = strictString(json, "created_at")?.takeIf { it.isNotBlank() } ?: return null
        val version = strictLong(json, "version") ?: return null
        val liked = strictBool(json, "liked") ?: return null
        val likeCount = strictInt(json, "like_count") ?: return null
        val bookmarked = strictBool(json, "bookmarked") ?: return null
        val bookmarkCount = strictInt(json, "bookmark_count") ?: return null
        val commentCount = strictInt(json, "comment_count") ?: return null

        val preview = if (expectPreview || json.containsKey("preview_comments")) {
            val arr = json["preview_comments"] as? JsonArray ?: return null
            val list = ArrayList<PreviewComment>(arr.size)
            for (el in arr) {
                val obj = el as? JsonObject ?: return null
                list += previewComment(obj) ?: return null
            }
            list
        } else {
            emptyList()
        }

        return CommunityPost(
            postId = postId,
            author = author,
            body = body,
            topicTags = topicTags,
            postType = postType,
            noticeId = noticeId.value,
            contestId = contestId.value,
            noticeTitle = noticeTitle.value,
            contestName = contestName.value,
            status = status,
            createdAt = createdAt,
            version = version,
            liked = liked,
            likeCount = likeCount,
            bookmarked = bookmarked,
            bookmarkCount = bookmarkCount,
            commentCount = commentCount,
            previewComments = preview,
        )
    }

    fun postPage(json: JsonObject): CommunityPage<CommunityPost>? {
        val arr = json["items"] as? JsonArray ?: return null
        val nextCursor = optionalStrictString(json, "next_cursor") ?: return null
        val items = ArrayList<CommunityPost>(arr.size)
        for (el in arr) {
            val obj = el as? JsonObject ?: return null
            items += post(obj, expectPreview = true) ?: return null
        }
        return CommunityPage(items = items, nextCursor = nextCursor.value)
    }

    fun comment(json: JsonObject): CommunityComment? {
        val commentId = strictString(json, "comment_id")?.takeIf { it.isNotBlank() } ?: return null
        val postId = strictString(json, "post_id")?.takeIf { it.isNotBlank() } ?: return null
        val authorObj = json.obj("author") ?: return null
        val author = author(authorObj) ?: return null
        val body = strictString(json, "body") ?: return null
        val status = CommunityStatus.from(strictString(json, "status")) ?: return null
        val createdAt = strictString(json, "created_at")?.takeIf { it.isNotBlank() } ?: return null
        val replyId = optionalStrictString(json, "reply_to_comment_id") ?: return null
        val replyNickname = optionalStrictString(json, "reply_to_nickname") ?: return null
        return CommunityComment(
            commentId = commentId,
            postId = postId,
            author = author,
            body = body,
            status = status,
            createdAt = createdAt,
            replyToCommentId = replyId.value,
            replyToNickname = replyNickname.value,
        )
    }

    fun commentPage(json: JsonObject): CommunityPage<CommunityComment>? {
        val arr = json["items"] as? JsonArray ?: return null
        val nextCursor = optionalStrictString(json, "next_cursor") ?: return null
        val items = ArrayList<CommunityComment>(arr.size)
        for (el in arr) {
            val obj = el as? JsonObject ?: return null
            items += comment(obj) ?: return null
        }
        return CommunityPage(items = items, nextCursor = nextCursor.value)
    }

    fun likeResult(json: JsonObject): PostLikeResult? {
        val postId = strictString(json, "post_id")?.takeIf { it.isNotBlank() } ?: return null
        val liked = strictBool(json, "liked") ?: return null
        val likeCount = strictInt(json, "like_count") ?: return null
        return PostLikeResult(postId = postId, liked = liked, likeCount = likeCount)
    }

    fun bookmarkResult(json: JsonObject): PostBookmarkResult? {
        val postId = strictString(json, "post_id")?.takeIf { it.isNotBlank() } ?: return null
        val bookmarked = strictBool(json, "bookmarked") ?: return null
        val bookmarkCount = strictInt(json, "bookmark_count") ?: return null
        return PostBookmarkResult(postId = postId, bookmarked = bookmarked, bookmarkCount = bookmarkCount)
    }

    fun reportResult(json: JsonObject): ReportResult? {
        val reportId = strictString(json, "report_id")?.takeIf { it.isNotBlank() } ?: return null
        val status = strictString(json, "status")?.takeIf { it.isNotBlank() } ?: return null
        return ReportResult(reportId = reportId, status = status)
    }

    /** 后端 UserPage 继承自 Author，字段在顶层展开。 */
    fun userPage(json: JsonObject): CommunityUserPage? {
        val author = author(json) ?: return null
        val signature = optionalStrictString(json, "signature") ?: return null
        val postCount = strictInt(json, "post_count") ?: return null
        val followerCount = strictInt(json, "follower_count") ?: return null
        val followingCount = strictInt(json, "following_count") ?: return null
        val isFollowing = strictBool(json, "is_following") ?: return null
        val isSelf = strictBool(json, "is_self") ?: return null
        return CommunityUserPage(
            author = author,
            signature = signature.value,
            postCount = postCount,
            followerCount = followerCount,
            followingCount = followingCount,
            isFollowing = isFollowing,
            isSelf = isSelf,
        )
    }

    fun followResult(json: JsonObject): UserFollowResult? {
        val userId = strictString(json, "user_id")?.takeIf { it.isNotBlank() } ?: return null
        val following = strictBool(json, "following") ?: return null
        val followerCount = strictInt(json, "follower_count") ?: return null
        return UserFollowResult(userId = userId, following = following, followerCount = followerCount)
    }

    // ---------------------------------------------------------------- 严格基础解析

    private data class Nullable<T>(val value: T?)

    private fun strictString(obj: JsonObject, key: String): String? {
        val p = obj[key] as? JsonPrimitive ?: return null
        return if (p.isString) p.content else null
    }

    private fun optionalStrictString(obj: JsonObject, key: String): Nullable<String>? {
        val el = obj[key] ?: return Nullable(null)
        if (el is JsonNull) return Nullable(null)
        val p = el as? JsonPrimitive ?: return null
        return if (p.isString) Nullable(p.content) else null
    }

    private fun strictInt(obj: JsonObject, key: String): Int? {
        val p = obj[key] as? JsonPrimitive ?: return null
        if (p.isString) return null
        return p.content.toIntOrNull()
    }

    private fun optionalStrictInt(obj: JsonObject, key: String): Nullable<Int>? {
        val el = obj[key] ?: return Nullable(null)
        if (el is JsonNull) return Nullable(null)
        val p = el as? JsonPrimitive ?: return null
        if (p.isString) return null
        val n = p.content.toIntOrNull() ?: return null
        return Nullable(n)
    }

    private fun strictLong(obj: JsonObject, key: String): Long? {
        val p = obj[key] as? JsonPrimitive ?: return null
        if (p.isString) return null
        return p.content.toLongOrNull()
    }

    private fun strictBool(obj: JsonObject, key: String): Boolean? {
        val p = obj[key] as? JsonPrimitive ?: return null
        if (p.isString) return null
        return when (p.content) {
            "true" -> true
            "false" -> false
            else -> null
        }
    }

    private fun strictStringList(obj: JsonObject, key: String): List<String>? {
        val arr = obj[key] as? JsonArray ?: return null
        val result = ArrayList<String>(arr.size)
        for (el in arr) {
            val p = el as? JsonPrimitive ?: return null
            if (!p.isString) return null
            result += p.content
        }
        return result
    }
}
