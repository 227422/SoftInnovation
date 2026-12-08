package campus.app.core.network

import campus.app.core.model.PreferenceKind
import campus.app.core.model.ProfileEdit
import campus.app.core.session.AuthGeneration
import campus.app.core.session.SessionView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * HTTP 客户端。只做四件事：
 * 1. 按契约拼请求（Cookie、CSRF、幂等键、JSON 正文、版本放正文）；
 * 2. 非 2xx 统一交给 [ErrorDecoder]；
 * 3. 网络异常映射成 [ApiError.NetworkUnavailable]——网络失败不等于空结果；
 * 4. 返回原始 JSON，由 Repository 决定缓存与映射。
 *
 * 页面不直接用，只通过 Repository。
 */
class ApiClient(
    baseUrl: String,
    cookieJar: CookieJar,
    private val csrfProvider: () -> String?,
    private val authGeneration: AuthGeneration = AuthGeneration(),
    okHttpClient: OkHttpClient? = null,
    fallbackBaseUrls: List<String> = emptyList(),
    private val onBaseResolved: ((String) -> Unit)? = null,
) {

    /** 本机联调可能有多个可用地址，按顺序试，记住能用的那个。 */
    private val bases: List<String> = (listOf(baseUrl) + fallbackBaseUrls).filter { it.isNotBlank() }

    @Volatile
    private var preferredBase: String? = null

    private val guardedJar = GenerationAwareCookieJar(cookieJar, authGeneration)

    private val client: OkHttpClient = okHttpClient ?: OkHttpClient.Builder()
        .cookieJar(guardedJar)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()

    private val jsonType = "application/json; charset=utf-8".toMediaType()

    // ---------------------------------------------------------------- 账号

    suspend fun register(email: String, password: String): ApiResult<JsonObject> =
        call("POST", "/v1/auth/register", body = credentials(email, password), withBody = true)

    suspend fun login(email: String, password: String): ApiResult<JsonObject> =
        call("POST", "/v1/auth/login", body = credentials(email, password), withBody = true)

    suspend fun session(): ApiResult<JsonObject> = call("GET", "/v1/auth/session")

    /** 刷新返回原会话与固定到期时间，不续期。需要当前 CSRF。 */
    suspend fun refresh(): ApiResult<JsonObject> =
        call("POST", "/v1/auth/refresh", csrf = true, withBody = false)

    /** 退出返回 204 无正文，并删除 Cookie。需要当前 CSRF。 */
    suspend fun logout(): ApiResult<JsonObject> =
        call("POST", "/v1/auth/logout", csrf = true, withBody = false)

    // ---------------------------------------------------------------- 目录

    suspend fun schools(prefix: String? = null): ApiResult<JsonObject> =
        call("GET", "/v1/catalog/schools", query = prefix?.let { mapOf("prefix" to it) } ?: emptyMap())

    suspend fun colleges(schoolId: String): ApiResult<JsonObject> =
        call("GET", "/v1/catalog/schools/$schoolId/colleges")

    suspend fun majors(schoolId: String, collegeId: String): ApiResult<JsonObject> =
        call("GET", "/v1/catalog/schools/$schoolId/colleges/$collegeId/majors")

    suspend fun grades(): ApiResult<JsonObject> = call("GET", "/v1/catalog/grades")

    /** 偏好目录按 kind 分别读取；message 由后端说明（例如课程目录待核验）。 */
    suspend fun preferenceCatalog(kind: PreferenceKind): ApiResult<JsonObject> =
        call("GET", "/v1/catalog/preferences", query = mapOf("kind" to kind.wire))

    // ---------------------------------------------------------------- 资料

    suspend fun profile(): ApiResult<JsonObject> = call("GET", "/v1/me/profile")

    /**
     * 资料全量保存。版本放 JSON 正文 `expected_version`（不是请求头），
     * 写请求带 8—128 字符的幂等键。
     */
    suspend fun saveProfile(edit: ProfileEdit, idempotencyKey: String = newIdempotencyKey()): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("school_id", edit.schoolId)
            put("college_id", edit.collegeId)
            put("major_id", edit.majorId)
            put("grade", edit.grade)
            put("expected_version", edit.expectedVersion)
            if (edit.admissionYearSpecified) {
                if (edit.admissionYear == null) {
                    put("admission_year", JsonNull)
                } else {
                    put("admission_year", edit.admissionYear)
                }
            }
            // education_stage 只能省略或传 "undergraduate"；显式 null 会被 422 拒绝。
            edit.educationStage?.let { put("education_stage", it) }
            // 地域选填：省略保留原值，显式 null 清空。
            if (edit.regionSpecified) {
                if (edit.regionId == null) put("region_id", JsonNull) else put("region_id", edit.regionId)
            }
        }
        return call("PATCH", "/v1/me/profile", body = body, csrf = true, idempotencyKey = idempotencyKey)
    }

    // ---------------------------------------------------------------- 偏好

    suspend fun preferences(): ApiResult<JsonObject> = call("GET", "/v1/me/preferences")

    /** 四组数组全部提交，独立版本放正文；空数组表示未选择，不表示不具备。 */
    suspend fun savePreferences(
        courseIds: List<String>,
        skillIds: List<String>,
        goalIds: List<String>,
        interestIds: List<String>,
        expectedVersion: Long,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("course_ids", stringArray(courseIds))
            put("skill_ids", stringArray(skillIds))
            put("goal_ids", stringArray(goalIds))
            put("interest_ids", stringArray(interestIds))
            put("expected_version", expectedVersion)
        }
        return call("PATCH", "/v1/me/preferences", body = body, csrf = true, idempotencyKey = idempotencyKey)
    }

    // ---------------------------------------------------------------- 问卷

    /** 题库：题干、选项、互斥与介绍页文字，前端不再自带副本。 */
    suspend fun questionnaireCatalog(): ApiResult<JsonObject> =
        call("GET", "/v1/catalog/questionnaire")

    /** 读取个人问卷答案；没答过时服务端返回 version=0 与七道空题。 */
    suspend fun questionnaire(): ApiResult<JsonObject> = call("GET", "/v2/me/questionnaire")

    /**
     * 按题保存：只提交改动过的题，未提交的保留服务端原值。
     * 签名省略表示不动，传 null 表示清空。
     */
    suspend fun saveQuestionnaire(
        questionnaireVersion: Int,
        answers: Map<String, List<String>>,
        signature: String?,
        signatureSpecified: Boolean,
        expectedVersion: Long,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("questionnaire_version", questionnaireVersion)
            put("answers", buildJsonObject {
                answers.forEach { (questionId, optionIds) -> put(questionId, stringArray(optionIds)) }
            })
            if (signatureSpecified) {
                if (signature == null) put("signature", JsonNull) else put("signature", signature)
            }
            put("expected_version", expectedVersion)
        }
        return call("PATCH", "/v2/me/questionnaire", body = body, csrf = true, idempotencyKey = idempotencyKey)
    }

    /**
     * v2 通知列表：三视图（subscribed|browse|following）+ 稳定游标分页。
     * q4_match 仅在需要筛选时传 "true"，不限时必须省略（传 "false" 会被 422 拒绝）。
     */
    suspend fun noticesV2(
        viewWire: String = "subscribed",
        categoryWire: String? = null,
        cursor: String? = null,
        limit: Int = 20,
        q4MatchOnly: Boolean = false,
        contestBadgeWire: String? = null,
    ): ApiResult<JsonObject> {
        val query = linkedMapOf(
            "view" to viewWire,
            "limit" to limit.toString(),
        )
        categoryWire?.let { query["category"] = it }
        cursor?.takeIf { it.isNotEmpty() }?.let { query["cursor"] = it }
        if (q4MatchOnly) query["q4_match"] = "true"
        contestBadgeWire?.let { query["contest_badge"] = it }
        return call("GET", "/v2/me/notices", query = query)
    }

    suspend fun noticeDetailV2(noticeId: String): ApiResult<JsonObject> =
        call("GET", "/v2/me/notices/$noticeId")

    /**
     * v2 幂等已读写入：只提交严格布尔目标状态 {read: bool}，不附带版本号或幂等键。
     */
    suspend fun putNoticeRead(
        noticeId: String,
        read: Boolean,
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("read", read)
        }
        return call(
            method = "PUT",
            path = "/v2/me/notices/$noticeId/read",
            body = body,
            csrf = true,
            idempotencyKey = null,
        )
    }

    /** 按学生通知主类筛选，offset 和 limit 针对筛选后的结果。 */
    suspend fun notices(
        categoryWire: String?,
        offset: Int = 0,
        limit: Int = 20,
    ): ApiResult<JsonObject> {
        val query = linkedMapOf(
            "offset" to offset.toString(),
            "limit" to limit.toString(),
        )
        categoryWire?.let { query["category"] = it }
        return call("GET", "/v1/me/notices", query = query)
    }

    suspend fun noticeDetail(noticeId: String): ApiResult<JsonObject> =
        call("GET", "/v1/me/notices/$noticeId")

    suspend fun follows(offset: Int = 0, limit: Int = 20): ApiResult<JsonObject> {
        val query = linkedMapOf(
            "offset" to offset.toString(),
            "limit" to limit.toString(),
        )
        return call("GET", "/v1/me/follows", query = query)
    }

    /** 关注/取消关注：提交目标状态，绝不提交 toggle；版本与幂等键按契约。 */
    suspend fun putFollow(
        noticeId: String,
        starred: Boolean,
        expectedVersion: Long,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("starred", starred)
            put("expected_version", expectedVersion)
        }
        return call(
            method = "PUT",
            path = "/v1/me/notices/$noticeId/follow",
            body = body,
            csrf = true,
            idempotencyKey = idempotencyKey,
        )
    }

    // ---------------------------------------------------------------- 社区与公开资料

    suspend fun publicProfile(): ApiResult<JsonObject> =
        call("GET", "/v2/me/public-profile")

    suspend fun updatePublicProfile(
        nickname: String?,
        nicknameSpecified: Boolean,
        avatarKey: String?,
        avatarKeySpecified: Boolean,
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            if (nicknameSpecified) {
                if (nickname == null) put("nickname", JsonNull) else put("nickname", nickname)
            }
            if (avatarKeySpecified) {
                if (avatarKey == null) put("avatar_key", JsonNull) else put("avatar_key", avatarKey)
            }
        }
        return call("PATCH", "/v2/me/public-profile", body = body, csrf = true)
    }

    suspend fun communityPosts(
        sortWire: String = "recommended",
        topicTag: String? = null,
        postTypeWire: String? = null,
        noticeId: String? = null,
        contestId: String? = null,
        followingOnly: Boolean = false,
        bookmarkedOnly: Boolean = false,
        authorId: String? = null,
        searchQuery: String? = null,
        cursor: String? = null,
        limit: Int = 20,
    ): ApiResult<JsonObject> {
        val query = linkedMapOf(
            "sort" to sortWire,
            "limit" to limit.toString(),
        )
        topicTag?.takeIf { it.isNotEmpty() }?.let { query["topic_tag"] = it }
        postTypeWire?.takeIf { it.isNotEmpty() }?.let { query["post_type"] = it }
        noticeId?.takeIf { it.isNotEmpty() }?.let { query["notice_id"] = it }
        contestId?.takeIf { it.isNotEmpty() }?.let { query["contest_id"] = it }
        if (followingOnly) query["following_only"] = "true"
        if (bookmarkedOnly) query["bookmarked_only"] = "true"
        authorId?.takeIf { it.isNotEmpty() }?.let { query["author_id"] = it }
        searchQuery?.takeIf { it.isNotEmpty() }?.let { query["q"] = it }
        cursor?.takeIf { it.isNotEmpty() }?.let { query["cursor"] = it }
        return call("GET", "/v2/community/posts", query = query)
    }

    suspend fun communityPostDetail(postId: String): ApiResult<JsonObject> =
        call("GET", "/v2/community/posts/$postId")

    suspend fun createCommunityPost(
        bodyText: String,
        topicTags: List<String>,
        postTypeWire: String? = null,
        noticeId: String? = null,
        contestId: String? = null,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("body", bodyText)
            put("topic_tags", stringArray(topicTags))
            if (postTypeWire != null) put("post_type", postTypeWire) else put("post_type", JsonNull)
            if (noticeId != null) put("notice_id", noticeId) else put("notice_id", JsonNull)
            if (contestId != null) put("contest_id", contestId) else put("contest_id", JsonNull)
        }
        return call(
            method = "POST",
            path = "/v2/community/posts",
            body = body,
            csrf = true,
            idempotencyKey = idempotencyKey,
        )
    }

    suspend fun updateCommunityPost(
        postId: String,
        expectedVersion: Long,
        bodyText: String?,
        bodySpecified: Boolean,
        topicTags: List<String>?,
        topicTagsSpecified: Boolean,
        postTypeWire: String?,
        postTypeSpecified: Boolean,
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("expected_version", expectedVersion)
            if (bodySpecified && bodyText != null) put("body", bodyText)
            if (topicTagsSpecified && topicTags != null) put("topic_tags", stringArray(topicTags))
            if (postTypeSpecified) {
                if (postTypeWire == null) put("post_type", JsonNull) else put("post_type", postTypeWire)
            }
        }
        return call("PATCH", "/v2/community/posts/$postId", body = body, csrf = true)
    }

    suspend fun deleteCommunityPost(postId: String): ApiResult<JsonObject> =
        call("DELETE", "/v2/community/posts/$postId", csrf = true, withBody = false)

    suspend fun communityComments(
        postId: String,
        cursor: String? = null,
        limit: Int = 10,
    ): ApiResult<JsonObject> {
        val query = linkedMapOf("limit" to limit.toString())
        cursor?.takeIf { it.isNotEmpty() }?.let { query["cursor"] = it }
        return call("GET", "/v2/community/posts/$postId/comments", query = query)
    }

    suspend fun createCommunityComment(
        postId: String,
        bodyText: String,
        replyToCommentId: String? = null,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("body", bodyText)
            if (replyToCommentId != null) {
                put("reply_to_comment_id", replyToCommentId)
            } else {
                put("reply_to_comment_id", JsonNull)
            }
        }
        return call(
            method = "POST",
            path = "/v2/community/posts/$postId/comments",
            body = body,
            csrf = true,
            idempotencyKey = idempotencyKey,
        )
    }

    suspend fun deleteCommunityComment(commentId: String): ApiResult<JsonObject> =
        call("DELETE", "/v2/community/comments/$commentId", csrf = true, withBody = false)

    suspend fun putCommunityLike(postId: String, liked: Boolean): ApiResult<JsonObject> {
        val body = buildJsonObject { put("liked", liked) }
        return call("PUT", "/v2/community/posts/$postId/like", body = body, csrf = true)
    }

    suspend fun putCommunityBookmark(postId: String, bookmarked: Boolean): ApiResult<JsonObject> {
        val body = buildJsonObject { put("bookmarked", bookmarked) }
        return call("PUT", "/v2/community/posts/$postId/bookmark", body = body, csrf = true)
    }

    suspend fun createCommunityReport(
        targetType: String,
        targetId: String,
        reason: String,
        idempotencyKey: String = newIdempotencyKey(),
    ): ApiResult<JsonObject> {
        val body = buildJsonObject {
            put("target_type", targetType)
            put("target_id", targetId)
            put("reason", reason)
        }
        return call(
            method = "POST",
            path = "/v2/community/reports",
            body = body,
            csrf = true,
            idempotencyKey = idempotencyKey,
        )
    }

    suspend fun communityUserPage(userId: String): ApiResult<JsonObject> =
        call("GET", "/v2/community/users/$userId")

    suspend fun putCommunityUserFollow(userId: String, following: Boolean): ApiResult<JsonObject> {
        val body = buildJsonObject { put("following", following) }
        return call("PUT", "/v2/community/users/$userId/follow", body = body, csrf = true)
    }

    // ---------------------------------------------------------------- 个性化日程表

    suspend fun schedule(
        categories: String? = null,
        starredOnly: Boolean = false,
    ): ApiResult<JsonObject> {
        val query = linkedMapOf<String, String>()
        if (categories != null) query["categories"] = categories
        if (starredOnly) query["starred_only"] = "true"
        return call("GET", "/v2/me/schedule", query = query)
    }

    suspend fun scheduleDetail(contestId: String): ApiResult<JsonObject> =
        call("GET", "/v2/me/schedule/${java.net.URLEncoder.encode(contestId, Charsets.UTF_8.name())}")

    // ---------------------------------------------------------------- 类型化封装

    suspend fun loginSession(email: String, password: String): ApiResult<SessionView> =
        login(email, password).map { Mappers.session(it) }

    suspend fun registerSession(email: String, password: String): ApiResult<SessionView> =
        register(email, password).map { Mappers.session(it) }

    suspend fun restoreSession(): ApiResult<SessionView> =
        session().map { Mappers.session(it) }

    /** 仓库后台恢复沿用创建任务时的世代，不能在 IO 调度后借用新登录的世代。 */
    internal suspend fun restoreSession(expectedGeneration: Int): ApiResult<SessionView> =
        call("GET", "/v1/auth/session", expectedGeneration = expectedGeneration).map { Mappers.session(it) }

    suspend fun refreshSession(): ApiResult<SessionView> =
        refresh().map { Mappers.session(it) }

    suspend fun catalogSchools(prefix: String? = null) = schools(prefix).map { Mappers.catalogPage(it) }

    /** 地域字典：选填，只用于社区展示。 */
    suspend fun regions(): ApiResult<JsonObject> = call("GET", "/v1/catalog/regions")

    suspend fun catalogRegions() = regions().map { Mappers.provinces(it) }

    suspend fun catalogColleges(schoolId: String) = colleges(schoolId).map { Mappers.catalogPage(it) }

    suspend fun catalogMajors(schoolId: String, collegeId: String) =
        majors(schoolId, collegeId).map { Mappers.catalogPage(it) }

    suspend fun catalogGrades() = grades().map { Mappers.grades(it) }

    suspend fun catalogPreferences(kind: PreferenceKind) =
        preferenceCatalog(kind).map { Mappers.catalogPage(it) }

    suspend fun myProfile() = profile().map { Mappers.profileResponse(it) }

    suspend fun myPreferences() = preferences().map { Mappers.preferences(it) }

    // ---------------------------------------------------------------- 底层

    private fun credentials(email: String, password: String): JsonObject = buildJsonObject {
        put("email", email)
        put("password", password)
    }

    private fun stringArray(values: List<String>): JsonArray =
        JsonArray(values.map { JsonPrimitive(it) })

    private suspend fun call(
        method: String,
        path: String,
        query: Map<String, String> = emptyMap(),
        body: JsonObject? = null,
        csrf: Boolean = false,
        idempotencyKey: String? = null,
        withBody: Boolean = body != null,
        expectedGeneration: Int? = null,
    ): ApiResult<JsonObject> = withContext(Dispatchers.IO) {
        val generation = expectedGeneration ?: authGeneration.current()
        if (generation != authGeneration.current()) {
            return@withContext ApiResult.Failure(ApiError.SessionInvalid)
        }
        var lastFailure: ApiError? = null

        for (base in orderedBases()) {
            val url = buildUrl(base, path, query)
            if (url == null) {
                lastFailure = ApiError.Unknown("bad_base_url", "服务地址未配置", null)
                continue
            }

            val builder = Request.Builder().url(url)
            when (method) {
                "GET" -> builder.get()
                "POST", "PATCH", "PUT", "DELETE" -> {
                    val requestBody = if (withBody) {
                        (body ?: JsonObject(emptyMap())).toString().toRequestBody(jsonType)
                    } else {
                        ByteArray(0).toRequestBody(null)
                    }
                    builder.method(method, requestBody)
                    if (withBody) builder.header("Content-Type", "application/json; charset=utf-8")
                    if (csrf) csrfProvider()?.let { builder.header("X-CSRF-Token", it) }
                    idempotencyKey?.let { builder.header("Idempotency-Key", it) }
                }
                else -> return@withContext ApiResult.Failure(
                    ApiError.Unknown("bad_method", "不支持的请求方法：$method", null),
                )
            }

            val response = try {
                RequestGeneration.with(generation) {
                    client.newCall(builder.build()).execute()
                }
            } catch (e: IOException) {
                // 这个地址连不上就换下一个，不把空结果当成"没有通知"。
                lastFailure = ErrorDecoder.fromNetworkError(e.message)
                continue
            }

            response.use { resp ->
                val text = try {
                    resp.body?.string().orEmpty()
                } catch (e: IOException) {
                    ""
                }

                if (resp.isSuccessful) {
                    if (preferredBase != base) {
                        preferredBase = base
                        onBaseResolved?.invoke(base)
                    }
                    if (text.isBlank()) {
                        // 204 等无正文响应：不得强行解 JSON。
                        return@withContext ApiResult.Success(JsonObject(emptyMap()))
                    }
                    val parsed = JsonKit.parseObject(text)
                        ?: return@withContext ApiResult.Failure(
                            ApiError.Unknown("bad_json", "返回内容不是合法 JSON", resp.header("X-Request-ID")),
                        )
                    return@withContext ApiResult.Success(parsed)
                }

                val errorBody = JsonKit.parseObject(text)?.let { Mappers.errorEnvelope(it) }
                val decoded = ErrorDecoder.fromHttp(
                    status = resp.code,
                    code = errorBody?.code,
                    message = errorBody?.message,
                    requestId = errorBody?.requestId ?: resp.header("X-Request-ID"),
                    fields = errorBody?.fields.orEmpty(),
                )
                return@withContext ApiResult.Failure(decoded)
            }
        }

        ApiResult.Failure(lastFailure ?: ApiError.Unknown("bad_base_url", "服务地址未配置", null))
    }

    /** 上次成功的地址优先，避免每次请求都先撞一次失败。 */
    private fun orderedBases(): List<String> {
        val preferred = preferredBase ?: return bases
        return listOf(preferred) + bases.filter { it != preferred }
    }

    private fun buildUrl(baseUrl: String, path: String, query: Map<String, String>): HttpUrl? {
        if (baseUrl.isBlank()) return null
        val base = baseUrl.trimEnd('/').toHttpUrlOrNull() ?: return null
        val builder = base.newBuilder()
        path.trimStart('/').split('/').forEach { segment -> builder.addPathSegment(segment) }
        query.forEach { (key, value) -> builder.addQueryParameter(key, value) }
        return builder.build()
    }

    private fun newIdempotencyKey(): String = UUID.randomUUID().toString()
}

/**
 * 保留失败，成功则交给 [transform] 转换；transform 返回 null 视为结构不符，
 * 仍然是失败，而不是"空成功"。
 */
inline fun <T, R> ApiResult<T>.map(transform: (T) -> R?): ApiResult<R> = when (this) {
    is ApiResult.Success -> {
        val mapped = transform(value)
        if (mapped == null) {
            ApiResult.Failure(ApiError.Unknown("bad_payload", "返回数据结构不符合预期", null))
        } else {
            ApiResult.Success(mapped)
        }
    }
    is ApiResult.Failure -> this
}
