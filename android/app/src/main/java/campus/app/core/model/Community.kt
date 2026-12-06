package campus.app.core.model

/**
 * 模块 6 社区数据模型与校验规则，与后端 `community/schemas.py` 严格对齐。
 */

enum class CommunitySort(val wire: String, val label: String) {
    RECOMMENDED("recommended", "推荐"),
    LATEST("latest", "最新"),
}

enum class CommunityFeedTab(val label: String) {
    RECOMMENDED("推荐"),
    LATEST("最新"),
    FOLLOWING("关注"),
    BOOKMARKED("收藏"),
}

enum class PostType(val wire: String, val label: String) {
    HELP("help", "求助"),
    ANSWER("answer", "解惑");

    companion object {
        fun from(raw: String?): PostType? = when (raw?.trim()?.lowercase()) {
            "help" -> HELP
            "answer" -> ANSWER
            else -> null
        }
    }
}

enum class CommunityStatus(val wire: String) {
    VISIBLE("visible"),
    PENDING("pending"),
    REMOVED("removed");

    companion object {
        fun from(raw: String?): CommunityStatus? = when (raw?.trim()?.lowercase()) {
            "visible" -> VISIBLE
            "pending" -> PENDING
            "removed" -> REMOVED
            else -> null
        }
    }
}

data class TopicTagOption(
    val id: String,
    val label: String,
)

/** 与 `docs/materials/问卷与社区标签.json` 保持完全一致的 12 个校园话题。 */
object CommunityTopics {
    val all: List<TopicTagOption> = listOf(
        TopicTagOption("competition", "竞赛"),
        TopicTagOption("research", "科研"),
        TopicTagOption("postgrad_recommendation", "保研"),
        TopicTagOption("postgrad_exam", "考研"),
        TopicTagOption("study_abroad", "留学"),
        TopicTagOption("employment", "实习就业"),
        TopicTagOption("course", "课程学习"),
        TopicTagOption("club", "社团活动"),
        TopicTagOption("volunteer", "志愿时长"),
        TopicTagOption("social_practice", "社会实践"),
        TopicTagOption("aid", "奖助评优"),
        TopicTagOption("campus_life", "校园生活"),
    )

    private val byId: Map<String, String> = all.associate { it.id to it.label }

    fun labelOf(id: String): String = byId[id] ?: id

    fun isValid(id: String): Boolean = id in byId
}

/** 12 套校园风内置预设头像（与后端 `campus_01`..`campus_12` 枚举一一对应）。 */
data class AvatarPreset(
    val key: String,
    val label: String,
    val badgeText: String,
    val bgHex: Long,
    val fgHex: Long,
)

object AvatarPresets {
    val all: List<AvatarPreset> = listOf(
        AvatarPreset("campus_01", "麓山蓝", "麓", 0xFFDBEAFEL, 0xFF1E3A8AL),
        AvatarPreset("campus_02", "湘江青", "湘", 0xFFCCFBF1L, 0xFF115E59L),
        AvatarPreset("campus_03", "银杏黄", "杏", 0xFFFEF3C7L, 0xFF92400EL),
        AvatarPreset("campus_04", "晚霞粉", "霞", 0xFFFCE7F3L, 0xFF9D174DL),
        AvatarPreset("campus_05", "松柏绿", "松", 0xFFDCFCE7L, 0xFF166534L),
        AvatarPreset("campus_06", "极客紫", "码", 0xFFEDE9FEL, 0xFF5B21B6L),
        AvatarPreset("campus_07", "星夜靛", "星", 0xFFE0E7FFL, 0xFF3730A3L),
        AvatarPreset("campus_08", "晨光橙", "晨", 0xFFFFEDD5L, 0xFF9A3412L),
        AvatarPreset("campus_09", "书卷灰", "书", 0xFFE2E8F0L, 0xFF334155L),
        AvatarPreset("campus_10", "海风天", "海", 0xFFE0F2FEL, 0xFF075985L),
        AvatarPreset("campus_11", "枫叶红", "枫", 0xFFFEE2E2L, 0xFF991B1BL),
        AvatarPreset("campus_12", "青柠草", "青", 0xFFECFCCBL, 0xFF3F6212L),
    )

    private val byKey: Map<String, AvatarPreset> = all.associateBy { it.key }

    fun find(key: String?): AvatarPreset? = key?.let { byKey[it] }
}

/** 社区文字码点校验，复用 [SignatureRules] 的 25 个 Unicode White_Space 裁剪规则。 */
object CommunityTextRules {
    const val NICKNAME_MAX = 24
    const val POST_BODY_MAX = 2000
    const val COMMENT_BODY_MAX = 500
    const val REPORT_REASON_MIN = 5
    const val REPORT_REASON_MAX = 200
    const val SEARCH_QUERY_MAX = 50

    fun trim(raw: String): String = SignatureRules.trimWhitespace(raw)

    fun codePoints(raw: String): Int = SignatureRules.codePointCount(raw)

    fun normalizeNullable(raw: String?): String? = SignatureRules.normalizeOrNull(raw)

    fun validateLength(raw: String, min: Int, max: Int): TextValidation {
        val cleaned = trim(raw)
        val count = codePoints(cleaned)
        return TextValidation(
            cleaned = cleaned,
            codePoints = count,
            valid = count in min..max,
        )
    }
}

data class TextValidation(
    val cleaned: String,
    val codePoints: Int,
    val valid: Boolean,
)

data class PublicProfile(
    val nickname: String?,
    val avatarKey: String?,
    val availableAvatarKeys: List<String> = AvatarPresets.all.map { it.key },
) {
    val displayNickname: String
        get() = nickname?.takeIf { it.isNotBlank() } ?: "校园同学"
}

data class CommunityAuthor(
    val authorId: String,
    val nickname: String,
    val avatarKey: String? = null,
    val grade: Int? = null,
    val educationStage: String? = null,
    val regionName: String? = null,
) {
    val gradeLabel: String?
        get() = grade?.let { g ->
            when (g) {
                1 -> "大一"
                2 -> "大二"
                3 -> "大三"
                4 -> "大四"
                else -> "第${g}年"
            }
        }
}

data class PreviewComment(
    val commentId: String,
    val authorId: String,
    val nickname: String,
    val body: String,
    val createdAt: String,
)

data class CommunityPost(
    val postId: String,
    val author: CommunityAuthor,
    val body: String,
    val topicTags: List<String>,
    val postType: PostType? = null,
    val noticeId: String? = null,
    val contestId: String? = null,
    val noticeTitle: String? = null,
    val contestName: String? = null,
    val status: CommunityStatus = CommunityStatus.VISIBLE,
    val createdAt: String,
    val version: Long = 1L,
    val liked: Boolean = false,
    val likeCount: Int = 0,
    val bookmarked: Boolean = false,
    val bookmarkCount: Int = 0,
    val commentCount: Int = 0,
    val previewComments: List<PreviewComment> = emptyList(),
)

data class CommunityComment(
    val commentId: String,
    val postId: String,
    val author: CommunityAuthor,
    val body: String,
    val status: CommunityStatus = CommunityStatus.VISIBLE,
    val createdAt: String,
    val replyToCommentId: String? = null,
    val replyToNickname: String? = null,
)

data class CommunityPage<T>(
    val items: List<T>,
    val nextCursor: String?,
)

data class PostLikeResult(
    val postId: String,
    val liked: Boolean,
    val likeCount: Int,
)

data class PostBookmarkResult(
    val postId: String,
    val bookmarked: Boolean,
    val bookmarkCount: Int,
)

data class ReportResult(
    val reportId: String,
    val status: String,
)

data class CommunityUserPage(
    val author: CommunityAuthor,
    val signature: String?,
    val postCount: Int,
    val followerCount: Int,
    val followingCount: Int,
    val isFollowing: Boolean,
    val isSelf: Boolean,
)

data class UserFollowResult(
    val userId: String,
    val following: Boolean,
    val followerCount: Int,
)

/** 社区列表查询参数，支持推荐/最新/关注/收藏、话题、帖型、挂靠通知/竞赛与关键词。 */
data class CommunityQuery(
    val tab: CommunityFeedTab = CommunityFeedTab.RECOMMENDED,
    val topicTag: String? = null,
    val postType: PostType? = null,
    val noticeId: String? = null,
    val contestId: String? = null,
    val authorId: String? = null,
    val searchQuery: String? = null,
) {
    val sort: CommunitySort
        get() = when {
            noticeId != null || contestId != null || authorId != null -> CommunitySort.LATEST
            tab == CommunityFeedTab.RECOMMENDED -> CommunitySort.RECOMMENDED
            else -> CommunitySort.LATEST
        }

    val followingOnly: Boolean
        get() = authorId == null && noticeId == null && contestId == null && tab == CommunityFeedTab.FOLLOWING

    val bookmarkedOnly: Boolean
        get() = authorId == null && noticeId == null && contestId == null && tab == CommunityFeedTab.BOOKMARKED

    fun normalized(): CommunityQuery = copy(
        topicTag = topicTag?.takeIf { CommunityTopics.isValid(it) },
        searchQuery = CommunityTextRules.normalizeNullable(searchQuery),
    )
}
