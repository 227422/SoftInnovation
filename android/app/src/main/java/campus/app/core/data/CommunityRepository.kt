package campus.app.core.data

import campus.app.core.model.AvatarPresets
import campus.app.core.model.CommunityAuthor
import campus.app.core.model.CommunityComment
import campus.app.core.model.CommunityPage
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityQuery
import campus.app.core.model.CommunitySort
import campus.app.core.model.CommunityStatus
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.CommunityTopics
import campus.app.core.model.CommunityUserPage
import campus.app.core.model.PostBookmarkResult
import campus.app.core.model.PostLikeResult
import campus.app.core.model.PostType
import campus.app.core.model.PreviewComment
import campus.app.core.model.Profile
import campus.app.core.model.PublicProfile
import campus.app.core.model.ReportResult
import campus.app.core.model.UserFollowResult
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.CommunityMappers
import campus.app.core.network.JsonKit
import campus.app.core.network.long
import campus.app.core.network.map
import campus.app.core.network.obj
import campus.app.core.network.objList
import campus.app.core.network.str
import campus.app.core.network.strList
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.KeyValueStore
import campus.app.core.storage.MemoryKeyValueStore
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.Instant
import java.util.UUID

/** 社区与公开资料仓库接口；页面只依赖此接口，真实联网与离线 demo 完全一致。 */
interface CommunityRepository {
    suspend fun publicProfile(): ApiResult<PublicProfile>

    suspend fun updatePublicProfile(
        nickname: String?,
        nicknameSpecified: Boolean,
        avatarKey: String?,
        avatarKeySpecified: Boolean,
    ): ApiResult<PublicProfile>

    suspend fun posts(
        query: CommunityQuery,
        cursor: String? = null,
        limit: Int = 20,
    ): ApiResult<CommunityPage<CommunityPost>>

    suspend fun postDetail(postId: String): ApiResult<CommunityPost>

    suspend fun createPost(
        body: String,
        topicTags: List<String>,
        postType: PostType? = null,
        noticeId: String? = null,
        contestId: String? = null,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<CommunityPost>

    suspend fun updatePost(
        postId: String,
        expectedVersion: Long,
        body: String? = null,
        bodySpecified: Boolean = false,
        topicTags: List<String>? = null,
        topicTagsSpecified: Boolean = false,
        postType: PostType? = null,
        postTypeSpecified: Boolean = false,
    ): ApiResult<CommunityPost>

    suspend fun deletePost(postId: String): ApiResult<Unit>

    suspend fun comments(
        postId: String,
        cursor: String? = null,
        limit: Int = 10,
    ): ApiResult<CommunityPage<CommunityComment>>

    suspend fun createComment(
        postId: String,
        body: String,
        replyToCommentId: String? = null,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<CommunityComment>

    suspend fun deleteComment(commentId: String): ApiResult<Unit>

    suspend fun setLike(postId: String, liked: Boolean): ApiResult<PostLikeResult>

    suspend fun setBookmark(postId: String, bookmarked: Boolean): ApiResult<PostBookmarkResult>

    suspend fun report(
        targetType: String,
        targetId: String,
        reason: String,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<ReportResult>

    suspend fun userPage(userId: String): ApiResult<CommunityUserPage>

    suspend fun setFollow(userId: String, following: Boolean): ApiResult<UserFollowResult>

    fun newIdempotencyKey(): String = UUID.randomUUID().toString()
}

/** 真实后端社区仓库：每次请求前固定会话代次与账号，拦截切号迟到响应。 */
class RealCommunityRepository(
    private val api: ApiClient,
    private val userIdProvider: () -> String?,
    private val authGeneration: AuthGeneration,
) : CommunityRepository {

    private suspend fun <T> guarded(block: suspend () -> ApiResult<T>): ApiResult<T> {
        val gen = authGeneration.current()
        val uid = userIdProvider()
        val result = block()
        if (authGeneration.current() != gen || userIdProvider() != uid) {
            return ApiResult.Failure(ApiError.SessionInvalid)
        }
        return result
    }

    override suspend fun publicProfile(): ApiResult<PublicProfile> = guarded {
        api.publicProfile().map { CommunityMappers.publicProfile(it) }
    }

    override suspend fun updatePublicProfile(
        nickname: String?,
        nicknameSpecified: Boolean,
        avatarKey: String?,
        avatarKeySpecified: Boolean,
    ): ApiResult<PublicProfile> = guarded {
        api.updatePublicProfile(
            nickname = nickname,
            nicknameSpecified = nicknameSpecified,
            avatarKey = avatarKey,
            avatarKeySpecified = avatarKeySpecified,
        ).map { CommunityMappers.publicProfile(it) }
    }

    override suspend fun posts(
        query: CommunityQuery,
        cursor: String?,
        limit: Int,
    ): ApiResult<CommunityPage<CommunityPost>> = guarded {
        val norm = query.normalized()
        api.communityPosts(
            sortWire = norm.sort.wire,
            topicTag = norm.topicTag,
            postTypeWire = norm.postType?.wire,
            noticeId = norm.noticeId,
            contestId = norm.contestId,
            followingOnly = norm.followingOnly,
            bookmarkedOnly = norm.bookmarkedOnly,
            authorId = norm.authorId,
            searchQuery = norm.searchQuery,
            cursor = cursor,
            limit = limit,
        ).map { CommunityMappers.postPage(it) }
    }

    override suspend fun postDetail(postId: String): ApiResult<CommunityPost> = guarded {
        api.communityPostDetail(postId).map { CommunityMappers.post(it, expectPreview = false) }
    }

    override suspend fun createPost(
        body: String,
        topicTags: List<String>,
        postType: PostType?,
        noticeId: String?,
        contestId: String?,
        idempotencyKey: String,
    ): ApiResult<CommunityPost> = guarded {
        api.createCommunityPost(
            bodyText = body,
            topicTags = topicTags,
            postTypeWire = postType?.wire,
            noticeId = noticeId,
            contestId = contestId,
            idempotencyKey = idempotencyKey,
        ).map { CommunityMappers.post(it, expectPreview = false) }
    }

    override suspend fun updatePost(
        postId: String,
        expectedVersion: Long,
        body: String?,
        bodySpecified: Boolean,
        topicTags: List<String>?,
        topicTagsSpecified: Boolean,
        postType: PostType?,
        postTypeSpecified: Boolean,
    ): ApiResult<CommunityPost> = guarded {
        api.updateCommunityPost(
            postId = postId,
            expectedVersion = expectedVersion,
            bodyText = body,
            bodySpecified = bodySpecified,
            topicTags = topicTags,
            topicTagsSpecified = topicTagsSpecified,
            postTypeWire = postType?.wire,
            postTypeSpecified = postTypeSpecified,
        ).map { CommunityMappers.post(it, expectPreview = false) }
    }

    override suspend fun deletePost(postId: String): ApiResult<Unit> = guarded {
        when (val res = api.deleteCommunityPost(postId)) {
            is ApiResult.Success -> ApiResult.Success(Unit)
            is ApiResult.Failure -> res
        }
    }

    override suspend fun comments(
        postId: String,
        cursor: String?,
        limit: Int,
    ): ApiResult<CommunityPage<CommunityComment>> = guarded {
        api.communityComments(postId = postId, cursor = cursor, limit = limit)
            .map { CommunityMappers.commentPage(it) }
    }

    override suspend fun createComment(
        postId: String,
        body: String,
        replyToCommentId: String?,
        idempotencyKey: String,
    ): ApiResult<CommunityComment> = guarded {
        api.createCommunityComment(
            postId = postId,
            bodyText = body,
            replyToCommentId = replyToCommentId,
            idempotencyKey = idempotencyKey,
        ).map { CommunityMappers.comment(it) }
    }

    override suspend fun deleteComment(commentId: String): ApiResult<Unit> = guarded {
        when (val res = api.deleteCommunityComment(commentId)) {
            is ApiResult.Success -> ApiResult.Success(Unit)
            is ApiResult.Failure -> res
        }
    }

    override suspend fun setLike(postId: String, liked: Boolean): ApiResult<PostLikeResult> = guarded {
        api.putCommunityLike(postId, liked).map { CommunityMappers.likeResult(it) }
    }

    override suspend fun setBookmark(postId: String, bookmarked: Boolean): ApiResult<PostBookmarkResult> = guarded {
        api.putCommunityBookmark(postId, bookmarked).map { CommunityMappers.bookmarkResult(it) }
    }

    override suspend fun report(
        targetType: String,
        targetId: String,
        reason: String,
        idempotencyKey: String,
    ): ApiResult<ReportResult> = guarded {
        api.createCommunityReport(
            targetType = targetType,
            targetId = targetId,
            reason = reason,
            idempotencyKey = idempotencyKey,
        ).map { CommunityMappers.reportResult(it) }
    }

    override suspend fun userPage(userId: String): ApiResult<CommunityUserPage> = guarded {
        api.communityUserPage(userId).map { CommunityMappers.userPage(it) }
    }

    override suspend fun setFollow(userId: String, following: Boolean): ApiResult<UserFollowResult> = guarded {
        api.putCommunityUserFollow(userId, following).map { CommunityMappers.followResult(it) }
    }
}

/**
 * 离线 demo 社区仓库：内置贴近中南计院日常的演示帖子（含挂靠离线通知的帖子），
 * 完整支持发帖/改帖/撤帖、分页评论与单层回复、点赞/收藏/举报、他人主页/关注、
 * 422 学籍门禁以及昵称与预设头像本地持久化。
 */
class OfflineCommunityRepository(
    private val store: KeyValueStore = MemoryKeyValueStore(),
    private val storagePrefix: String = "demo.community",
    private val userIdProvider: () -> String? = { "sample-user-a" },
    private val profileCompletedProvider: () -> Boolean = { true },
    private val profileProvider: () -> Profile? = { null },
    private val signatureProvider: () -> String? = { null },
    private val noticeTitleProvider: (String) -> String? = { defaultOfflineNoticeTitles[it] },
) : CommunityRepository {

    private data class StoredUser(
        val authorId: String,
        val nickname: String?,
        val avatarKey: String?,
        val grade: Int?,
        val educationStage: String?,
        val regionName: String?,
        val signature: String?,
    )

    private data class StoredPost(
        val postId: String,
        val authorId: String,
        val body: String,
        val topicTags: List<String>,
        val postType: PostType?,
        val noticeId: String?,
        val contestId: String?,
        val status: CommunityStatus,
        val createdAtEpochSec: Long,
        val createdAtIso: String,
        val version: Long,
    )

    private data class StoredComment(
        val commentId: String,
        val postId: String,
        val authorId: String,
        val body: String,
        val status: CommunityStatus,
        val createdAtEpochSec: Long,
        val createdAtIso: String,
        val replyToCommentId: String?,
        val sequence: Long,
    )

    private data class CommentCursor(
        val postId: String,
        val boundary: Long,
        val lastSeq: Long,
    )

    private val availableKeys: List<String> = AvatarPresets.all.map { it.key }
    private val demoUsers = linkedMapOf(
        "demo-author-lin" to StoredUser(
            authorId = "demo-author-lin",
            nickname = "林同学",
            avatarKey = "campus_01",
            grade = 3,
            educationStage = "undergraduate",
            regionName = "湖南长沙",
            signature = "大三计科，主要打算法赛和准备保研。",
        ),
        "demo-author-zhou" to StoredUser(
            authorId = "demo-author-zhou",
            nickname = "周学姐",
            avatarKey = "campus_06",
            grade = 4,
            educationStage = "undergraduate",
            regionName = "广东深圳",
            signature = "刚走完推免流程，欢迎学弟学妹在帖子下提问。",
        ),
        "demo-author-chen" to StoredUser(
            authorId = "demo-author-chen",
            nickname = "陈工",
            avatarKey = "campus_02",
            grade = 2,
            educationStage = "undergraduate",
            regionName = "湖北武汉",
            signature = "正在找职规赛和数模队友，会写 Python/Kotlin。",
        ),
    )

    private val posts = mutableListOf(
        StoredPost(
            postId = "demo-post-1",
            authorId = "demo-author-zhou",
            body = "刚整理完今年计算机学院推免实施细则的几个关键坑点：\n1. 科研论文和竞赛加分认定看官方细则的截止时间，不要只听往届口头传言；\n2. 提前把成绩单和加分证明原件扫描好，免得最后一天手忙脚乱。",
            topicTags = listOf("postgrad_recommendation", "competition"),
            postType = PostType.ANSWER,
            noticeId = "85ed7e60523cf37e7a8baef209715558c044e122",
            contestId = null,
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796530000L,
            createdAtIso = "2026-12-06T04:06:40Z",
            version = 1L,
        ),
        StoredPost(
            postId = "demo-post-2",
            authorId = "demo-author-chen",
            body = "第十二届职业规划大赛计院院赛有一起准备的同学吗？大二计科，打算报成长赛道，想交流一下简历和 PPT 展示结构，也欢迎拿过奖的学长学姐指点。",
            topicTags = listOf("competition", "employment"),
            postType = PostType.HELP,
            noticeId = "2a3f6473e4b903038056989816f0d6e4f7f58700",
            contestId = null,
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796524000L,
            createdAtIso = "2026-12-06T02:26:40Z",
            version = 1L,
        ),
        StoredPost(
            postId = "demo-post-3",
            authorId = "demo-author-lin",
            body = "分享一份大一到大三打数模国赛和 ICPC 的踩坑经验：大一先刷基础题打蓝桥杯练手，大二暑假提前找好数院建模队友参加校内培训选拔，别等 6 月报名截止才临时组队。",
            topicTags = listOf("competition", "course"),
            postType = PostType.ANSWER,
            noticeId = null,
            contestId = "C01",
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796518000L,
            createdAtIso = "2026-12-06T00:46:40Z",
            version = 1L,
        ),
        StoredPost(
            postId = "demo-post-4",
            authorId = "demo-author-lin",
            body = "打算明年投暑期实习说明会，有没有同样准备后端/安卓开发的同学一起刷 LeetCode Hot 100 和互相模拟面试？",
            topicTags = listOf("employment", "course"),
            postType = PostType.HELP,
            noticeId = "demo-cse-employment",
            contestId = null,
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796512000L,
            createdAtIso = "2026-12-05T23:06:40Z",
            version = 1L,
        ),
    )

    private val comments = mutableListOf(
        StoredComment(
            commentId = "demo-comment-1",
            postId = "demo-post-1",
            authorId = "demo-author-chen",
            body = "太及时了！请问跨学科竞赛加分上限在细则哪一页看？",
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796530600L,
            createdAtIso = "2026-12-06T04:16:40Z",
            replyToCommentId = null,
            sequence = 1L,
        ),
        StoredComment(
            commentId = "demo-comment-2",
            postId = "demo-post-1",
            authorId = "demo-author-zhou",
            body = "直接点上面那条关联通知，正文附件的实施细则第三章有完整加分表。",
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796531200L,
            createdAtIso = "2026-12-06T04:26:40Z",
            replyToCommentId = "demo-comment-1",
            sequence = 2L,
        ),
        StoredComment(
            commentId = "demo-comment-3",
            postId = "demo-post-2",
            authorId = "demo-author-lin",
            body = "去年参加过成长赛道，答辩重点讲清楚职业目标和已做的项目闭环。",
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = 1796526000L,
            createdAtIso = "2026-12-06T03:00:00Z",
            replyToCommentId = null,
            sequence = 3L,
        ),
    )

    private var nextCommentSeq: Long = 4L

    private val likes = mutableMapOf<String, MutableSet<String>>(
        "demo-post-1" to mutableSetOf("demo-author-lin", "demo-author-chen"),
        "demo-post-3" to mutableSetOf("demo-author-zhou"),
    )
    private val bookmarks = mutableMapOf<String, MutableSet<String>>(
        "demo-post-1" to mutableSetOf("demo-author-chen"),
    )
    private val follows = mutableMapOf<String, MutableSet<String>>(
        "demo-author-zhou" to mutableSetOf("demo-author-lin", "demo-author-chen"),
    )
    private val openReports = mutableMapOf<String, String>()
    private val postIdempotency = mutableMapOf<String, Pair<String, String>>()
    private val commentIdempotency = mutableMapOf<String, Pair<String, String>>()

    private val stateStorageKey: String = "$storagePrefix.state.v1"

    init {
        restoreState()
    }

    private fun restoreState() {
        val raw = store.getString(stateStorageKey) ?: return
        val root = JsonKit.parseObject(raw) ?: return
        if (root["posts"] !is JsonArray) return

        val restoredPosts = root.objList("posts").mapNotNull { obj ->
            val postId = obj.str("post_id")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
            val authorId = obj.str("author_id")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
            val body = obj.str("body") ?: return@mapNotNull null
            val status = CommunityStatus.from(obj.str("status")) ?: return@mapNotNull null
            val epochSec = obj.long("created_at_epoch_sec") ?: return@mapNotNull null
            val iso = obj.str("created_at_iso") ?: return@mapNotNull null
            val version = obj.long("version") ?: 1L
            StoredPost(
                postId = postId,
                authorId = authorId,
                body = body,
                topicTags = obj.strList("topic_tags"),
                postType = PostType.from(obj.str("post_type")),
                noticeId = obj.str("notice_id")?.takeIf { it.isNotBlank() },
                contestId = obj.str("contest_id")?.takeIf { it.isNotBlank() },
                status = status,
                createdAtEpochSec = epochSec,
                createdAtIso = iso,
                version = version,
            )
        }

        val restoredComments = root.objList("comments").mapIndexedNotNull { idx, obj ->
            val commentId = obj.str("comment_id")?.takeIf { it.isNotBlank() } ?: return@mapIndexedNotNull null
            val postId = obj.str("post_id")?.takeIf { it.isNotBlank() } ?: return@mapIndexedNotNull null
            val authorId = obj.str("author_id")?.takeIf { it.isNotBlank() } ?: return@mapIndexedNotNull null
            val body = obj.str("body") ?: return@mapIndexedNotNull null
            val status = CommunityStatus.from(obj.str("status")) ?: return@mapIndexedNotNull null
            val epochSec = obj.long("created_at_epoch_sec") ?: return@mapIndexedNotNull null
            val iso = obj.str("created_at_iso") ?: return@mapIndexedNotNull null
            val seq = obj.long("sequence") ?: (idx + 1L)
            StoredComment(
                commentId = commentId,
                postId = postId,
                authorId = authorId,
                body = body,
                status = status,
                createdAtEpochSec = epochSec,
                createdAtIso = iso,
                replyToCommentId = obj.str("reply_to_comment_id")?.takeIf { it.isNotBlank() },
                sequence = seq,
            )
        }

        posts.clear()
        posts.addAll(restoredPosts)
        comments.clear()
        comments.addAll(restoredComments)
        val maxSeq = comments.maxOfOrNull { it.sequence } ?: 0L
        nextCommentSeq = maxOf(root.long("next_comment_seq") ?: 1L, maxSeq + 1L)

        likes.clear()
        root.obj("likes")?.let { mapObj ->
            for (k in mapObj.keys) {
                likes[k] = mapObj.strList(k).toMutableSet()
            }
        }
        bookmarks.clear()
        root.obj("bookmarks")?.let { mapObj ->
            for (k in mapObj.keys) {
                bookmarks[k] = mapObj.strList(k).toMutableSet()
            }
        }
        follows.clear()
        root.obj("follows")?.let { mapObj ->
            for (k in mapObj.keys) {
                follows[k] = mapObj.strList(k).toMutableSet()
            }
        }
        openReports.clear()
        root.obj("open_reports")?.let { mapObj ->
            for (k in mapObj.keys) {
                mapObj.str(k)?.let { openReports[k] = it }
            }
        }
        postIdempotency.clear()
        root.obj("post_idempotency")?.let { mapObj ->
            for (k in mapObj.keys) {
                val entry = mapObj.obj(k) ?: continue
                val sig = entry.str("sig") ?: continue
                val pid = entry.str("post_id") ?: continue
                postIdempotency[k] = sig to pid
            }
        }
        commentIdempotency.clear()
        root.obj("comment_idempotency")?.let { mapObj ->
            for (k in mapObj.keys) {
                val entry = mapObj.obj(k) ?: continue
                val sig = entry.str("sig") ?: continue
                val cid = entry.str("comment_id") ?: continue
                commentIdempotency[k] = sig to cid
            }
        }
    }

    private fun persistState() {
        val payload = buildJsonObject {
            put("next_comment_seq", nextCommentSeq)
            put(
                "posts",
                JsonArray(
                    posts.map { p ->
                        buildJsonObject {
                            put("post_id", p.postId)
                            put("author_id", p.authorId)
                            put("body", p.body)
                            put("topic_tags", JsonArray(p.topicTags.map { JsonPrimitive(it) }))
                            if (p.postType != null) put("post_type", p.postType.wire) else put("post_type", JsonNull)
                            if (p.noticeId != null) put("notice_id", p.noticeId) else put("notice_id", JsonNull)
                            if (p.contestId != null) put("contest_id", p.contestId) else put("contest_id", JsonNull)
                            put("status", p.status.wire)
                            put("created_at_epoch_sec", p.createdAtEpochSec)
                            put("created_at_iso", p.createdAtIso)
                            put("version", p.version)
                        }
                    },
                ),
            )
            put(
                "comments",
                JsonArray(
                    comments.map { c ->
                        buildJsonObject {
                            put("comment_id", c.commentId)
                            put("post_id", c.postId)
                            put("author_id", c.authorId)
                            put("body", c.body)
                            put("status", c.status.wire)
                            put("created_at_epoch_sec", c.createdAtEpochSec)
                            put("created_at_iso", c.createdAtIso)
                            if (c.replyToCommentId != null) {
                                put("reply_to_comment_id", c.replyToCommentId)
                            } else {
                                put("reply_to_comment_id", JsonNull)
                            }
                            put("sequence", c.sequence)
                        }
                    },
                ),
            )
            put(
                "likes",
                buildJsonObject {
                    likes.forEach { (k, v) -> put(k, JsonArray(v.map { JsonPrimitive(it) })) }
                },
            )
            put(
                "bookmarks",
                buildJsonObject {
                    bookmarks.forEach { (k, v) -> put(k, JsonArray(v.map { JsonPrimitive(it) })) }
                },
            )
            put(
                "follows",
                buildJsonObject {
                    follows.forEach { (k, v) -> put(k, JsonArray(v.map { JsonPrimitive(it) })) }
                },
            )
            put(
                "open_reports",
                buildJsonObject {
                    openReports.forEach { (k, v) -> put(k, v) }
                },
            )
            put(
                "post_idempotency",
                buildJsonObject {
                    postIdempotency.forEach { (k, pair) ->
                        put(
                            k,
                            buildJsonObject {
                                put("sig", pair.first)
                                put("post_id", pair.second)
                            },
                        )
                    }
                },
            )
            put(
                "comment_idempotency",
                buildJsonObject {
                    commentIdempotency.forEach { (k, pair) ->
                        put(
                            k,
                            buildJsonObject {
                                put("sig", pair.first)
                                put("comment_id", pair.second)
                            },
                        )
                    }
                },
            )
        }
        store.putString(stateStorageKey, payload.toString())
    }

    private fun currentUid(): String = userIdProvider() ?: "sample-user-a"

    private fun nicknameKey(uid: String) = "$storagePrefix.nickname.$uid"
    private fun avatarKeyPref(uid: String) = "$storagePrefix.avatar.$uid"

    private fun storedSelf(uid: String): StoredUser {
        val profile = profileProvider()
        return StoredUser(
            authorId = uid,
            nickname = store.getString(nicknameKey(uid))?.takeIf { it.isNotBlank() },
            avatarKey = store.getString(avatarKeyPref(uid))?.takeIf { it in availableKeys },
            grade = profile?.grade,
            educationStage = profile?.educationStage,
            regionName = profile?.regionName,
            signature = signatureProvider(),
        )
    }

    private fun findUser(userId: String): StoredUser? {
        val uid = currentUid()
        return if (userId == uid) storedSelf(uid) else demoUsers[userId]
    }

    private fun toAuthor(user: StoredUser): CommunityAuthor = CommunityAuthor(
        authorId = user.authorId,
        nickname = CommunityTextRules.normalizeNullable(user.nickname) ?: "校园同学",
        avatarKey = user.avatarKey,
        grade = user.grade,
        educationStage = user.educationStage,
        regionName = user.regionName,
    )

    private fun toPostView(post: StoredPost, viewer: String, includePreview: Boolean): CommunityPost {
        val authorUser = findUser(post.authorId) ?: StoredUser(post.authorId, null, null, null, null, null, null)
        val postLikes = likes[post.postId].orEmpty()
        val postBookmarks = bookmarks[post.postId].orEmpty()
        val visibleComments = comments.filter { it.postId == post.postId && it.status == CommunityStatus.VISIBLE }
        val previews = if (includePreview) {
            visibleComments
                .sortedByDescending { it.sequence }
                .take(2)
                .map { c ->
                    val cAuthor = findUser(c.authorId)?.let(::toAuthor)
                    PreviewComment(
                        commentId = c.commentId,
                        authorId = c.authorId,
                        nickname = cAuthor?.nickname ?: "校园同学",
                        body = c.body,
                        createdAt = c.createdAtIso,
                    )
                }
        } else {
            emptyList()
        }
        return CommunityPost(
            postId = post.postId,
            author = toAuthor(authorUser),
            body = post.body,
            topicTags = post.topicTags,
            postType = post.postType,
            noticeId = post.noticeId,
            contestId = post.contestId,
            noticeTitle = post.noticeId?.let { noticeTitleProvider(it) },
            contestName = post.contestId?.let { defaultContestNames[it] },
            status = post.status,
            createdAt = post.createdAtIso,
            version = post.version,
            liked = viewer in postLikes,
            likeCount = postLikes.size,
            bookmarked = viewer in postBookmarks,
            bookmarkCount = postBookmarks.size,
            commentCount = visibleComments.size,
            previewComments = previews,
        )
    }

    private fun toCommentView(c: StoredComment): CommunityComment {
        val authorUser = findUser(c.authorId) ?: StoredUser(c.authorId, null, null, null, null, null, null)
        val replyNick = c.replyToCommentId?.let { targetId ->
            comments.firstOrNull {
                it.commentId == targetId && it.postId == c.postId && it.status == CommunityStatus.VISIBLE
            }?.let { target ->
                findUser(target.authorId)?.let(::toAuthor)?.nickname ?: "校园同学"
            }
        }
        return CommunityComment(
            commentId = c.commentId,
            postId = c.postId,
            author = toAuthor(authorUser),
            body = c.body,
            status = c.status,
            createdAt = c.createdAtIso,
            replyToCommentId = c.replyToCommentId,
            replyToNickname = replyNick,
        )
    }

    override suspend fun publicProfile(): ApiResult<PublicProfile> {
        val self = storedSelf(currentUid())
        return ApiResult.Success(
            PublicProfile(
                nickname = self.nickname,
                avatarKey = self.avatarKey,
                availableAvatarKeys = availableKeys,
            ),
        )
    }

    override suspend fun updatePublicProfile(
        nickname: String?,
        nicknameSpecified: Boolean,
        avatarKey: String?,
        avatarKeySpecified: Boolean,
    ): ApiResult<PublicProfile> {
        val uid = currentUid()
        if (nicknameSpecified) {
            if (nickname != null) {
                val check = CommunityTextRules.validateLength(nickname, 0, CommunityTextRules.NICKNAME_MAX)
                if (!check.valid) {
                    return ApiResult.Failure(ApiError.Validation("昵称最多 ${CommunityTextRules.NICKNAME_MAX} 个字符"))
                }
                if (check.cleaned.isEmpty()) store.remove(nicknameKey(uid))
                else store.putString(nicknameKey(uid), check.cleaned)
            } else {
                store.remove(nicknameKey(uid))
            }
        }
        if (avatarKeySpecified) {
            if (avatarKey != null) {
                if (avatarKey !in availableKeys) {
                    return ApiResult.Failure(ApiError.Validation("请选择内置头像"))
                }
                store.putString(avatarKeyPref(uid), avatarKey)
            } else {
                store.remove(avatarKeyPref(uid))
            }
        }
        return publicProfile()
    }

    override suspend fun posts(
        query: CommunityQuery,
        cursor: String?,
        limit: Int,
    ): ApiResult<CommunityPage<CommunityPost>> {
        val norm = query.normalized()
        val offset = parseOffsetCursor(cursor)
            ?: return ApiResult.Failure(ApiError.InvalidCursor)
        val viewer = currentUid()
        val myFollowing = follows.entries.filter { viewer in it.value }.map { it.key }.toSet()

        val filtered = posts
            .filter { it.status == CommunityStatus.VISIBLE }
            .filter { p -> norm.topicTag == null || norm.topicTag in p.topicTags }
            .filter { p -> norm.postType == null || norm.postType == p.postType }
            .filter { p -> norm.noticeId == null || norm.noticeId == p.noticeId }
            .filter { p -> norm.contestId == null || norm.contestId == p.contestId }
            .filter { p -> norm.authorId == null || norm.authorId == p.authorId }
            .filter { p -> !norm.followingOnly || p.authorId in myFollowing }
            .filter { p -> !norm.bookmarkedOnly || viewer in bookmarks[p.postId].orEmpty() }
            .filter { p ->
                val q = norm.searchQuery
                q == null || p.body.lowercase().contains(q.lowercase())
            }
            .sortedWith(
                if (norm.sort == CommunitySort.RECOMMENDED) {
                    compareByDescending<StoredPost> { p ->
                        val likeN = likes[p.postId]?.size ?: 0
                        val bmN = bookmarks[p.postId]?.size ?: 0
                        val cmtN = comments.count { it.postId == p.postId && it.status == CommunityStatus.VISIBLE }
                        val bonus = (if (p.postType == PostType.ANSWER) 2.0 else 0.0) +
                            (if (p.authorId in myFollowing) 1.0 else 0.0) +
                            (likeN + 2 * cmtN + 3 * bmN) * 0.2
                        p.createdAtEpochSec / 3600.0 + bonus
                    }.thenBy { it.postId }
                } else {
                    compareByDescending<StoredPost> { it.createdAtEpochSec }.thenBy { it.postId }
                },
            )

        val safeLimit = limit.coerceIn(1, 50)
        val slice = filtered.drop(offset).take(safeLimit).map { toPostView(it, viewer, includePreview = true) }
        val next = if (offset + slice.size < filtered.size) "off:${offset + slice.size}" else null
        return ApiResult.Success(CommunityPage(items = slice, nextCursor = next))
    }

    override suspend fun postDetail(postId: String): ApiResult<CommunityPost> {
        val viewer = currentUid()
        val found = posts.firstOrNull { it.postId == postId && it.status == CommunityStatus.VISIBLE }
            ?: return ApiResult.Failure(ApiError.CommunityNotFound)
        return ApiResult.Success(toPostView(found, viewer, includePreview = false))
    }

    override suspend fun createPost(
        body: String,
        topicTags: List<String>,
        postType: PostType?,
        noticeId: String?,
        contestId: String?,
        idempotencyKey: String,
    ): ApiResult<CommunityPost> {
        if (!profileCompletedProvider()) {
            return ApiResult.Failure(ApiError.ProfileIncomplete)
        }
        val bodyCheck = CommunityTextRules.validateLength(body, 1, CommunityTextRules.POST_BODY_MAX)
        if (!bodyCheck.valid) {
            return ApiResult.Failure(ApiError.Validation("正文需为 1–${CommunityTextRules.POST_BODY_MAX} 个字符"))
        }
        val uniqueTags = topicTags.distinct()
        if (uniqueTags.size !in 1..3 || uniqueTags.any { !CommunityTopics.isValid(it) }) {
            return ApiResult.Failure(ApiError.Validation("请选择 1–3 个有效话题"))
        }
        val viewer = currentUid()
        val key = "$viewer:$idempotencyKey"
        val sig = "${bodyCheck.cleaned}|${uniqueTags.joinToString(",")}|${postType?.wire}|$noticeId|$contestId"
        postIdempotency[key]?.let { (prevSig, prevPostId) ->
            if (prevSig != sig) return ApiResult.Failure(ApiError.KeyPayloadConflict)
            return postDetail(prevPostId)
        }

        val now = Instant.now()
        val created = StoredPost(
            postId = "demo-post-${UUID.randomUUID().toString().take(8)}",
            authorId = viewer,
            body = bodyCheck.cleaned,
            topicTags = uniqueTags,
            postType = postType,
            noticeId = noticeId?.takeIf { it.isNotBlank() },
            contestId = contestId?.takeIf { it.isNotBlank() },
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = now.epochSecond,
            createdAtIso = now.toString(),
            version = 1L,
        )
        posts.add(0, created)
        postIdempotency[key] = sig to created.postId
        persistState()
        val view = toPostView(created, viewer, includePreview = false)
        return ApiResult.Success(view)
    }

    override suspend fun updatePost(
        postId: String,
        expectedVersion: Long,
        body: String?,
        bodySpecified: Boolean,
        topicTags: List<String>?,
        topicTagsSpecified: Boolean,
        postType: PostType?,
        postTypeSpecified: Boolean,
    ): ApiResult<CommunityPost> {
        val viewer = currentUid()
        val idx = posts.indexOfFirst { it.postId == postId && it.status == CommunityStatus.VISIBLE }
        if (idx < 0) return ApiResult.Failure(ApiError.CommunityNotFound)
        val existing = posts[idx]
        if (existing.authorId != viewer) return ApiResult.Failure(ApiError.NotAuthor)
        if (existing.version != expectedVersion) return ApiResult.Failure(ApiError.VersionConflict)

        val newBody = if (bodySpecified && body != null) {
            val check = CommunityTextRules.validateLength(body, 1, CommunityTextRules.POST_BODY_MAX)
            if (!check.valid) return ApiResult.Failure(ApiError.Validation("正文需为 1–${CommunityTextRules.POST_BODY_MAX} 个字符"))
            check.cleaned
        } else {
            existing.body
        }
        val newTags = if (topicTagsSpecified && topicTags != null) {
            val unique = topicTags.distinct()
            if (unique.size !in 1..3 || unique.any { !CommunityTopics.isValid(it) }) {
                return ApiResult.Failure(ApiError.Validation("请选择 1–3 个有效话题"))
            }
            unique
        } else {
            existing.topicTags
        }
        val newType = if (postTypeSpecified) postType else existing.postType

        if (newBody == existing.body && newTags == existing.topicTags && newType == existing.postType) {
            return ApiResult.Success(toPostView(existing, viewer, includePreview = false))
        }
        val updated = existing.copy(
            body = newBody,
            topicTags = newTags,
            postType = newType,
            version = existing.version + 1,
        )
        posts[idx] = updated
        persistState()
        return ApiResult.Success(toPostView(updated, viewer, includePreview = false))
    }

    override suspend fun deletePost(postId: String): ApiResult<Unit> {
        val viewer = currentUid()
        val idx = posts.indexOfFirst { it.postId == postId }
        if (idx < 0) return ApiResult.Failure(ApiError.CommunityNotFound)
        val existing = posts[idx]
        if (existing.authorId != viewer) {
            return ApiResult.Failure(
                if (existing.status != CommunityStatus.VISIBLE) ApiError.CommunityNotFound else ApiError.NotAuthor,
            )
        }
        posts[idx] = existing.copy(status = CommunityStatus.REMOVED)
        persistState()
        return ApiResult.Success(Unit)
    }

    override suspend fun comments(
        postId: String,
        cursor: String?,
        limit: Int,
    ): ApiResult<CommunityPage<CommunityComment>> {
        val parent = posts.firstOrNull { it.postId == postId && it.status == CommunityStatus.VISIBLE }
            ?: return ApiResult.Failure(ApiError.CommunityNotFound)
        val parsed = if (cursor == null) {
            null
        } else {
            val c = parseCommentCursor(cursor) ?: return ApiResult.Failure(ApiError.InvalidCursor)
            if (c.postId != parent.postId) return ApiResult.Failure(ApiError.ListChanged)
            c
        }
        val visible = comments.filter { it.postId == parent.postId && it.status == CommunityStatus.VISIBLE }
        val boundary = parsed?.boundary ?: (visible.maxOfOrNull { it.sequence } ?: 0L)
        val lastSeq = parsed?.lastSeq
        val ordered = visible
            .filter { it.sequence <= boundary && (lastSeq == null || it.sequence > lastSeq) }
            .sortedBy { it.sequence }
        val safeLimit = limit.coerceIn(1, 50)
        val slice = ordered.take(safeLimit)
        val next = if (ordered.size > safeLimit && slice.isNotEmpty()) {
            "seq:$boundary:${slice.last().sequence}|${parent.postId}"
        } else {
            null
        }
        return ApiResult.Success(CommunityPage(items = slice.map(::toCommentView), nextCursor = next))
    }

    override suspend fun createComment(
        postId: String,
        body: String,
        replyToCommentId: String?,
        idempotencyKey: String,
    ): ApiResult<CommunityComment> {
        if (!profileCompletedProvider()) {
            return ApiResult.Failure(ApiError.ProfileIncomplete)
        }
        val parent = posts.firstOrNull { it.postId == postId && it.status == CommunityStatus.VISIBLE }
            ?: return ApiResult.Failure(ApiError.CommunityNotFound)
        val check = CommunityTextRules.validateLength(body, 1, CommunityTextRules.COMMENT_BODY_MAX)
        if (!check.valid) {
            return ApiResult.Failure(ApiError.Validation("评论需为 1–${CommunityTextRules.COMMENT_BODY_MAX} 个字符"))
        }
        if (replyToCommentId != null) {
            val targetExists = comments.any {
                it.commentId == replyToCommentId && it.postId == parent.postId && it.status == CommunityStatus.VISIBLE
            }
            if (!targetExists) return ApiResult.Failure(ApiError.CommunityNotFound)
        }

        val viewer = currentUid()
        val key = "$viewer:$postId:$idempotencyKey"
        val sig = "${check.cleaned}|$replyToCommentId"
        commentIdempotency[key]?.let { (prevSig, prevCommentId) ->
            if (prevSig != sig) return ApiResult.Failure(ApiError.KeyPayloadConflict)
            val existing = comments.firstOrNull {
                it.commentId == prevCommentId && it.postId == parent.postId && it.status == CommunityStatus.VISIBLE
            } ?: return ApiResult.Failure(ApiError.CommunityNotFound)
            return ApiResult.Success(toCommentView(existing))
        }

        val now = Instant.now()
        val created = StoredComment(
            commentId = "demo-cmt-${UUID.randomUUID().toString().take(8)}",
            postId = parent.postId,
            authorId = viewer,
            body = check.cleaned,
            status = CommunityStatus.VISIBLE,
            createdAtEpochSec = now.epochSecond,
            createdAtIso = now.toString(),
            replyToCommentId = replyToCommentId,
            sequence = nextCommentSeq++,
        )
        comments.add(created)
        commentIdempotency[key] = sig to created.commentId
        persistState()
        return ApiResult.Success(toCommentView(created))
    }

    override suspend fun deleteComment(commentId: String): ApiResult<Unit> {
        val viewer = currentUid()
        val idx = comments.indexOfFirst { it.commentId == commentId }
        if (idx < 0) return ApiResult.Failure(ApiError.CommunityNotFound)
        val existing = comments[idx]
        val parentVisible = posts.any { it.postId == existing.postId && it.status == CommunityStatus.VISIBLE }
        if (!parentVisible) return ApiResult.Failure(ApiError.CommunityNotFound)
        if (existing.authorId != viewer) {
            return ApiResult.Failure(
                if (existing.status != CommunityStatus.VISIBLE) ApiError.CommunityNotFound else ApiError.NotAuthor,
            )
        }
        comments[idx] = existing.copy(status = CommunityStatus.REMOVED)
        persistState()
        return ApiResult.Success(Unit)
    }

    override suspend fun setLike(postId: String, liked: Boolean): ApiResult<PostLikeResult> {
        if (posts.none { it.postId == postId && it.status == CommunityStatus.VISIBLE }) {
            return ApiResult.Failure(ApiError.CommunityNotFound)
        }
        val viewer = currentUid()
        val set = likes.getOrPut(postId) { mutableSetOf() }
        if (liked) set.add(viewer) else set.remove(viewer)
        persistState()
        return ApiResult.Success(PostLikeResult(postId = postId, liked = viewer in set, likeCount = set.size))
    }

    override suspend fun setBookmark(postId: String, bookmarked: Boolean): ApiResult<PostBookmarkResult> {
        if (posts.none { it.postId == postId && it.status == CommunityStatus.VISIBLE }) {
            return ApiResult.Failure(ApiError.CommunityNotFound)
        }
        val viewer = currentUid()
        val set = bookmarks.getOrPut(postId) { mutableSetOf() }
        if (bookmarked) set.add(viewer) else set.remove(viewer)
        persistState()
        return ApiResult.Success(
            PostBookmarkResult(postId = postId, bookmarked = viewer in set, bookmarkCount = set.size),
        )
    }

    override suspend fun report(
        targetType: String,
        targetId: String,
        reason: String,
        idempotencyKey: String,
    ): ApiResult<ReportResult> {
        val visible = when (targetType) {
            "post" -> posts.any { it.postId == targetId && it.status == CommunityStatus.VISIBLE }
            "comment" -> comments.any { c ->
                c.commentId == targetId && c.status == CommunityStatus.VISIBLE &&
                    posts.any { p -> p.postId == c.postId && p.status == CommunityStatus.VISIBLE }
            }
            else -> return ApiResult.Failure(ApiError.Validation("无效举报类型"))
        }
        if (!visible) return ApiResult.Failure(ApiError.CommunityNotFound)
        val check = CommunityTextRules.validateLength(
            reason,
            CommunityTextRules.REPORT_REASON_MIN,
            CommunityTextRules.REPORT_REASON_MAX,
        )
        if (!check.valid) {
            return ApiResult.Failure(
                ApiError.Validation("举报理由需为 ${CommunityTextRules.REPORT_REASON_MIN}–${CommunityTextRules.REPORT_REASON_MAX} 个字符"),
            )
        }
        val openKey = "${currentUid()}:$targetType:$targetId"
        val reportId = openReports.getOrPut(openKey) { "demo-report-${UUID.randomUUID().toString().take(8)}" }
        persistState()
        return ApiResult.Success(ReportResult(reportId = reportId, status = "open"))
    }

    override suspend fun userPage(userId: String): ApiResult<CommunityUserPage> {
        val viewer = currentUid()
        val user = findUser(userId) ?: return ApiResult.Failure(ApiError.CommunityNotFound)
        val postCount = posts.count { it.authorId == userId && it.status == CommunityStatus.VISIBLE }
        val followerSet = follows[userId].orEmpty()
        val followingCount = follows.values.count { userId in it }
        return ApiResult.Success(
            CommunityUserPage(
                author = toAuthor(user),
                signature = user.signature,
                postCount = postCount,
                followerCount = followerSet.size,
                followingCount = followingCount,
                isFollowing = viewer in followerSet,
                isSelf = viewer == userId,
            ),
        )
    }

    override suspend fun setFollow(userId: String, following: Boolean): ApiResult<UserFollowResult> {
        val viewer = currentUid()
        if (findUser(userId) == null) return ApiResult.Failure(ApiError.CommunityNotFound)
        if (viewer == userId) return ApiResult.Failure(ApiError.Validation("不能关注自己"))
        val set = follows.getOrPut(userId) { mutableSetOf() }
        if (following) set.add(viewer) else set.remove(viewer)
        persistState()
        return ApiResult.Success(
            UserFollowResult(userId = userId, following = viewer in set, followerCount = set.size),
        )
    }

    fun visiblePostCountByContest(contestId: String): Int =
        posts.count { it.status == CommunityStatus.VISIBLE && it.contestId == contestId }

    private fun parseOffsetCursor(cursor: String?): Int? {
        if (cursor == null) return 0
        if (!cursor.startsWith("off:")) return null
        return cursor.removePrefix("off:").toIntOrNull()?.takeIf { it >= 0 }
    }

    private fun parseCommentCursor(cursor: String): CommentCursor? {
        val segments = cursor.split("|", limit = 2)
        if (segments.size != 2 || segments[1].isEmpty()) return null
        val head = segments[0]
        if (!head.startsWith("seq:")) return null
        val parts = head.removePrefix("seq:").split(":")
        if (parts.size != 2) return null
        val boundary = parts[0].toLongOrNull()?.takeIf { it >= 0L } ?: return null
        val lastSeq = parts[1].toLongOrNull()?.takeIf { it >= 0L } ?: return null
        return CommentCursor(postId = segments[1], boundary = boundary, lastSeq = lastSeq)
    }

    companion object {
        private val defaultOfflineNoticeTitles = mapOf(
            "85ed7e60523cf37e7a8baef209715558c044e122" to "计算机学院2027届优秀应届本科毕业生免试攻读硕士学位研究生推荐工作实施细则",
            "14f2a1248fc0806753768f7103ab315849b7861d" to "中南大学计算机学院院关于举办2026年暑期招生宣讲开放日的通知",
            "2a3f6473e4b903038056989816f0d6e4f7f58700" to "关于举办中南大学第十二届职业规划大赛计算机学院院赛的通知",
            "1a9e1f0baec1240a70d21c10d7eedb094f0b200b" to "计算机学院2026年研究生教育基金会奖励金拟获奖名单公示通知",
            "demo-cse-employment" to "【离线演示】计算机学院毕业生实习岗位说明会",
        )
        private val defaultContestNames = mapOf(
            "A02" to "国际大学生程序设计竞赛 ICPC",
            "A06" to "蓝桥杯—C/C++、Java、Python 编程科目",
            "A08" to "中南大学大学生软件创新大赛（校赛）",
            "A09" to "全国大学生软件创新大赛（国赛）",
            "A11" to "全国大学生信息安全竞赛—作品赛",
            "A12" to "全国大学生信息安全竞赛—创新实践赛(CTF)",
            "A13" to "华为 ICT 大赛—实践赛",
            "A16" to "CCF-CSP 计算机软件能力认证",
            "A17" to "CCF CCSP 大学生计算机系统与程序设计竞赛",
            "A18" to "CCPC 中国大学生程序设计竞赛",
            "AS01" to "“中国软件杯”大学生软件设计大赛",
            "AS05" to "中国高校计算机大赛—大数据挑战赛",
            "AS06" to "中国高校计算机大赛—团体程序设计天梯赛（GPLT）",
            "AS07" to "中国高校计算机大赛—网络技术 / 移动应用 / AIGC / AI 创意",
            "B01" to "全国大学生英语竞赛 NECCS C 类",
            "B04" to "全国大学生数学竞赛（非数学 A）",
            "B05" to "“外研社·国才杯”全国大学生外语能力大赛",
            "C01" to "全国大学生数学建模竞赛（高教社杯）",
            "C03" to "全国大学生统计建模大赛",
            "C04" to "全国大学生市场调查与分析大赛（正大杯）",
            "C05" to "中国国际大学生创新大赛（原互联网+）",
            "C06" to "挑战杯—课外学术科技作品竞赛（大挑/升华杯）",
            "C07" to "挑战杯—创业计划竞赛（小挑/升华杯）",
            "C08" to "全国大学生电子商务“三创赛”",
            "C10" to "中国大学生服务外包大赛—企业命题类 A",
            "C11" to "中国大学生服务外包大赛—创业实践类 B",
            "C12" to "全国高校商业精英挑战赛—品牌策划",
            "C14" to "中国机器人大赛暨 RoboCup 中国赛",
            "C15" to "全国大学生智能汽车竞赛",
            "C17" to "全国大学生机器人大赛 RoboMaster / RoboCon",
            "C18" to "中国创新创业大赛",
            "C19" to "美国大学生数学建模竞赛（MCM / ICM）",
            "N03" to "全国大学生嵌入式芯片与系统设计竞赛",
            "N07" to "中国机器人及人工智能大赛",
            "N08" to "全国大学生电子设计竞赛（含 TI 杯专题赛）",
            "N09" to "全国大学生物联网设计竞赛（+ 校内物联网创意赛）",
            "N10" to "“大唐杯”全国大学生新一代信息通信技术大赛",
            // 已移除旧 ID 只读兼容展示名
            "A15" to "中国大学生计算机设计大赛",
            "C16" to "中国大学生工程实践与创新能力大赛",
            "N05" to "全国大学生集成电路创新创业大赛",
        )
    }
}
