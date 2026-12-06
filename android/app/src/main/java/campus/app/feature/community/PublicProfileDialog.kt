package campus.app.feature.community

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.model.AvatarPresets
import campus.app.core.model.CommunityTextRules
import campus.app.core.model.PublicProfile
import campus.app.core.network.ApiResult
import campus.app.core.ui.describe
import kotlinx.coroutines.launch

/**
 * 编辑公开昵称与内置预设头像（接 GET / PATCH /v2/me/public-profile）。
 * 留空昵称恢复默认“校园同学”，绝不暴露邮箱。
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PublicProfileEditDialog(
    initial: PublicProfile?,
    onDismiss: () -> Unit,
    onSaved: (PublicProfile) -> Unit,
) {
    val container = LocalAppContainer.current
    val scope = rememberCoroutineScope()

    var nicknameInput by remember { mutableStateOf(initial?.nickname.orEmpty()) }
    var selectedAvatar by remember { mutableStateOf(initial?.avatarKey) }
    var availableKeys by remember {
        mutableStateOf(initial?.availableAvatarKeys ?: AvatarPresets.all.map { it.key })
    }
    var loading by remember { mutableStateOf(initial == null) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(container) {
        when (val res = container.community.publicProfile()) {
            is ApiResult.Success -> {
                if (initial == null) {
                    nicknameInput = res.value.nickname.orEmpty()
                    selectedAvatar = res.value.avatarKey
                }
                availableKeys = res.value.availableAvatarKeys
            }
            is ApiResult.Failure -> {
                if (initial == null) error = res.error.describe()
            }
        }
        loading = false
    }

    val validation = CommunityTextRules.validateLength(
        nicknameInput,
        min = 0,
        max = CommunityTextRules.NICKNAME_MAX,
    )

    AlertDialog(
        onDismissRequest = { if (!saving) onDismiss() },
        title = { Text("编辑公开昵称与头像") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    UserAvatar(
                        avatarKey = selectedAvatar,
                        nickname = validation.cleaned.ifEmpty { "校园同学" },
                        size = 52.dp,
                    )
                    Column {
                        Text(
                            text = validation.cleaned.ifEmpty { "校园同学" },
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            text = "在社区发帖、评论和个人主页展示",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }

                OutlinedTextField(
                    value = nicknameInput,
                    onValueChange = {
                        nicknameInput = it
                        error = null
                    },
                    label = { Text("公开昵称（留空显示“校园同学”）") },
                    singleLine = true,
                    enabled = !loading && !saving,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    text = "${validation.codePoints} / ${CommunityTextRules.NICKNAME_MAX} 字符",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (!validation.valid) {
                        MaterialTheme.colorScheme.error
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )

                Text(
                    text = "选择校园风预设头像",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )

                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    // 默认头像（按昵称首字生成）
                    val defaultSelected = selectedAvatar == null
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(10.dp))
                            .border(
                                BorderStroke(
                                    width = if (defaultSelected) 2.dp else 1.dp,
                                    color = if (defaultSelected) {
                                        MaterialTheme.colorScheme.primary
                                    } else {
                                        MaterialTheme.colorScheme.outlineVariant
                                    },
                                ),
                                shape = RoundedCornerShape(10.dp),
                            )
                            .clickable(enabled = !saving) { selectedAvatar = null }
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                    ) {
                        Text(
                            text = "默认首字",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (defaultSelected) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        )
                    }

                    availableKeys.forEach { key ->
                        val preset = AvatarPresets.find(key)
                        val isSelected = selectedAvatar == key
                        Column(
                            modifier = Modifier
                                .clip(RoundedCornerShape(10.dp))
                                .border(
                                    BorderStroke(
                                        width = if (isSelected) 2.dp else 1.dp,
                                        color = if (isSelected) {
                                            MaterialTheme.colorScheme.primary
                                        } else {
                                            MaterialTheme.colorScheme.outlineVariant
                                        },
                                    ),
                                    shape = RoundedCornerShape(10.dp),
                                )
                                .clickable(enabled = !saving) { selectedAvatar = key }
                                .padding(horizontal = 8.dp, vertical = 6.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(30.dp)
                                    .clip(CircleShape)
                                    .background(
                                        preset?.let { Color(it.bgHex) }
                                            ?: MaterialTheme.colorScheme.primaryContainer,
                                    ),
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(
                                    text = preset?.badgeText ?: key.takeLast(2),
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = FontWeight.Bold,
                                    color = preset?.let { Color(it.fgHex) }
                                        ?: MaterialTheme.colorScheme.onPrimaryContainer,
                                )
                            }
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = preset?.label ?: key,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }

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
                onClick = {
                    if (saving || !validation.valid) return@Button
                    saving = true
                    error = null
                    scope.launch {
                        val normalizedNick = validation.cleaned.ifEmpty { null }
                        when (
                            val res = container.community.updatePublicProfile(
                                nickname = normalizedNick,
                                nicknameSpecified = true,
                                avatarKey = selectedAvatar,
                                avatarKeySpecified = true,
                            )
                        ) {
                            is ApiResult.Success -> onSaved(res.value)
                            is ApiResult.Failure -> error = res.error.describe()
                        }
                        saving = false
                    }
                },
                enabled = !loading && !saving && validation.valid,
            ) {
                Text(if (saving) "保存中…" else "保存")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !saving) {
                Text("取消")
            }
        },
    )
}
