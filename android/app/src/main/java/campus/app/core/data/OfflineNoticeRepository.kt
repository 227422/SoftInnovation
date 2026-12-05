package campus.app.core.data

import android.content.Context
import campus.app.core.model.Category
import campus.app.core.model.FollowState
import campus.app.core.model.NoticeDetail
import campus.app.core.model.NoticeItem
import campus.app.core.model.NoticePage
import campus.app.core.model.NoticeQuery
import campus.app.core.model.NoticeView
import campus.app.core.model.OpenState
import campus.app.core.model.ReadState
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.JsonKit
import campus.app.core.network.Mappers
import java.util.UUID

/**
 * 离线演示版的通知仓库（demo flavor 使用）。
 *
 * 数据来自 `assets/offline`：一份真实抓取结果的旧格式快照（列表 + 11 条详情），
 * 保留 [Mappers.appPage] / [Mappers.appDetail] 解析边界，并在内存里模拟 v2 三视图、
 * 稳定发布时间排序、游标分页、同态关注和幂等已读状态。
 */
class OfflineNoticeRepository(private val context: Context) : NoticeRepository {

    override val feedFeature: ContractFeature
        get() = ContractFeature(available = true, phase = "OFFLINE", name = "通知列表")

    override val followFeature: ContractFeature
        get() = ContractFeature(available = true, phase = "OFFLINE", name = "我的关注")

    private val followStates = mutableMapOf<String, FollowState>()
    private val readStates = mutableMapOf<String, Boolean>()

    /** 快照只读一次，之后按发布时间降序、空日期末尾、noticeId 升序排好。 */
    private val allItems: List<NoticeItem> by lazy {
        val raw = readAsset("offline/feed.json") ?: return@lazy emptyList()
        val page = JsonKit.parseObject(raw)?.let { Mappers.appPage(it) }
        page?.items.orEmpty()
            .sortedWith(
                compareBy<NoticeItem> { it.publishedAt.isNullOrBlank() }
                    .thenByDescending { it.publishedAt.orEmpty() }
                    .thenBy { it.noticeId },
            )
    }

    override suspend fun page(query: NoticeQuery, cursor: String?, limit: Int): PageResult {
        val norm = query.normalized()
        val offset = parseCursor(cursor)
            ?: return PageResult.Failed(ApiError.InvalidCursor)

        val matched = allItems
            .map { decorate(it) }
            .filter { item ->
                when (norm.view) {
                    NoticeView.SUBSCRIBED -> item.openState != OpenState.CLOSED
                    NoticeView.BROWSE -> true
                    NoticeView.FOLLOWING -> item.follow.starred
                }
            }
            .filter { item -> norm.category == null || item.category == norm.category }
            .filter { item -> !norm.q4MatchOnly || item.q4Match }
            .filter { item -> norm.contestBadge == null || item.contestBadge?.status == norm.contestBadge }

        val slice = matched.drop(offset).take(limit)
        val nextOffset = offset + slice.size
        val nextCursor = if (nextOffset < matched.size) "off:$nextOffset" else null
        return PageResult.Fresh(
            NoticePage(
                items = slice,
                nextCursor = nextCursor,
                total = matched.size,
                offset = offset,
                limit = limit,
            ),
        )
    }

    override suspend fun feed(category: Category?, offset: Int, limit: Int): PageResult =
        page(NoticeQuery(view = NoticeView.BROWSE, category = category), cursor = if (offset == 0) null else "off:$offset", limit = limit)

    override suspend fun detail(noticeId: String): DetailResult {
        val raw = readAsset("offline/details/$noticeId.json")
            ?: return DetailResult.Failed(ApiError.NoticeNotFound)
        val detail = JsonKit.parseObject(raw)?.let { Mappers.appDetail(it) }
            ?: return DetailResult.Failed(
                ApiError.Unknown("offline_broken", "离线副本解析失败", null),
            )
        return DetailResult.Fresh(detail.copy(item = decorate(detail.item)))
    }

    override suspend fun follows(offset: Int, limit: Int): PageResult =
        page(NoticeQuery(view = NoticeView.FOLLOWING), cursor = if (offset == 0) null else "off:$offset", limit = limit)

    override suspend fun setFollow(
        noticeId: String,
        starred: Boolean,
        expectedVersion: Long,
        idempotencyKey: String,
    ): ApiResult<FollowState> {
        val current = followStates[noticeId] ?: FollowState(noticeId = noticeId)
        if (expectedVersion != current.version) {
            return ApiResult.Failure(ApiError.VersionConflict)
        }
        // 与后端同态写入规则一致：状态无变化（含初始 false/v0）不递增版本号。
        if (current.starred == starred) {
            return ApiResult.Success(current)
        }
        val next = FollowState(
            noticeId = noticeId,
            starred = starred,
            followedAt = null,
            version = current.version + 1,
        )
        followStates[noticeId] = next
        return ApiResult.Success(next)
    }

    override suspend fun setRead(noticeId: String, read: Boolean): ApiResult<ReadState> {
        if (allItems.none { it.noticeId == noticeId }) {
            return ApiResult.Failure(ApiError.NoticeNotFound)
        }
        readStates[noticeId] = read
        return ApiResult.Success(ReadState(noticeId = noticeId, read = read))
    }

    override fun cachedPage(query: NoticeQuery): NoticePage? {
        val norm = query.normalized()
        val matched = allItems.map { decorate(it) }
            .filter { item -> norm.category == null || item.category == norm.category }
            .filter { item -> norm.view != NoticeView.FOLLOWING || item.follow.starred }
        return NoticePage(items = matched, total = matched.size)
    }

    override fun cachedFeed(category: Category?): NoticePage? =
        cachedPage(NoticeQuery(view = NoticeView.BROWSE, category = category))

    override fun cachedDetail(noticeId: String): NoticeDetail? = null

    override fun newIdempotencyKey(): String = UUID.randomUUID().toString()

    private fun decorate(item: NoticeItem): NoticeItem =
        item.copy(
            follow = followStates[item.noticeId] ?: FollowState(noticeId = item.noticeId),
            read = readStates[item.noticeId] ?: false,
        )

    private fun parseCursor(cursor: String?): Int? {
        if (cursor == null) return 0
        if (!cursor.startsWith("off:")) return null
        return cursor.removePrefix("off:").toIntOrNull()?.takeIf { it >= 0 }
    }

    private fun readAsset(path: String): String? = try {
        context.assets.open(path).bufferedReader().use { it.readText() }
    } catch (e: Exception) {
        null
    }
}
