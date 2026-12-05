package campus.app.core.data

import campus.app.core.model.CatalogPage
import campus.app.core.model.Category
import campus.app.core.model.FollowState
import campus.app.core.model.GradeOption
import campus.app.core.model.NoticeDetail
import campus.app.core.model.NoticePage
import campus.app.core.model.NoticeQuery
import campus.app.core.model.PreferenceKind
import campus.app.core.model.Preferences
import campus.app.core.model.ProfileEdit
import campus.app.core.model.ProfileResponse
import campus.app.core.model.ProvinceOption
import campus.app.core.model.QuestionnaireAnswers
import campus.app.core.model.QuestionnaireCatalog
import campus.app.core.model.QuestionnaireSave
import campus.app.core.model.ReadState
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult

/**
 * 一类通知的一页结果。
 *
 * 特意把"新数据"与"缓存数据"分成两种成功：
 * 契约要求离线时必须显示缓存时间和离线状态，不能冒充最新结果。
 */
sealed interface PageResult {
    data class Fresh(val page: NoticePage) : PageResult
    data class Cached(val page: NoticePage, val cachedAt: String?) : PageResult
    data class Failed(val error: ApiError) : PageResult
}

sealed interface DetailResult {
    data class Fresh(val detail: NoticeDetail) : DetailResult
    data class Cached(val detail: NoticeDetail, val cachedAt: String?) : DetailResult
    data class Failed(val error: ApiError) : DetailResult
}

/**
 * 某个接口在共同契约里的可用状态。
 * [available] 为 false 时，界面必须明确显示"接口计划于 [phase] 上线"，
 * 不得偷偷改用样例数据或旧接口。
 */
data class ContractFeature(
    val available: Boolean,
    val phase: String,
    val name: String,
) {
    val pendingMessage: String
        get() = "${name}接口尚未上线（后端计划 $phase 阶段实现），当前无法读取真实数据"
}

interface ProfileRepository {
    suspend fun schools(prefix: String? = null): ApiResult<CatalogPage>
    suspend fun colleges(schoolId: String): ApiResult<CatalogPage>
    suspend fun majors(schoolId: String, collegeId: String): ApiResult<CatalogPage>
    suspend fun grades(): ApiResult<List<GradeOption>>

    /** 地域字典（省 → 市）：选填，只用于社区展示，不参与通知筛选。 */
    suspend fun regions(): ApiResult<List<ProvinceOption>>
    suspend fun load(): ApiResult<ProfileResponse>
    suspend fun save(edit: ProfileEdit, idempotencyKey: String): ApiResult<ProfileResponse>
    suspend fun loadPreferences(): ApiResult<Preferences>
    suspend fun savePreferences(preferences: Preferences, idempotencyKey: String): ApiResult<Preferences>
    suspend fun preferenceOptions(kind: PreferenceKind): ApiResult<CatalogPage>

    /** 题库：正式包从后端取，演示包读随包副本。 */
    suspend fun questionnaireCatalog(): ApiResult<QuestionnaireCatalog>

    /** 个人问卷：没答过时返回七道空题与 version=0。 */
    suspend fun questionnaire(): ApiResult<QuestionnaireAnswers>

    /** 按题保存；未提交的题保留原答案。 */
    suspend fun saveQuestionnaire(
        save: QuestionnaireSave,
        idempotencyKey: String,
    ): ApiResult<QuestionnaireAnswers>

    fun newIdempotencyKey(): String

    /**
     * 演示用：把本机样例身份恢复成"刚注册、还没填过"的状态。
     * 真实后端创建新账号后本来就返回 completed=false，因此默认为空实现。
     */
    fun resetForNewAccount() = Unit
}

interface NoticeRepository {
    val feedFeature: ContractFeature
    val followFeature: ContractFeature

    /** v2 三视图游标分页读取：支持订阅、全部、关注及分类/竞赛筛选。 */
    suspend fun page(query: NoticeQuery, cursor: String? = null, limit: Int = 20): PageResult

    suspend fun feed(category: Category?, offset: Int = 0, limit: Int = 20): PageResult

    suspend fun detail(noticeId: String): DetailResult

    suspend fun follows(offset: Int = 0, limit: Int = 20): PageResult

    /** 关注/取消关注：提交目标状态（不是 toggle）。 */
    suspend fun setFollow(
        noticeId: String,
        starred: Boolean,
        expectedVersion: Long,
        idempotencyKey: String,
    ): ApiResult<FollowState>

    /** 标记已读或未读：纯幂等目标状态写入，无版本锁。 */
    suspend fun setRead(
        noticeId: String,
        read: Boolean,
    ): ApiResult<ReadState>

    /** 只读缓存，不发请求。用于断网时先出内容。 */
    fun cachedPage(query: NoticeQuery): NoticePage?

    fun cachedFeed(category: Category?): NoticePage?

    fun cachedDetail(noticeId: String): NoticeDetail?

    /** 当学籍或问卷偏好修改后主动失效相关列表缓存。 */
    fun invalidateListCaches() = Unit

    fun newIdempotencyKey(): String
}
