package campus.app.feature.mine

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.model.ProfileResponse
import campus.app.core.model.PublicProfile
import campus.app.core.network.ApiResult
import campus.app.core.ui.describe
import campus.app.feature.common.AppCard
import campus.app.feature.community.PublicProfileEditDialog
import campus.app.feature.community.UserAvatar
import kotlinx.coroutines.launch

/**
 * 「我的」：公开形象（昵称与预设头像）、社区快捷入口（主页与收藏帖）、学籍身份、画像问卷与退出登录。
 */
@Composable
fun MineScreen(
    onEditProfile: () -> Unit,
    onOpenGoals: () -> Unit,
    onOpenBookmarkedPosts: () -> Unit = {},
    onOpenMyPublicProfile: (String) -> Unit = {},
    onLoggedOut: () -> Unit,
) {
    val container = LocalAppContainer.current
    val scope = rememberCoroutineScope()
    val currentUserId = container.currentUserId()

    var publicProfile by remember { mutableStateOf<PublicProfile?>(null) }
    var showEditPublicProfile by remember { mutableStateOf(false) }

    var profileResponse by remember { mutableStateOf<ProfileResponse?>(null) }
    var profileError by remember { mutableStateOf<String?>(null) }
    var profileLoading by remember { mutableStateOf(true) }
    var portraitLine by remember { mutableStateOf<String?>(null) }
    var signatureLine by remember { mutableStateOf<String?>(null) }
    var loggingOut by remember { mutableStateOf(false) }

    LaunchedEffect(container) {
        profileLoading = true
        profileError = null
        profileResponse = null

        when (val res = container.community.publicProfile()) {
            is ApiResult.Success -> publicProfile = res.value
            is ApiResult.Failure -> Unit
        }

        when (val result = container.profile.load()) {
            is ApiResult.Success -> profileResponse = result.value
            is ApiResult.Failure -> profileError = result.error.describe()
        }
        profileLoading = false

        // 画像：问卷答了几题、订阅了几类通知，签名单独一行。
        when (val result = container.profile.questionnaire()) {
            is ApiResult.Success -> {
                val answers = result.value.answers
                val answered = answers.count { it.value.isNotEmpty() }
                val categories = result.value.subscribedCategoryCount
                portraitLine = if (answered == 0) {
                    null
                } else {
                    "已填 $answered / 7 题 · 订阅 $categories 类通知"
                }
                signatureLine = result.value.signature?.takeIf { it.isNotBlank() }
            }

            is ApiResult.Failure -> {
                portraitLine = null
                signatureLine = null
            }
        }
    }

    fun logout() {
        if (loggingOut) return
        loggingOut = true
        scope.launch {
            // 服务端撤销失败也要回到登录页；退出只清除本机会话。
            runCatching { container.session.logout() }
            onLoggedOut()
        }
    }

    val profile = profileResponse?.profile
    val completed = profileResponse?.completed == true && profile != null
    val schoolName = profile?.schoolName?.takeIf { it.isNotBlank() }
    val detailLine = listOfNotNull(
        profile?.collegeName?.takeIf { it.isNotBlank() },
        profile?.majorName?.takeIf { it.isNotBlank() },
        profile?.grade?.let { "第${it}年" },
        profile?.regionName?.takeIf { it.isNotBlank() },
    ).joinToString(" · ")

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        // ------------------------------------------------ 公开形象（社区昵称与预设头像）
        AppCard(
            modifier = Modifier.fillMaxWidth(),
            onClick = { showEditPublicProfile = true },
            innerPadding = 16.dp,
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                UserAvatar(
                    avatarKey = publicProfile?.avatarKey,
                    nickname = publicProfile?.displayNickname ?: "校园同学",
                    size = 48.dp,
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = publicProfile?.displayNickname ?: "校园同学",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(Modifier.height(2.dp))
                    Text(
                        text = "社区公开昵称与预设头像（绝不展示邮箱）",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Text(
                    text = "编辑",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        // ------------------------------------------------ 我的社区快捷入口
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            AppCard(
                modifier = Modifier.weight(1f),
                onClick = { currentUserId?.let { onOpenMyPublicProfile(it) } },
                innerPadding = 14.dp,
            ) {
                Text(
                    text = "我的主页",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "发过的帖与粉丝",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            AppCard(
                modifier = Modifier.weight(1f),
                onClick = onOpenBookmarkedPosts,
                innerPadding = 14.dp,
            ) {
                Text(
                    text = "收藏的帖子",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "随时回看干货",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        // ------------------------------------------------ 身份
        AppCard(
            modifier = Modifier.fillMaxWidth(),
            onClick = onEditProfile,
            innerPadding = 16.dp,
        ) {
            Text(
                text = "我的身份",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = when {
                        profileLoading -> "正在读取…"
                        completed && schoolName != null -> schoolName
                        else -> "未填写"
                    },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = "修改",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            if (!profileLoading && detailLine.isNotEmpty()) {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = detailLine,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            profileError?.let { message ->
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "读取失败：$message",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        // ------------------------------------------------ 目标
        AppCard(
            modifier = Modifier.fillMaxWidth(),
            onClick = onOpenGoals,
            innerPadding = 16.dp,
        ) {
            Text(
                text = "我的画像",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = portraitLine ?: "还没填写",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = "修改",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            signatureLine?.let { line ->
                Spacer(Modifier.height(8.dp))
                Text(
                    text = line,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(24.dp))

        OutlinedButton(
            onClick = { logout() },
            enabled = !loggingOut,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(if (loggingOut) "正在退出…" else "退出登录")
        }

        Spacer(Modifier.height(16.dp))
    }

    if (showEditPublicProfile) {
        PublicProfileEditDialog(
            initial = publicProfile,
            onDismiss = { showEditPublicProfile = false },
            onSaved = { saved ->
                publicProfile = saved
                showEditPublicProfile = false
            },
        )
    }
}
