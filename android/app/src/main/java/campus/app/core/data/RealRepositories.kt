package campus.app.core.data

import campus.app.core.cache.CacheKey
import campus.app.core.model.Category
import campus.app.core.model.FollowState
import campus.app.core.model.NoticeDetail
import campus.app.core.model.NoticePage
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.model.PreferenceKind
import campus.app.core.model.Preferences
import campus.app.core.model.ProfileEdit
import campus.app.core.model.ProfileResponse
import campus.app.core.model.QuestionnaireSave
import campus.app.core.model.ReadState
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.ContractStatus
import campus.app.core.network.JsonKit
import campus.app.core.network.Mappers
import campus.app.core.network.QuestionnaireMappers
import campus.app.core.network.map
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.KeyValueStore
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID

/**
 * 真实资料/偏好实现（Env = LOCAL / REAL）。
 * 已实现接口按契约使用正文 expected_version；重试时由界面复用同一个幂等键。
 */
class RealProfileRepository(
    private val api: ApiClient,
    private val onIdentityOrPreferenceChanged: () -> Unit = {},
) : ProfileRepository {

    override suspend fun schools(prefix: String?) = api.catalogSchools(prefix)

    override suspend fun colleges(schoolId: String) = api.catalogColleges(schoolId)

    override suspend fun majors(schoolId: String, collegeId: String) =
        api.catalogMajors(schoolId, collegeId)

    override suspend fun grades() = api.catalogGrades()

    override suspend fun regions() = api.catalogRegions()

    override suspend fun load() = api.myProfile()

    override suspend fun save(edit: ProfileEdit, idempotencyKey: String): ApiResult<ProfileResponse> =
        api.saveProfile(edit, idempotencyKey).map { Mappers.profileResponse(it) }.also {
            if (it is ApiResult.Success) onIdentityOrPreferenceChanged()
        }

    override suspend fun loadPreferences() = api.myPreferences()

    override suspend fun savePreferences(
        preferences: Preferences,
        idempotencyKey: String,
    ): ApiResult<Preferences> = api.savePreferences(
        courseIds = preferences.courseIds,
        skillIds = preferences.skillIds,
        goalIds = preferences.goalIds,
        interestIds = preferences.interestIds,
        expectedVersion = preferences.version,
        idempotencyKey = idempotencyKey,
    ).map { Mappers.preferences(it) }

    override suspend fun preferenceOptions(kind: PreferenceKind) = api.catalogPreferences(kind)

    override suspend fun questionnaireCatalog() =
        api.questionnaireCatalog().map { QuestionnaireCatalogLoader.parse(it.toString()) }

    override suspend fun questionnaire() = api.questionnaire().map { QuestionnaireMappers.answers(it) }

    override suspend fun saveQuestionnaire(save: QuestionnaireSave, idempotencyKey: String) =
        api.saveQuestionnaire(
            questionnaireVersion = save.questionnaireVersion,
            answers = save.answers,
            signature = save.signature,
            signatureSpecified = save.signatureSpecified,
            expectedVersion = save.expectedVersion,
            idempotencyKey = idempotencyKey,
        ).map { QuestionnaireMappers.answers(it) }.also {
            if (it is ApiResult.Success) onIdentityOrPreferenceChanged()
        }

    override fun newIdempotencyKey(): String = UUID.randomUUID().toString()
}

/**
 * 真实 v2 通知仓库：
 * - 所有请求发前锁定 (userId, authGeneration, readEpoch)，响应写回前再次核对，彻底阻止切号迟到响应污染缓存；
 * - 有效网络 GET 将高版本关注状态持久化到 FollowStore，避免回退离线缓存时倒退；
 * - 详情返回 404 时主动清除详情与受影响列表缓存；学籍或问卷保存后主动清空该账号 v2 列表缓存；
 * - 422 profile_incomplete、409 list_changed、422 invalid_cursor 绝不回退旧缓存。
 */
class RealNoticeRepository(
    private val api: ApiClient,
    private val store: KeyValueStore,
    private val envNamespace: String,
    private val userIdProvider: () -> String?,
    private val followStore: FollowStore,
    private val authGeneration: AuthGeneration = AuthGeneration(),
    private val readCoordinator: ReadStateCoordinator = ReadStateCoordinator(),
) : NoticeRepository {

    override val feedFeature: ContractFeature
        get() = ContractFeature(
            available = ContractStatus.NOTICE_FEED_IMPLEMENTED,
            phase = ContractStatus.noticeFeedPhase,
            name = "通知列表",
        )

    override val followFeature: ContractFeature
        get() = ContractFeature(
            available = ContractStatus.FOLLOWS_IMPLEMENTED,
            phase = ContractStatus.followsPhase,
            name = "我的关注",
        )

    override suspend fun page(query: NoticeQuery, cursor: String?, limit: Int): PageResult {
        if (!ContractStatus.NOTICE_FEED_IMPLEMENTED) {
            return PageResult.Failed(ApiError.ContractPending("S3", "通知列表"))
        }
        val norm = query.normalized()
        val reqUser = currentUserId()
        val reqGen = authGeneration.current()
        val fetchEpoch = readCoordinator.currentEpoch()

        val result = api.noticesV2(
            viewWire = norm.view.wire,
            categoryWire = norm.category?.wire,
            cursor = cursor,
            limit = limit,
            q4MatchOnly = norm.q4MatchOnly,
            contestBadgeWire = norm.contestBadge?.wire,
        )

        // 切号或退出后迟到的响应：不写任何缓存或状态，直接作废。
        if (!sameSession(reqUser, reqGen)) {
            return PageResult.Failed(ApiError.SessionInvalid)
        }

        return when (result) {
            is ApiResult.Success -> {
                val raw = result.value
                val parsed = Mappers.noticePageV2(raw)
                    ?: return PageResult.Failed(
                        ApiError.Unknown("bad_page", "通知列表数据结构不符合预期", null),
                    )
                if (cursor == null) {
                    val key = CacheKey.listV2(envNamespace, reqUser, norm)
                    store.putString(key, raw.toString())
                    store.putString(CacheKey.syncListV2(envNamespace, reqUser, norm), now())
                    rememberListKey(reqUser, key)
                }
                val withFollows = followStore.recordPageFor(reqUser, parsed)
                val filtered = if (norm.view == NoticeView.FOLLOWING) {
                    // 取消关注 PUT 先于延迟刷新 GET 完成时，合并后变为未关注的条目应立即从关注页移除。
                    withFollows.copy(items = withFollows.items.filter { it.follow.starred })
                } else {
                    withFollows
                }
                val reconciled = readCoordinator.reconcilePage(reqUser, reqGen, filtered, fetchEpoch)
                PageResult.Fresh(reconciled)
            }

            is ApiResult.Failure -> {
                if (cursor == null && isRetryableFailure(result.error)) {
                    cachedPageFor(reqUser, reqGen, norm)?.let { cached ->
                        PageResult.Cached(
                            page = cached.copy(items = cached.items.take(limit)),
                            cachedAt = store.getString(CacheKey.syncListV2(envNamespace, reqUser, norm)),
                        )
                    } ?: PageResult.Failed(result.error)
                } else {
                    PageResult.Failed(result.error)
                }
            }
        }
    }

    override suspend fun feed(category: Category?, offset: Int, limit: Int): PageResult =
        page(NoticeQuery(view = NoticeView.BROWSE, category = category), cursor = null, limit = limit)

    override suspend fun follows(offset: Int, limit: Int): PageResult =
        page(NoticeQuery(view = NoticeView.FOLLOWING), cursor = null, limit = limit)

    override suspend fun detail(noticeId: String): DetailResult {
        if (!ContractStatus.NOTICE_DETAIL_IMPLEMENTED) {
            return DetailResult.Failed(ApiError.ContractPending("S3", "通知详情"))
        }
        val reqUser = currentUserId()
        val reqGen = authGeneration.current()
        val fetchEpoch = readCoordinator.currentEpoch()

        val result = api.noticeDetailV2(noticeId)

        if (!sameSession(reqUser, reqGen)) {
            return DetailResult.Failed(ApiError.SessionInvalid)
        }

        return when (result) {
            is ApiResult.Success -> {
                val raw = result.value
                val parsed = Mappers.noticeDetailV2(raw)
                    ?: return DetailResult.Failed(
                        ApiError.Unknown("bad_detail", "详情结构不完整", null),
                    )
                store.putString(CacheKey.detailV2(envNamespace, reqUser, noticeId), raw.toString())
                store.putString(CacheKey.syncDetailV2(envNamespace, reqUser, noticeId), now())
                val mergedFollow = followStore.recordFor(reqUser, parsed.item.follow)
                val mergedRead = readCoordinator.reconcileFetch(
                    userId = reqUser,
                    generation = reqGen,
                    noticeId = noticeId,
                    serverRead = parsed.item.read,
                    fetchEpoch = fetchEpoch,
                )
                DetailResult.Fresh(
                    parsed.copy(
                        item = parsed.item.copy(follow = mergedFollow, read = mergedRead),
                    ),
                )
            }

            is ApiResult.Failure -> {
                if (result.error == ApiError.NoticeNotFound) {
                    // 明确 404：立即清除该通知详情缓存与当前账号列表缓存，防止断网后复现已确认不可见通知。
                    invalidateNoticeOnNotFound(reqUser, noticeId)
                    return DetailResult.Failed(result.error)
                }
                if (isRetryableFailure(result.error)) {
                    cachedDetailFor(reqUser, reqGen, noticeId)?.let { cached ->
                        DetailResult.Cached(
                            detail = cached,
                            cachedAt = store.getString(CacheKey.syncDetailV2(envNamespace, reqUser, noticeId)),
                        )
                    } ?: DetailResult.Failed(result.error)
                } else {
                    DetailResult.Failed(result.error)
                }
            }
        }
    }

    override suspend fun setFollow(
        noticeId: String,
        starred: Boolean,
        expectedVersion: Long,
        idempotencyKey: String,
    ): ApiResult<FollowState> {
        if (!ContractStatus.FOLLOW_WRITE_IMPLEMENTED) {
            return ApiResult.Failure(ApiError.ContractPending("S4", "关注"))
        }
        val reqUser = currentUserId()
        val reqGen = authGeneration.current()
        val result = api.putFollow(noticeId, starred, expectedVersion, idempotencyKey)
        if (!sameSession(reqUser, reqGen)) {
            return ApiResult.Failure(ApiError.SessionInvalid)
        }
        return when (result) {
            is ApiResult.Success -> {
                val recorded = followStore.recordFor(reqUser, Mappers.follow(result.value, noticeId))
                // 关注成员变更后清除 following 列表缓存，避免离线展示已取消关注的条目。
                invalidateViewCaches(reqUser, NoticeView.FOLLOWING)
                ApiResult.Success(recorded)
            }

            is ApiResult.Failure -> {
                if (result.error == ApiError.NoticeNotFound) {
                    invalidateNoticeOnNotFound(reqUser, noticeId)
                }
                result
            }
        }
    }

    override suspend fun setRead(noticeId: String, read: Boolean): ApiResult<ReadState> {
        val reqUser = currentUserId()
        val reqGen = authGeneration.current()
        return readCoordinator.write(
            userId = reqUser,
            expectedGeneration = reqGen,
            currentUser = { currentUserId() },
            currentGeneration = { authGeneration.current() },
            noticeId = noticeId,
            targetRead = read,
            networkCall = {
                api.putNoticeRead(noticeId, read).map { Mappers.readStateV2(it) }
            },
        ).also { outcome ->
            if (outcome is ApiResult.Failure && outcome.error == ApiError.NoticeNotFound && sameSession(reqUser, reqGen)) {
                invalidateNoticeOnNotFound(reqUser, noticeId)
            }
        }
    }

    override fun cachedPage(query: NoticeQuery): NoticePage? =
        cachedPageFor(currentUserId(), authGeneration.current(), query.normalized())

    override fun cachedFeed(category: Category?): NoticePage? =
        cachedPage(NoticeQuery(view = NoticeView.BROWSE, category = category))

    override fun cachedDetail(noticeId: String): NoticeDetail? =
        cachedDetailFor(currentUserId(), authGeneration.current(), noticeId)

    override fun invalidateListCaches() {
        clearAllListCaches(currentUserId())
    }

    override fun newIdempotencyKey(): String = UUID.randomUUID().toString()

    // ------------------------------------------------------------ 内部保护与缓存管理

    private fun sameSession(reqUser: String, reqGen: Int): Boolean =
        currentUserId() == reqUser && authGeneration.current() == reqGen

    private fun isRetryableFailure(error: ApiError): Boolean =
        error.isNetworkFailure || error is ApiError.ServiceUnavailable

    private fun cachedPageFor(userId: String, generation: Int, query: NoticeQuery): NoticePage? {
        val raw = store.getString(CacheKey.listV2(envNamespace, userId, query)) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val parsed = Mappers.noticePageV2(obj) ?: return null
        val mergedFollows = followStore.mergePageFor(userId, parsed)
        val filtered = if (query.view == NoticeView.FOLLOWING) {
            mergedFollows.copy(items = mergedFollows.items.filter { it.follow.starred })
        } else {
            mergedFollows
        }
        return readCoordinator.applyKnownPage(userId, generation, filtered)
    }

    private fun cachedDetailFor(userId: String, generation: Int, noticeId: String): NoticeDetail? {
        val raw = store.getString(CacheKey.detailV2(envNamespace, userId, noticeId)) ?: return null
        val obj = JsonKit.parseObject(raw) ?: return null
        val parsed = Mappers.noticeDetailV2(obj) ?: return null
        val mergedFollow = followStore.mergeFor(userId, parsed.item.follow)
        val itemWithRead = readCoordinator.applyKnown(
            userId,
            generation,
            parsed.item.copy(follow = mergedFollow),
        )
        return parsed.copy(item = itemWithRead)
    }

    private fun invalidateNoticeOnNotFound(userId: String, noticeId: String) {
        store.remove(CacheKey.detailV2(envNamespace, userId, noticeId))
        store.remove(CacheKey.syncDetailV2(envNamespace, userId, noticeId))
        clearAllListCaches(userId)
    }

    private fun rememberListKey(userId: String, key: String) {
        val indexKey = CacheKey.listIndexV2(envNamespace, userId)
        val current = readKeyIndex(indexKey)
        if (key in current) return
        val updated = current + key
        store.putString(indexKey, JsonArray(updated.map { JsonPrimitive(it) }).toString())
    }

    private fun invalidateViewCaches(userId: String, view: NoticeView) {
        val indexKey = CacheKey.listIndexV2(envNamespace, userId)
        val current = readKeyIndex(indexKey)
        if (current.isEmpty()) return
        val marker = "|${view.wire}|"
        val kept = mutableListOf<String>()
        for (key in current) {
            if (marker in key) {
                store.remove(key)
                store.remove("sync|$key")
            } else {
                kept.add(key)
            }
        }
        store.putString(indexKey, JsonArray(kept.map { JsonPrimitive(it) }).toString())
    }

    private fun clearAllListCaches(userId: String) {
        val indexKey = CacheKey.listIndexV2(envNamespace, userId)
        val current = readKeyIndex(indexKey)
        for (key in current) {
            store.remove(key)
            store.remove("sync|$key")
        }
        store.remove(indexKey)
    }

    private fun readKeyIndex(indexKey: String): List<String> {
        val raw = store.getString(indexKey) ?: return emptyList()
        val array = JsonKit.parseElement(raw) as? JsonArray ?: return emptyList()
        return array.mapNotNull { (it as? JsonPrimitive)?.content }
    }

    private fun currentUserId(): String = userIdProvider() ?: "anonymous"

    private fun now(): String = OffsetDateTime.now().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
}
