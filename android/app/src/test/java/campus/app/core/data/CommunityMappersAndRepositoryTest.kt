package campus.app.core.data

import campus.app.core.model.CommunityAuthor
import campus.app.core.model.CommunityComment
import campus.app.core.model.CommunityFeedTab
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityQuery
import campus.app.core.model.CommunityStatus
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.PostBookmarkResult
import campus.app.core.model.PostLikeResult
import campus.app.core.model.PostType
import campus.app.feature.community.CommentCountSyncState
import campus.app.feature.community.PostDetailStateLogic
import campus.app.core.network.ApiClient
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.network.CommunityMappers
import campus.app.core.network.ErrorDecoder
import campus.app.core.network.JsonKit
import campus.app.core.session.AuthGeneration
import campus.app.core.storage.MemoryKeyValueStore
import campus.app.core.ui.DateDisplay
import campus.app.core.ui.describe
import kotlinx.coroutines.runBlocking
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/**
 * 模块 6 安卓社区专项单测：
 * 覆盖严格 JSON 映射、新增错误码、Unicode 码点校验、北京时间相对格式、
 * RealCommunityRepository 请求契约与世代防串号，以及 OfflineCommunityRepository 全链路。
 */
class CommunityMappersAndRepositoryTest {

    private class NoopCookieJar : CookieJar {
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) = Unit
        override fun loadForRequest(url: HttpUrl): List<Cookie> = emptyList()
    }

    private val samplePostCardJson = """
        {
          "post_id": "p1",
          "author": {
            "author_id": "u2",
            "nickname": "周学姐",
            "avatar_key": "campus_06",
            "grade": 4,
            "education_stage": "undergraduate",
            "region_name": "湖南长沙"
          },
          "body": "ICPC 与数模避坑分享",
          "topic_tags": ["competition"],
          "post_type": "answer",
          "notice_id": "n-1",
          "contest_id": "C01",
          "notice_title": "全国大学生数学建模竞赛校赛报名通知",
          "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
          "status": "visible",
          "created_at": "2026-12-06T05:23:14Z",
          "version": 1,
          "liked": false,
          "like_count": 3,
          "bookmarked": true,
          "bookmark_count": 2,
          "comment_count": 1,
          "preview_comments": [
            {
              "comment_id": "c1",
              "author_id": "u3",
              "nickname": "校园同学",
              "body": "很有帮助！",
              "created_at": "2026-12-06T05:30:00Z"
            }
          ]
        }
    """.trimIndent()

    @Test
    fun `CommunityMappers 严格解析帖子卡片与关联标题字段`() {
        val pageJson = JsonKit.parseObject("""{"items":[$samplePostCardJson],"next_cursor":"cur-2"}""")!!
        val page = CommunityMappers.postPage(pageJson)
        assertNotNull(page)
        assertEquals("cur-2", page!!.nextCursor)
        assertEquals(1, page.items.size)
        val post = page.items.first()
        assertEquals("p1", post.postId)
        assertEquals("周学姐", post.author.nickname)
        assertEquals("campus_06", post.author.avatarKey)
        assertEquals("大四", post.author.gradeLabel)
        assertEquals("湖南长沙", post.author.regionName)
        assertEquals(PostType.ANSWER, post.postType)
        assertEquals("全国大学生数学建模竞赛校赛报名通知", post.noticeTitle)
        assertEquals("全国大学生数学建模竞赛（高教社杯/CUMCM）", post.contestName)
        assertEquals(CommunityStatus.VISIBLE, post.status)
        assertEquals(1, post.previewComments.size)
        assertEquals("很有帮助！", post.previewComments.first().body)
    }

    @Test
    fun `CommunityMappers 拒绝缺失必填字段或类型错乱的响应`() {
        val missingAuthor = JsonKit.parseObject("""{"post_id":"p1","body":"hi"}""")!!
        assertNull(CommunityMappers.post(missingAuthor))

        val stringCount = JsonKit.parseObject("""{"post_id":"p1","liked":true,"like_count":"3"}""")!!
        assertNull(CommunityMappers.likeResult(stringCount))

        val userPageJson = JsonKit.parseObject(
            """
            {
              "author_id": "u2",
              "nickname": "校园同学",
              "avatar_key": null,
              "grade": 2,
              "education_stage": "undergraduate",
              "region_name": null,
              "signature": "正在刷算法题",
              "post_count": 4,
              "follower_count": 12,
              "following_count": 5,
              "is_following": true,
              "is_self": false
            }
            """.trimIndent(),
        )!!
        val userPage = CommunityMappers.userPage(userPageJson)
        assertNotNull(userPage)
        assertEquals("u2", userPage!!.author.authorId)
        assertEquals("大二", userPage.author.gradeLabel)
        assertEquals("正在刷算法题", userPage.signature)
        assertTrue(userPage.isFollowing)
        assertFalse(userPage.isSelf)
    }

    @Test
    fun `社区新增错误码 not_author 与 community_not_found 准确解码`() {
        val notAuthor = ErrorDecoder.fromHttp(403, "not_author", "无权操作")
        assertTrue(notAuthor is ApiError.NotAuthor)
        assertTrue(notAuthor.describe().contains("自己"))

        val notFound = ErrorDecoder.fromHttp(404, "community_not_found", "不存在")
        assertTrue(notFound is ApiError.CommunityNotFound)
        assertTrue(notFound.describe().contains("不存在") || notFound.describe().contains("撤回"))
    }

    @Test
    fun `CommunityTextRules 按 Unicode 码点计数并保留表情代理对`() {
        val emoji = "\uD83D\uDE00" // 1 code point, 2 UTF-16 units
        val v24 = CommunityTextRules.validateLength("\u3000${emoji.repeat(24)} ", 0, 24)
        assertTrue(v24.valid)
        assertEquals(24, v24.codePoints)

        val v25 = CommunityTextRules.validateLength(emoji.repeat(25), 0, 24)
        assertFalse(v25.valid)
        assertEquals(25, v25.codePoints)
    }

    @Test
    fun `DateDisplay communityTime 将 UTC 转为北京时间与相对时间`() {
        val now = Instant.parse("2026-12-06T06:00:00Z") // 北京时间 14:00
        assertEquals("刚刚", DateDisplay.communityTime("2026-12-06T05:59:30Z", now))
        assertEquals("15分钟前", DateDisplay.communityTime("2026-12-06T05:45:00Z", now))
        assertEquals("2小时前", DateDisplay.communityTime("2026-12-06T04:00:00Z", now))
        assertEquals("12-04 13:23", DateDisplay.communityTime("2026-12-04T05:23:00Z", now))
    }

    @Test
    fun `RealCommunityRepository 正确拼接查询参数与 CSRF 幂等头`() = runBlocking {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"items":[$samplePostCardJson],"next_cursor":null}"""))
        server.enqueue(MockResponse().setResponseCode(201).setBody(samplePostCardJson))
        server.enqueue(MockResponse().setResponseCode(204).setBody(""))
        server.start()
        try {
            val authGen = AuthGeneration()
            val api = ApiClient(
                baseUrl = server.url("/").toString().trimEnd('/'),
                cookieJar = NoopCookieJar(),
                csrfProvider = { "csrf-token-1" },
                authGeneration = authGen,
            )
            val repo = RealCommunityRepository(api, userIdProvider = { "u1" }, authGeneration = authGen)

            val listRes = repo.posts(
                query = CommunityQuery(
                    tab = CommunityFeedTab.FOLLOWING,
                    topicTag = "competition",
                    postType = PostType.ANSWER,
                    searchQuery = "ICPC",
                ),
                limit = 20,
            )
            assertTrue(listRes is ApiResult.Success)
            val req1 = server.takeRequest()
            assertEquals("GET", req1.method)
            assertEquals("/v2/community/posts", req1.requestUrl!!.encodedPath)
            assertEquals("latest", req1.requestUrl!!.queryParameter("sort"))
            assertEquals("true", req1.requestUrl!!.queryParameter("following_only"))
            assertEquals("competition", req1.requestUrl!!.queryParameter("topic_tag"))
            assertEquals("answer", req1.requestUrl!!.queryParameter("post_type"))
            assertEquals("ICPC", req1.requestUrl!!.queryParameter("q"))

            val createRes = repo.createPost(
                body = "求队友",
                topicTags = listOf("competition"),
                postType = PostType.HELP,
                noticeId = "n-1",
                contestId = "C01",
                idempotencyKey = "idem-key-12345678",
            )
            assertTrue(createRes is ApiResult.Success)
            val req2 = server.takeRequest()
            assertEquals("POST", req2.method)
            assertEquals("csrf-token-1", req2.getHeader("X-CSRF-Token"))
            assertEquals("idem-key-12345678", req2.getHeader("Idempotency-Key"))
            assertTrue(req2.body.readUtf8().contains("\"notice_id\":\"n-1\""))

            val delRes = repo.deletePost("p1")
            assertTrue(delRes is ApiResult.Success)
            val req3 = server.takeRequest()
            assertEquals("DELETE", req3.method)
            assertEquals("csrf-token-1", req3.getHeader("X-CSRF-Token"))
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `OfflineCommunityRepository 校验学籍门禁、分页评论、防自关注与同值编辑不增版`() = runBlocking {
        var completed = false
        val store = MemoryKeyValueStore()
        val repo = OfflineCommunityRepository(
            store = store,
            userIdProvider = { "u-me" },
            profileCompletedProvider = { completed },
        )

        // 未完善学籍：可浏览、可点赞，但禁止发帖与评论
        assertTrue(repo.posts(CommunityQuery()).let { it is ApiResult.Success && it.value.items.isNotEmpty() })
        val blockedPost = repo.createPost(body = "测试发帖", topicTags = listOf("competition"))
        assertTrue(blockedPost is ApiResult.Failure && blockedPost.error == ApiError.ProfileIncomplete)
        val blockedCmt = repo.createComment(postId = "demo-post-1", body = "测试评论")
        assertTrue(blockedCmt is ApiResult.Failure && blockedCmt.error == ApiError.ProfileIncomplete)

        // 完善学籍后：发帖、同值编辑不增版、实际修改增版、评论分页与删除
        completed = true
        val created = (repo.createPost(
            body = "大二计院求蓝桥杯队友",
            topicTags = listOf("competition"),
            postType = PostType.HELP,
            noticeId = "2a3f6473e4b903038056989816f0d6e4f7f58700",
        ) as ApiResult.Success).value
        assertEquals(1L, created.version)
        assertNotNull(created.noticeTitle)

        val sameEdit = (repo.updatePost(
            postId = created.postId,
            expectedVersion = 1L,
            body = "大二计院求蓝桥杯队友",
            bodySpecified = true,
        ) as ApiResult.Success).value
        assertEquals(1L, sameEdit.version)

        val realEdit = (repo.updatePost(
            postId = created.postId,
            expectedVersion = 1L,
            body = "大二计院求蓝桥杯和数模队友",
            bodySpecified = true,
        ) as ApiResult.Success).value
        assertEquals(2L, realEdit.version)

        // 发 3 条评论，按每页 2 条分页读取
        val c1 = (repo.createComment(created.postId, "第一条评论") as ApiResult.Success).value
        val c2 = (repo.createComment(created.postId, "回复第一条", replyToCommentId = c1.commentId) as ApiResult.Success).value
        assertEquals("校园同学", c2.replyToNickname)
        repo.createComment(created.postId, "第三条评论")

        val page1 = (repo.comments(created.postId, limit = 2) as ApiResult.Success).value
        assertEquals(2, page1.items.size)
        assertNotNull(page1.nextCursor)
        val page2 = (repo.comments(created.postId, cursor = page1.nextCursor, limit = 2) as ApiResult.Success).value
        assertEquals(1, page2.items.size)
        assertNull(page2.nextCursor)

        // 禁止关注自己，允许关注他人
        val selfFollow = repo.setFollow("u-me", true)
        assertTrue(selfFollow is ApiResult.Failure && selfFollow.error is ApiError.Validation)
        val followOther = (repo.setFollow("demo-author-zhou", true) as ApiResult.Success).value
        assertTrue(followOther.following)

        // 公开昵称与预设头像保存后持久生效
        val savedProfile = (repo.updatePublicProfile(
            nickname = "中南小码农",
            nicknameSpecified = true,
            avatarKey = "campus_06",
            avatarKeySpecified = true,
        ) as ApiResult.Success).value
        assertEquals("中南小码农", savedProfile.nickname)
        assertEquals("campus_06", savedProfile.avatarKey)

        // 撤回帖子后详情与评论均返回 404
        assertTrue(repo.deletePost(created.postId) is ApiResult.Success)
        val afterDelete = repo.postDetail(created.postId)
        assertTrue(afterDelete is ApiResult.Failure && afterDelete.error == ApiError.CommunityNotFound)
        val commentsAfterDelete = repo.comments(created.postId)
        assertTrue(commentsAfterDelete is ApiResult.Failure && commentsAfterDelete.error == ApiError.CommunityNotFound)
    }

    @Test
    fun `CommunityDraftStore 跨页与旋转恢复发帖和评论草稿并按账号隔离清除`() {
        val store = MemoryKeyValueStore()
        val drafts1 = CommunityDraftStore(envNamespace = "dev.local", store = store)
        val postScope = CommunityDraftStore.postScopeKey(
            editPostId = null,
            linkedNoticeId = "n-1",
            linkedContestId = null,
        )

        drafts1.savePostDraft(
            userId = "u-1",
            scopeKey = postScope,
            draft = PostComposerDraft(
                body = "求数模队友",
                topicTags = listOf("competition", "course"),
                postType = PostType.HELP,
                expectedVersion = 1L,
                idempotencyKey = "idem-post-001",
            ),
        )
        drafts1.saveCommentDraft(
            userId = "u-1",
            postId = "p-1",
            draft = CommentComposerDraft(
                body = "我可以负责建模与论文",
                replyTarget = CommentReplyTarget(
                    commentId = "c-1",
                    authorNickname = "陈工",
                    bodyPreview = "有一起准备的同学吗",
                ),
                idempotencyKey = "idem-cmt-001",
            ),
        )

        // 模拟旋转屏幕或导航返回后重建 DraftStore 实例
        val drafts2 = CommunityDraftStore(envNamespace = "dev.local", store = store)
        val restoredPost = drafts2.getPostDraft("u-1", postScope)
        assertNotNull(restoredPost)
        assertEquals("求数模队友", restoredPost!!.body)
        assertEquals(listOf("competition", "course"), restoredPost.topicTags)
        assertEquals(PostType.HELP, restoredPost.postType)
        assertEquals("idem-post-001", restoredPost.idempotencyKey)

        val restoredComment = drafts2.getCommentDraft("u-1", "p-1")
        assertNotNull(restoredComment)
        assertEquals("我可以负责建模与论文", restoredComment!!.body)
        assertEquals("c-1", restoredComment.replyTarget?.commentId)
        assertEquals("陈工", restoredComment.replyTarget?.authorNickname)
        assertEquals("idem-cmt-001", restoredComment.idempotencyKey)

        // 不同账号严格隔离
        assertNull(drafts2.getPostDraft("u-2", postScope))
        assertNull(drafts2.getCommentDraft("u-2", "p-1"))

        // 退出登录/切号时 clearAll 全部清空
        drafts2.clearAll()
        assertNull(drafts2.getPostDraft("u-1", postScope))
        assertNull(drafts2.getCommentDraft("u-1", "p-1"))
    }

    @Test
    fun `OfflineCommunityRepository 重建实例后保留新帖评论与互动，且删首屏评论后翻页不漏评`() = runBlocking {
        val store = MemoryKeyValueStore()
        val repo1 = OfflineCommunityRepository(
            store = store,
            storagePrefix = "demo.community.test",
            userIdProvider = { "u-me" },
            profileCompletedProvider = { true },
        )

        val created = (repo1.createPost(
            body = "旋转屏幕后不该消失的帖子",
            topicTags = listOf("competition"),
            postType = PostType.HELP,
        ) as ApiResult.Success).value
        assertTrue(repo1.setLike(created.postId, true) is ApiResult.Success)
        assertTrue(repo1.setBookmark(created.postId, true) is ApiResult.Success)
        assertTrue(repo1.setFollow("demo-author-zhou", true) is ApiResult.Success)

        val createdComments = (1..12).map { idx ->
            (repo1.createComment(created.postId, "第 $idx 条评论") as ApiResult.Success).value
        }

        // 模拟 Activity 旋转后重建 AppContainer / OfflineCommunityRepository
        val repo2 = OfflineCommunityRepository(
            store = store,
            storagePrefix = "demo.community.test",
            userIdProvider = { "u-me" },
            profileCompletedProvider = { true },
        )
        val detail = (repo2.postDetail(created.postId) as ApiResult.Success).value
        assertEquals("旋转屏幕后不该消失的帖子", detail.body)
        assertTrue(detail.liked)
        assertTrue(detail.bookmarked)
        assertEquals(12, detail.commentCount)
        val zhouPage = (repo2.userPage("demo-author-zhou") as ApiResult.Success).value
        assertTrue(zhouPage.isFollowing)

        // 首屏取前 10 条，删除首屏第 2 条并新建第 13 条，再翻下一页：
        // 应准确返回原第 11、12 条（不因偏移前移漏掉第 11 条，且第 13 条超过首屏上界对齐后端游标）
        val page1 = (repo2.comments(created.postId, limit = 10) as ApiResult.Success).value
        assertEquals(10, page1.items.size)
        assertNotNull(page1.nextCursor)

        assertTrue(repo2.deleteComment(createdComments[1].commentId) is ApiResult.Success)
        val c13 = (repo2.createComment(created.postId, "第 13 条评论") as ApiResult.Success).value

        val page2 = (repo2.comments(created.postId, cursor = page1.nextCursor, limit = 10) as ApiResult.Success).value
        assertEquals(
            listOf(createdComments[10].commentId, createdComments[11].commentId),
            page2.items.map { it.commentId },
        )
        assertNull(page2.nextCursor)
        assertFalse(page2.items.any { it.commentId == c13.commentId })

        // 坏游标返回 InvalidCursor，跨帖游标返回 ListChanged
        val badCursor = repo2.comments(created.postId, cursor = "off:10", limit = 10)
        assertTrue(badCursor is ApiResult.Failure && badCursor.error == ApiError.InvalidCursor)
        val crossPost = repo2.comments("demo-post-1", cursor = page1.nextCursor, limit = 10)
        assertTrue(crossPost is ApiResult.Failure && crossPost.error == ApiError.ListChanged)
    }

    @Test
    fun `PostDetailStateLogic 重放评论不重复累加总数，且并发点赞收藏与删评互不覆盖`() {
        val author = CommunityAuthor(
            authorId = "u1",
            nickname = "林同学",
            avatarKey = "campus_01",
            grade = 3,
            educationStage = "undergraduate",
            regionName = "湖南长沙",
        )
        fun mkComment(idx: Int) = CommunityComment(
            commentId = "c-$idx",
            postId = "p-1",
            author = author,
            body = "评论 $idx",
            status = CommunityStatus.VISIBLE,
            createdAt = "2026-12-06T05:00:${idx.toString().padStart(2, '0')}Z",
            replyToCommentId = null,
            replyToNickname = null,
        )
        val basePost = CommunityPost(
            postId = "p-1",
            author = author,
            body = "正文",
            topicTags = listOf("competition"),
            postType = PostType.HELP,
            noticeId = null,
            contestId = null,
            noticeTitle = null,
            contestName = null,
            status = CommunityStatus.VISIBLE,
            createdAt = "2026-12-06T04:00:00Z",
            version = 1L,
            liked = false,
            likeCount = 2,
            bookmarked = false,
            bookmarkCount = 1,
            commentCount = 12,
            previewComments = emptyList(),
        )
        val page1 = (1..10).map(::mkComment)
        val replayed12 = mkComment(12)

        // 场景 1：恢复草稿并用原幂等键重放第 12 条（服务端总数已是 12，首屏仅加载前 10 条）
        val replayOutcome = PostDetailStateLogic.onCommentCreated(
            currentPost = basePost,
            pagedComments = page1,
            localNewComments = emptyList(),
            deletedCommentIds = emptySet(),
            created = replayed12,
            reusedIdempotencyKey = true,
        )
        assertTrue(replayOutcome.needsServerCountCalibration)
        assertEquals(12, replayOutcome.updatedPost!!.commentCount)
        assertEquals(
            11,
            PostDetailStateLogic.displayedComments(page1, replayOutcome.localNewComments, emptySet()).size,
        )

        // 并行点赞、收藏后，再用权威详情校准评论总数，不得覆写已生效的点赞/收藏状态
        val likedPost = PostDetailStateLogic.mergeLike(
            replayOutcome.updatedPost,
            PostLikeResult(postId = "p-1", liked = true, likeCount = 3),
        )
        val bothPost = PostDetailStateLogic.mergeBookmark(
            likedPost,
            PostBookmarkResult(postId = "p-1", bookmarked = true, bookmarkCount = 2),
        )
        assertTrue(bothPost!!.liked)
        assertEquals(3, bothPost.likeCount)
        assertTrue(bothPost.bookmarked)
        assertEquals(2, bothPost.bookmarkCount)

        val calibrated = PostDetailStateLogic.calibrateCommentCount(
            current = bothPost,
            authoritative = basePost.copy(liked = false, likeCount = 2, bookmarked = false, bookmarkCount = 1, commentCount = 12),
        )!!
        assertEquals(12, calibrated.commentCount)
        assertTrue(calibrated.liked)
        assertEquals(3, calibrated.likeCount)
        assertTrue(calibrated.bookmarked)
        assertEquals(2, calibrated.bookmarkCount)

        // 翻页拉回第 11、12 条后自动去重，不出现两条 c-12
        val mergedAfterPage2 = PostDetailStateLogic.displayedComments(
            pagedComments = page1 + listOf(mkComment(11), replayed12),
            localNewComments = replayOutcome.localNewComments,
            deletedCommentIds = emptySet(),
        )
        assertEquals(12, mergedAfterPage2.size)
        assertEquals((1..12).map { "c-$it" }, mergedAfterPage2.map { it.commentId })

        // 场景 2：全新提交即时 +1，无需强制校准
        val freshOutcome = PostDetailStateLogic.onCommentCreated(
            currentPost = calibrated,
            pagedComments = page1 + listOf(mkComment(11), replayed12),
            localNewComments = emptyList(),
            deletedCommentIds = emptySet(),
            created = mkComment(13),
            reusedIdempotencyKey = false,
        )
        assertFalse(freshOutcome.needsServerCountCalibration)
        assertEquals(13, freshOutcome.updatedPost!!.commentCount)

        // 场景 3：同一评论重复触发删评仅扣减一次，且陈旧重载返回该 ID 时仍被过滤
        val (deleted1, postAfterDel1) = PostDetailStateLogic.onCommentDeleted(
            currentPost = freshOutcome.updatedPost,
            postId = "p-1",
            commentId = "c-2",
            deletedCommentIds = emptySet(),
        )
        assertEquals(12, postAfterDel1!!.commentCount)
        val (deleted2, postAfterDel2) = PostDetailStateLogic.onCommentDeleted(
            currentPost = postAfterDel1,
            postId = "p-1",
            commentId = "c-2",
            deletedCommentIds = deleted1,
        )
        assertEquals(12, postAfterDel2!!.commentCount)
        val afterStaleReload = PostDetailStateLogic.displayedComments(
            pagedComments = page1,
            localNewComments = emptyList(),
            deletedCommentIds = deleted2,
        )
        assertFalse(afterStaleReload.any { it.commentId == "c-2" })
    }

    @Test
    fun `CommentCountSyncState 静默期校准阻断乱序重复扣减与漏计，并保证失效后补发校准`() {
        val author = CommunityAuthor(
            authorId = "u1",
            nickname = "林同学",
            avatarKey = "campus_01",
            grade = 3,
            educationStage = "undergraduate",
            regionName = "湖南长沙",
        )
        fun mkPost(count: Int) = CommunityPost(
            postId = "p-1",
            author = author,
            body = "正文",
            topicTags = listOf("competition"),
            postType = null,
            noticeId = null,
            contestId = null,
            noticeTitle = null,
            contestName = null,
            status = CommunityStatus.VISIBLE,
            createdAt = "2026-12-06T04:00:00Z",
            version = 1L,
            liked = false,
            likeCount = 0,
            bookmarked = false,
            bookmarkCount = 0,
            commentCount = count,
            previewComments = emptyList(),
        )

        // 乱序场景 A：校准 GET 读到删除后的 11 先返回，DELETE 回调后返回 —— 绝不能重复扣减成 10
        var sync = CommentCountSyncState()
        var post = mkPost(12)
        sync = sync.onWriteStarted() // 重放评论开始
        val (s1, epoch1) = sync.onWriteFinished(needsCalibration = true)
        sync = s1
        assertNotNull(epoch1)

        // 校准 GET #1 尚未返回时，用户发起删评
        sync = sync.onWriteStarted()
        // 校准 GET #1 读到服务端删除后的 11 先到达，但此时删评仍在途，必须丢弃
        val (s2, accepted1) = sync.onCalibrationCompleted(epoch1!!)
        sync = s2
        assertFalse(accepted1)
        assertEquals(12, post.commentCount)

        // DELETE 成功回调后到，正常扣减 12 -> 11，并在进入静默期后自动补发 GET #2
        val (_, postAfterDel) = PostDetailStateLogic.onCommentDeleted(post, "p-1", "c-1", emptySet())
        post = postAfterDel!!
        assertEquals(11, post.commentCount)
        val (s3, epoch2) = sync.onWriteFinished(needsCalibration = false)
        sync = s3
        assertNotNull(epoch2)
        assertTrue(epoch2!! > epoch1)

        val (s4, accepted2) = sync.onCalibrationCompleted(epoch2)
        sync = s4
        assertTrue(accepted2)
        post = PostDetailStateLogic.calibrateCommentCount(post, mkPost(11))!!
        assertEquals(11, post.commentCount)

        // 乱序场景 B：422 重放后旧校准被下一条全新评论打断失效，仍自动补发静默校准得到准确总数 13
        var syncB = CommentCountSyncState()
        var postB = mkPost(11)
        syncB = syncB.onWriteStarted() // 422 返回后重放第 12 条（服务端 11 -> 12，本地等待校准仍为 11）
        val (sb1, bEpoch1) = syncB.onWriteFinished(needsCalibration = true)
        syncB = sb1
        assertNotNull(bEpoch1)

        // 校准 #1 返回前，用户发出全新第 13 条评论（needsCalibration = false）
        syncB = syncB.onWriteStarted()
        val (sb2, bAccepted1) = syncB.onCalibrationCompleted(bEpoch1!!)
        syncB = sb2
        assertFalse(bAccepted1) // 旧校准失效被丢弃
        postB = postB.copy(commentCount = postB.commentCount + 1) // 第 13 条即时 +1 -> 12
        val (sb3, bEpoch2) = syncB.onWriteFinished(needsCalibration = false)
        syncB = sb3
        assertNotNull(bEpoch2) // 虽然第 13 条本身无需校准，但因打断了旧校准仍必须补发替代校准
        val (sb4, bAccepted2) = syncB.onCalibrationCompleted(bEpoch2!!)
        syncB = sb4
        assertTrue(bAccepted2)
        postB = PostDetailStateLogic.calibrateCommentCount(postB, mkPost(13))!!
        assertEquals(13, postB.commentCount)

        // 乱序场景 C：陈旧 GET #1 在新 GET #2 启动后才迟到，不得误清 GET #2 的活跃标记
        var syncC = CommentCountSyncState()
        syncC = syncC.onWriteStarted()
        val (sc1, cEpoch1) = syncC.onWriteFinished(needsCalibration = true)
        syncC = sc1
        syncC = syncC.onWriteStarted() // 新写请求打断 cEpoch1
        val (sc2, cEpoch2) = syncC.onWriteFinished(needsCalibration = false) // 新写快速完成并启动 cEpoch2
        syncC = sc2
        assertNotNull(cEpoch2)
        val (sc3, lateAccepted) = syncC.onCalibrationCompleted(cEpoch1!!) // cEpoch1 迟到
        syncC = sc3
        assertFalse(lateAccepted)
        val (sc4, currentAccepted) = syncC.onCalibrationCompleted(cEpoch2!!) // cEpoch2 随后返回仍有效
        syncC = sc4
        assertTrue(currentAccepted)
        assertNull(syncC.activeCalibrationEpoch)

        // 乱序场景 D：两个评论写请求重叠在途时，不提前发起校准，待全部落定后只发一次静默校准
        var syncD = CommentCountSyncState()
        syncD = syncD.onWriteStarted() // 写 1 开始
        syncD = syncD.onWriteStarted() // 写 2 开始
        val (sd1, dEpochWhileBusy) = syncD.onWriteFinished(needsCalibration = true) // 写 1 完成但写 2 仍在途
        syncD = sd1
        assertNull(dEpochWhileBusy)
        val (sd2, dEpochQuiescent) = syncD.onWriteFinished(needsCalibration = false) // 写 2 完成进入静默期
        syncD = sd2
        assertNotNull(dEpochQuiescent)
    }
}
