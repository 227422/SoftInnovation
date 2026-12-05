package campus.app.feature.questionnaire

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.model.QuestionnaireCatalog
import campus.app.core.model.QuestionnaireDraft
import campus.app.core.model.QuestionnaireQuestion
import campus.app.core.model.QuestionnaireSave
import campus.app.core.model.SignatureRules
import campus.app.core.model.SignatureValidation
import campus.app.core.network.ApiError
import campus.app.core.network.ApiResult
import campus.app.core.session.SessionState
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox
import kotlinx.coroutines.launch

/**
 * 个人画像问卷：四屏，每屏一个问题组，全部可跳过。
 *
 * 规则与边界：
 * - 签名按后端同款 25 个 Unicode White_Space 去首尾空白，按 Unicode 码点限长 60，纯空白转 null；
 * - 输入时不截断代理对，超限时提示并禁止提交；
 * - 保存返回 422 profile_incomplete 时按账号保留当前草稿并引导去完善学籍，保存学籍后自动返回继续提交。
 */
private val STEPS: List<Pair<String, List<String>>> = listOf(
    "先认识一下你" to listOf("q1", "q3"),
    "你想收到哪些通知" to listOf("q2"),
    "竞赛、科研和升学就业" to listOf("q4", "q5", "q6"),
    "校园话题与签名" to listOf("q7"),
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun QuestionnaireScreen(
    onboarding: Boolean,
    onDone: () -> Unit,
    onBack: () -> Unit,
    onFixProfile: () -> Unit = {},
) {
    val container = LocalAppContainer.current
    val sessionState by container.session.state.collectAsState()
    val activeUserId = (sessionState as? SessionState.LoggedIn)?.session?.userId
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }

    var catalog by remember { mutableStateOf<QuestionnaireCatalog?>(null) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var reloadKey by remember { mutableIntStateOf(0) }

    var saving by remember { mutableStateOf(false) }
    var version by rememberSaveable { mutableStateOf(0L) }
    var answers by remember { mutableStateOf<Map<String, List<String>>>(emptyMap()) }
    var signature by rememberSaveable { mutableStateOf("") }
    var initialSignature by rememberSaveable { mutableStateOf("") }
    var step by rememberSaveable { mutableIntStateOf(0) }
    var profileGateTriggered by remember { mutableStateOf(false) }

    fun persistDraft(loadedVersion: Int) {
        container.questionnaireDrafts.save(
            userId = activeUserId ?: container.currentUserId(),
            draft = QuestionnaireDraft(
                questionnaireVersion = loadedVersion,
                version = version,
                answers = answers,
                signature = signature,
                initialSignature = initialSignature,
                step = step,
            ),
        )
    }

    val sessionLoadKey = when (val s = sessionState) {
        SessionState.Loading -> "loading"
        SessionState.LoggedOut -> "logged_out"
        is SessionState.Failed -> "failed:${s.message}"
        is SessionState.LoggedIn -> "logged_in:${s.session.userId}"
    }

    LaunchedEffect(container, sessionLoadKey, reloadKey) {
        // 旋转屏幕后若会话仍在恢复，等恢复结束再按账号读取草稿；
        // 若恢复失败（断网/503），停止转圈并给出重试入口，避免永久卡在加载态。
        when (val s = sessionState) {
            SessionState.Loading -> {
                loading = true
                return@LaunchedEffect
            }

            is SessionState.Failed -> {
                loadError = s.message
                loading = false
                return@LaunchedEffect
            }

            SessionState.LoggedOut -> {
                loading = false
                return@LaunchedEffect
            }

            is SessionState.LoggedIn -> Unit
        }
        loading = true
        loadError = null
        profileGateTriggered = false
        val questions = container.profile.questionnaireCatalog()
        if (questions is ApiResult.Failure) {
            loadError = "问卷没能加载出来：${questions.error.describe()}"
            loading = false
            return@LaunchedEffect
        }
        val loadedCatalog = (questions as ApiResult.Success).value
        val existingDraft = container.questionnaireDrafts.get(activeUserId ?: container.currentUserId())
        if (existingDraft != null && existingDraft.questionnaireVersion == loadedCatalog.version) {
            // 从完善学籍页返回（含期间旋转屏幕重建）：直接恢复持久化草稿、步骤与版本。
            catalog = loadedCatalog
            answers = existingDraft.answers
            signature = existingDraft.signature
            initialSignature = existingDraft.initialSignature
            version = existingDraft.version
            step = existingDraft.step.coerceIn(0, STEPS.lastIndex)
            loading = false
            return@LaunchedEffect
        }
        val saved = container.profile.questionnaire()
        if (saved is ApiResult.Failure) {
            loadError = "读取已保存的答案失败：${saved.error.describe()}"
            loading = false
            return@LaunchedEffect
        }
        catalog = loadedCatalog
        val value = (saved as ApiResult.Success).value
        answers = value.answers
        signature = value.signature.orEmpty()
        initialSignature = signature
        version = value.version
        loading = false
    }

    fun toggle(loaded: QuestionnaireCatalog, question: QuestionnaireQuestion, optionId: String) {
        val current = answers[question.id].orEmpty()
        val next = when {
            optionId in current -> current - optionId
            question.single -> listOf(optionId)
            optionId in question.exclusive -> listOf(optionId)
            else -> current.filterNot { it in question.exclusive } + optionId
        }
        answers = answers + (question.id to next)
        persistDraft(loaded.version)
    }

    fun submit(loaded: QuestionnaireCatalog) {
        if (saving) return
        val sigValidation = SignatureRules.validate(signature, loaded.signatureMaxLength)
        if (!sigValidation.valid) {
            scope.launch {
                snackbar.showSnackbar(
                    message = "签名最多 ${sigValidation.maxCodePoints} 个字符（当前 ${sigValidation.codePoints} 个），请精简后再保存",
                    duration = SnackbarDuration.Short,
                )
            }
            return
        }
        val initialNormalized = SignatureRules.normalizeOrNull(initialSignature)
        val signatureSpecified = sigValidation.normalized != initialNormalized
        persistDraft(loaded.version)
        scope.launch {
            saving = true
            profileGateTriggered = false
            val save = QuestionnaireSave(
                questionnaireVersion = loaded.version,
                answers = loaded.questions.associate { it.id to answers[it.id].orEmpty() },
                signature = sigValidation.normalized,
                signatureSpecified = signatureSpecified,
                expectedVersion = version,
            )
            when (val result = container.profile.saveQuestionnaire(save, container.profile.newIdempotencyKey())) {
                is ApiResult.Success -> {
                    saving = false
                    container.questionnaireDrafts.clearFor(activeUserId ?: container.currentUserId())
                    onDone()
                }

                is ApiResult.Failure -> {
                    saving = false
                    if (result.error == ApiError.ProfileIncomplete) {
                        profileGateTriggered = true
                        persistDraft(loaded.version)
                        snackbar.showSnackbar(
                            message = "请先完善学籍四项资料，当前问卷草稿已为你保留",
                            duration = SnackbarDuration.Long,
                        )
                    } else {
                        snackbar.showSnackbar(
                            message = "保存失败：${result.error.describe()}",
                            duration = SnackbarDuration.Long,
                        )
                    }
                }
            }
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text("个人画像") },
                navigationIcon = {
                    if (step > 0) {
                        TextButton(
                            onClick = {
                                step -= 1
                                catalog?.let { persistDraft(it.version) }
                            },
                        ) { Text("上一步") }
                    } else if (!onboarding) {
                        TextButton(onClick = onBack) { Text("返回") }
                    }
                },
            )
        },
    ) { padding ->
        Box(modifier = Modifier.padding(padding).fillMaxSize()) {
            val loaded = catalog
            when {
                loading -> LoadingBox("正在读取…")

                loaded == null -> RetryCenter(
                    message = loadError ?: "问卷没能加载出来",
                    onRetry = {
                        if (sessionState is SessionState.Failed) {
                            scope.launch {
                                loading = true
                                loadError = null
                                container.session.restore()
                                val after = container.session.state.value
                                if (after is SessionState.Failed) {
                                    loadError = after.message
                                    loading = false
                                }
                            }
                        } else {
                            reloadKey += 1
                        }
                    },
                )

                else -> {
                    val stepQuestions = STEPS[step].second.mapNotNull { loaded.question(it) }
                    val last = step == STEPS.lastIndex
                    val sigValidation = SignatureRules.validate(signature, loaded.signatureMaxLength)
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState())
                            .padding(horizontal = 16.dp, vertical = 12.dp),
                    ) {
                        if (profileGateTriggered) {
                            ProfileGateCard(
                                onGoFix = {
                                    persistDraft(loaded.version)
                                    onFixProfile()
                                },
                            )
                            Spacer(Modifier.height(14.dp))
                        }

                        Text(
                            text = "第 ${step + 1} / ${STEPS.size} 步",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = STEPS[step].first,
                            style = MaterialTheme.typography.headlineSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.height(8.dp))

                        if (step == 0 && loaded.instructions.isNotBlank()) {
                            Text(
                                text = loaded.instructions,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Spacer(Modifier.height(14.dp))
                        }

                        stepQuestions.forEach { question ->
                            QuestionBlock(
                                question = question,
                                selected = answers[question.id].orEmpty(),
                                enabled = !saving,
                                onToggle = { toggle(loaded, question, it) },
                            )
                            Spacer(Modifier.height(18.dp))
                        }

                        if (last) {
                            SignatureBlock(
                                title = loaded.signatureText,
                                hint = loaded.signatureHint,
                                example = loaded.signatureExample,
                                value = signature,
                                validation = sigValidation,
                                enabled = !saving,
                                onChange = { next ->
                                    signature = next
                                    persistDraft(loaded.version)
                                },
                            )
                            Spacer(Modifier.height(20.dp))
                        }

                        Button(
                            onClick = {
                                if (last) {
                                    submit(loaded)
                                } else {
                                    step += 1
                                    persistDraft(loaded.version)
                                }
                            },
                            enabled = !saving && (!last || sigValidation.valid),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            if (saving) {
                                CircularProgressIndicator(
                                    modifier = Modifier.height(18.dp),
                                    strokeWidth = 2.dp,
                                    color = MaterialTheme.colorScheme.onPrimary,
                                )
                                Spacer(Modifier.height(8.dp))
                                Text("保存中…")
                            } else {
                                Text(if (last) "完成" else "下一步")
                            }
                        }

                        if (step == 0) {
                            TextButton(onClick = onDone, enabled = !saving, modifier = Modifier.fillMaxWidth()) {
                                Text("先跳过，以后再说")
                            }
                        }

                        Spacer(Modifier.height(16.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun ProfileGateCard(onGoFix: () -> Unit) {
    OutlinedCard(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.6f)),
        colors = CardDefaults.outlinedCardColors(
            containerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.35f),
        ),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(14.dp)) {
            Text(
                text = "保存问卷前需先完善学籍资料",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = "补全学校、学院、专业和年级后会自动返回此处，你当前填写的答案和签名均已保留。",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(10.dp))
            Button(onClick = onGoFix) {
                Text("去完善学籍资料")
            }
        }
    }
}

@Composable
private fun QuestionBlock(
    question: QuestionnaireQuestion,
    selected: List<String>,
    enabled: Boolean,
    onToggle: (String) -> Unit,
) {
    Text(
        text = question.text,
        style = MaterialTheme.typography.titleMedium,
        fontWeight = FontWeight.Medium,
    )
    question.hint?.takeIf { it.isNotBlank() }?.let {
        Spacer(Modifier.height(2.dp))
        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Spacer(Modifier.height(8.dp))
    question.options.forEach { option ->
        val isSelected = option.id in selected
        OutlinedCard(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 3.dp)
                .clickable(enabled = enabled) { onToggle(option.id) },
            colors = CardDefaults.outlinedCardColors(
                containerColor = if (isSelected) {
                    MaterialTheme.colorScheme.primaryContainer
                } else {
                    MaterialTheme.colorScheme.surface
                },
            ),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.Top,
            ) {
                option.label?.takeIf { it.isNotBlank() }?.let { label ->
                    OptionLabel(label, isSelected)
                    Spacer(Modifier.width(8.dp))
                }
                Text(
                    text = option.text,
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (isSelected) {
                        MaterialTheme.colorScheme.onPrimaryContainer
                    } else {
                        MaterialTheme.colorScheme.onSurface
                    },
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}

/** 选项前的大标签：三五个字，扫一眼就知道这一项是什么方向。 */
@Composable
private fun OptionLabel(label: String, selected: Boolean) {
    Box(
        modifier = Modifier
            .background(
                color = if (selected) {
                    MaterialTheme.colorScheme.surface
                } else {
                    MaterialTheme.colorScheme.primaryContainer
                },
                shape = RoundedCornerShape(6.dp),
            )
            .padding(horizontal = 7.dp, vertical = 3.dp),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.SemiBold,
            color = if (selected) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.onPrimaryContainer
            },
            maxLines = 1,
        )
    }
}

@Composable
private fun SignatureBlock(
    title: String,
    hint: String?,
    example: String?,
    value: String,
    validation: SignatureValidation,
    enabled: Boolean,
    onChange: (String) -> Unit,
) {
    Text(
        text = title,
        style = MaterialTheme.typography.titleMedium,
        fontWeight = FontWeight.Medium,
    )
    hint?.takeIf { it.isNotBlank() }?.let {
        Spacer(Modifier.height(2.dp))
        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Spacer(Modifier.height(8.dp))
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        enabled = enabled,
        isError = !validation.valid,
        modifier = Modifier.fillMaxWidth(),
        placeholder = { Text(example.orEmpty(), style = MaterialTheme.typography.bodyMedium) },
        supportingText = {
            if (!validation.valid) {
                Text(
                    text = "超出上限（${validation.codePoints} / ${validation.maxCodePoints}），请精简后再保存",
                    color = MaterialTheme.colorScheme.error,
                )
            } else {
                Text("${validation.codePoints} / ${validation.maxCodePoints}（首尾空白不计，留空可清除）")
            }
        },
        minLines = 2,
        maxLines = 3,
    )
}

@Composable
private fun RetryCenter(message: String, onRetry: () -> Unit) {
    Box(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(message, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(12.dp))
            Button(onClick = onRetry) { Text("重试") }
        }
    }
}
