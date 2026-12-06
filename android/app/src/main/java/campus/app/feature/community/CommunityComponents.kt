package campus.app.feature.community

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import campus.app.core.model.AvatarPresets
import campus.app.core.model.CommunityAuthor
import campus.app.core.model.CommunityPost
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.CommunityTopics
import campus.app.core.model.PostType
import campus.app.core.ui.DateDisplay
import campus.app.feature.common.AppCard
import campus.app.feature.common.NoticePill
import campus.app.ui.theme.LocalZhiYaoColors

/** 校园预设头像或昵称首字圆标；零外链图床依赖。 */
@Composable
fun UserAvatar(
    avatarKey: String?,
    nickname: String,
    size: Dp = 36.dp,
    onClick: (() -> Unit)? = null,
) {
    val preset = AvatarPresets.find(avatarKey)
    val bg = preset?.let { Color(it.bgHex) } ?: MaterialTheme.colorScheme.primaryContainer
    val fg = preset?.let { Color(it.fgHex) } ?: MaterialTheme.colorScheme.onPrimaryContainer
    val symbol = preset?.badgeText ?: firstGlyph(nickname)
    val base = Modifier
        .size(size)
        .clip(CircleShape)
        .background(bg)
        .let { m -> if (onClick != null) m.clickable(onClick = onClick) else m }

    Box(modifier = base, contentAlignment = Alignment.Center) {
        Text(
            text = symbol,
            color = fg,
            fontWeight = FontWeight.Bold,
            fontSize = if (size >= 48.dp) 20.sp else 14.sp,
            maxLines = 1,
        )
    }
}

private fun firstGlyph(text: String): String {
    val cleaned = text.trim()
    if (cleaned.isEmpty()) return "校"
    val cp = cleaned.codePointAt(0)
    return String(Character.toChars(cp))
}

/** 帖子/评论顶部作者信息行：头像 + 昵称 + 年级 + 地域（若填）+ 时间。 */
@Composable
fun AuthorHeaderRow(
    author: CommunityAuthor,
    createdAt: String,
    onAuthorClick: () -> Unit,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        UserAvatar(
            avatarKey = author.avatarKey,
            nickname = author.nickname,
            size = 38.dp,
            onClick = onAuthorClick,
        )
        Column(
            modifier = Modifier
                .weight(1f)
                .clickable(onClick = onAuthorClick),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = author.nickname,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                author.gradeLabel?.let { grade ->
                    NoticePill(
                        text = grade,
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                }
            }
            val meta = listOfNotNull(
                DateDisplay.communityTime(createdAt).takeIf { it.isNotBlank() },
                author.regionName?.takeIf { it.isNotBlank() },
            ).joinToString(" · ")
            if (meta.isNotEmpty()) {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = meta,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        trailing?.invoke()
    }
}

/** 帖子关联通知/竞赛小蓝条，点击关联通知直接跳通知详情。 */
@Composable
fun LinkedAssociationChip(
    noticeId: String?,
    noticeTitle: String?,
    contestName: String?,
    onOpenNotice: ((String) -> Unit)? = null,
) {
    if (noticeTitle.isNullOrBlank() && contestName.isNullOrBlank()) return

    val canJumpNotice = !noticeId.isNullOrBlank() && !noticeTitle.isNullOrBlank() && onOpenNotice != null
    val label = when {
        !noticeTitle.isNullOrBlank() -> "关联通知：$noticeTitle"
        !contestName.isNullOrBlank() -> "关联竞赛：$contestName"
        else -> return
    }

    OutlinedCard(
        modifier = Modifier
            .fillMaxWidth()
            .let { m ->
                if (canJumpNotice) m.clickable { onOpenNotice!!.invoke(noticeId!!) } else m
            },
        shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.28f)),
        colors = CardDefaults.outlinedCardColors(
            containerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.42f),
        ),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 10.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.onPrimaryContainer,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (canJumpNotice) {
                Text(
                    text = "查看 ↗",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }
    }
}

/** 社区帖子卡片：头像、用户名、年级、地域、时间、标签、正文摘要、关联通知、最多 2 条评论预览与互动栏。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CommunityPostCard(
    post: CommunityPost,
    isSelfAuthor: Boolean,
    likeBusy: Boolean,
    bookmarkBusy: Boolean,
    onOpenDetail: () -> Unit,
    onOpenAuthor: (String) -> Unit,
    onOpenNotice: (String) -> Unit,
    onToggleLike: () -> Unit,
    onToggleBookmark: () -> Unit,
    onReport: () -> Unit,
    onEdit: (() -> Unit)? = null,
    onDelete: (() -> Unit)? = null,
) {
    val semantic = LocalZhiYaoColors.current
    var menuExpanded by remember(post.postId) { mutableStateOf(false) }

    AppCard(
        modifier = Modifier.fillMaxWidth(),
        onClick = onOpenDetail,
        innerPadding = 14.dp,
    ) {
        AuthorHeaderRow(
            author = post.author,
            createdAt = post.createdAt,
            onAuthorClick = { onOpenAuthor(post.author.authorId) },
            trailing = {
                Box {
                    TextButton(onClick = { menuExpanded = true }) {
                        Text("···", fontWeight = FontWeight.Bold)
                    }
                    DropdownMenu(
                        expanded = menuExpanded,
                        onDismissRequest = { menuExpanded = false },
                    ) {
                        DropdownMenuItem(
                            text = { Text(if (post.bookmarked) "取消收藏" else "收藏帖子") },
                            onClick = {
                                menuExpanded = false
                                onToggleBookmark()
                            },
                        )
                        if (isSelfAuthor && onEdit != null) {
                            DropdownMenuItem(
                                text = { Text("编辑帖子") },
                                onClick = {
                                    menuExpanded = false
                                    onEdit()
                                },
                            )
                        }
                        if (isSelfAuthor && onDelete != null) {
                            DropdownMenuItem(
                                text = { Text("撤回帖子", color = MaterialTheme.colorScheme.error) },
                                onClick = {
                                    menuExpanded = false
                                    onDelete()
                                },
                            )
                        }
                        if (!isSelfAuthor) {
                            DropdownMenuItem(
                                text = { Text("举报帖子") },
                                onClick = {
                                    menuExpanded = false
                                    onReport()
                                },
                            )
                        }
                    }
                }
            },
        )

        Spacer(Modifier.height(8.dp))

        // 帖型与话题标签
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            post.postType?.let { type ->
                val isAnswer = type == PostType.ANSWER
                NoticePill(
                    text = type.label,
                    containerColor = if (isAnswer) {
                        MaterialTheme.colorScheme.primary
                    } else {
                        semantic.warningAccent.copy(alpha = 0.16f)
                    },
                    contentColor = if (isAnswer) {
                        MaterialTheme.colorScheme.onPrimary
                    } else {
                        semantic.warningAccent
                    },
                    bold = true,
                )
            }
            post.topicTags.forEach { tag ->
                NoticePill(
                    text = "#${CommunityTopics.labelOf(tag)}",
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                    contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(8.dp))

        Text(
            text = post.body,
            style = MaterialTheme.typography.bodyMedium,
            lineHeight = 23.sp,
            color = MaterialTheme.colorScheme.onSurface,
            maxLines = 6,
            overflow = TextOverflow.Ellipsis,
        )

        if (!post.noticeTitle.isNullOrBlank() || !post.contestName.isNullOrBlank()) {
            Spacer(Modifier.height(8.dp))
            LinkedAssociationChip(
                noticeId = post.noticeId,
                noticeTitle = post.noticeTitle,
                contestName = post.contestName,
                onOpenNotice = onOpenNotice,
            )
        }

        // 列表卡片最多展示 2 条精选/最新公开评论预览，避免刷屏。
        if (post.previewComments.isNotEmpty()) {
            Spacer(Modifier.height(8.dp))
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f))
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                post.previewComments.take(2).forEach { preview ->
                    Text(
                        text = "${preview.nickname}：${preview.body}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }

        Spacer(Modifier.height(10.dp))

        // 底部互动栏：评论、点赞、收藏
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                ActionCountChip(
                    text = "评论 ${post.commentCount}",
                    active = false,
                    enabled = true,
                    onClick = onOpenDetail,
                )
                ActionCountChip(
                    text = if (post.liked) "已赞 ${post.likeCount}" else "赞 ${post.likeCount}",
                    active = post.liked,
                    enabled = !likeBusy,
                    onClick = onToggleLike,
                )
                ActionCountChip(
                    text = if (post.bookmarked) "★ 已藏 ${post.bookmarkCount}" else "☆ 收藏 ${post.bookmarkCount}",
                    active = post.bookmarked,
                    enabled = !bookmarkBusy,
                    onClick = onToggleBookmark,
                )
            }
        }
    }
}

@Composable
fun ActionCountChip(
    text: String,
    active: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val bg = if (active) {
        MaterialTheme.colorScheme.primaryContainer
    } else {
        MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.6f)
    }
    val fg = if (active) {
        MaterialTheme.colorScheme.onPrimaryContainer
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(8.dp))
            .background(bg)
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 5.dp),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = if (active) FontWeight.SemiBold else FontWeight.Medium,
            color = fg,
        )
    }
}

/** 举报弹窗：要求 5–200 码点有效理由。 */
@Composable
fun ReportDialog(
    targetLabel: String,
    busy: Boolean,
    error: String?,
    onDismiss: () -> Unit,
    onSubmit: (String) -> Unit,
) {
    var reason by remember { mutableStateOf("") }
    val check = CommunityTextRules.validateLength(
        reason,
        CommunityTextRules.REPORT_REASON_MIN,
        CommunityTextRules.REPORT_REASON_MAX,
    )

    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("举报$targetLabel") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    text = "请说明举报原因（${CommunityTextRules.REPORT_REASON_MIN}–${CommunityTextRules.REPORT_REASON_MAX} 字），提交后将由校园维护者审核。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    value = reason,
                    onValueChange = { reason = it },
                    placeholder = { Text("例如：广告引流、不实信息或不友善言论") },
                    minLines = 3,
                    maxLines = 5,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    text = "${check.codePoints} / ${CommunityTextRules.REPORT_REASON_MAX}",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (check.codePoints > CommunityTextRules.REPORT_REASON_MAX) {
                        MaterialTheme.colorScheme.error
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
                error?.let {
                    Text(
                        text = it,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onSubmit(check.cleaned) },
                enabled = check.valid && !busy,
            ) {
                Text(if (busy) "提交中…" else "提交举报")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !busy) {
                Text("取消")
            }
        },
    )
}
