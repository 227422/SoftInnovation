package campus.app.core.data

import campus.app.core.model.NoticeItem
import campus.app.core.model.NoticePage
import campus.app.core.model.ReadState
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

/**
 * 已读状态协调器（与关注版本锁分开）。
 *
 * 解决三类竞态：
 * 1. 自动标读与手动切未读按 (account, noticeId) 串行执行，避免后发先至覆盖最新操作；
 * 2. 请求发出前捕获全局写序号 [currentEpoch]，早于本地写操作发出的旧 GET 不得覆盖最新写结果；
 * 3. 在本地写完成之后发起的新 GET 正常接受服务端最新状态，确保跨设备变更在刷新后可见。
 */
class ReadStateCoordinator {

    private data class Key(val userId: String, val noticeId: String)

    private data class Entry(
        val read: Boolean,
        val generation: Long,
        val lastWriteEpoch: Long,
    )

    private val epoch = AtomicLong(0L)
    private val mutexes = ConcurrentHashMap<Key, Mutex>()
    private val inFlight = ConcurrentHashMap<Key, Int>()
    private val entries = ConcurrentHashMap<Key, Entry>()

    fun currentEpoch(): Long = epoch.get()

    /**
     * 串行执行单个账号单个通知的已读写入；写入前后均校验账号与认证代次。
     */
    suspend fun write(
        userId: String,
        expectedGeneration: Long,
        currentUser: () -> String?,
        currentGeneration: () -> Long,
        noticeId: String,
        targetRead: Boolean,
        networkCall: suspend () -> ApiResult<ReadState>,
    ): ApiResult<ReadState> {
        val key = Key(userId, noticeId)
        val lock = mutexes.computeIfAbsent(key) { Mutex() }
        return lock.withLock {
            if (currentUser() != userId || currentGeneration() != expectedGeneration) {
                return@withLock ApiResult.Failure(ApiError.SessionInvalid)
            }
            inFlight.merge(key, 1) { a, b -> a + b }
            try {
                val result = networkCall()
                if (currentUser() != userId || currentGeneration() != expectedGeneration) {
                    return@withLock ApiResult.Failure(ApiError.SessionInvalid)
                }
                if (result is ApiResult.Success) {
                    val nextEpoch = epoch.incrementAndGet()
                    entries[key] = Entry(
                        read = result.value.read,
                        generation = expectedGeneration,
                        lastWriteEpoch = nextEpoch,
                    )
                }
                result
            } finally {
                inFlight.compute(key) { _, count ->
                    val next = (count ?: 1) - 1
                    if (next <= 0) null else next
                }
            }
        }
    }

    /**
     * 协调有效网络 GET 带回的已读值：
     * 若在本次 GET 期间或之后发生了本地已读写入，保留本地更新结果；否则接受服务端最新值。
     */
    fun reconcileFetch(
        userId: String,
        generation: Long,
        noticeId: String,
        serverRead: Boolean,
        fetchEpoch: Long,
    ): Boolean {
        val key = Key(userId, noticeId)
        val existing = entries[key]
        val hasInFlight = (inFlight[key] ?: 0) > 0
        if (existing != null && existing.generation == generation) {
            if (hasInFlight || existing.lastWriteEpoch > fetchEpoch) {
                return existing.read
            }
        }
        entries[key] = Entry(
            read = serverRead,
            generation = generation,
            lastWriteEpoch = existing?.takeIf { it.generation == generation }?.lastWriteEpoch ?: 0L,
        )
        return serverRead
    }

    fun reconcilePage(userId: String, generation: Long, page: NoticePage, fetchEpoch: Long): NoticePage =
        page.copy(
            items = page.items.map { item ->
                item.copy(read = reconcileFetch(userId, generation, item.noticeId, item.read, fetchEpoch))
            },
        )

    /** 仅用于离线缓存回退或页面返回时叠加内存已知最新状态，不改写写入序号。 */
    fun applyKnown(userId: String, generation: Long, item: NoticeItem): NoticeItem {
        val known = entries[Key(userId, item.noticeId)]
            ?.takeIf { it.generation == generation }
            ?: return item
        return item.copy(read = known.read)
    }

    fun applyKnownPage(userId: String, generation: Long, page: NoticePage): NoticePage =
        page.copy(items = page.items.map { applyKnown(userId, generation, it) })

    fun clearForUser(userId: String) {
        entries.keys.removeIf { it.userId == userId }
        mutexes.keys.removeIf { it.userId == userId }
    }

    fun clearAll() {
        entries.clear()
        inFlight.clear()
        mutexes.clear()
    }
}
