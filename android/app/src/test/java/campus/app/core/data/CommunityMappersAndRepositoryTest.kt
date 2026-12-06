package campus.app.core.data

import campus.app.core.model.CommunityFeedTab
import campus.app.core.model.CommunityQuery
import campus.app.core.model.CommunityStatus
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.PostType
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
}
