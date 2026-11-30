package campus.app.feature.questionnaire

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import campus.app.core.LocalAppContainer
import campus.app.core.model.QuestionnaireCatalog
import campus.app.core.network.ApiResult
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox

/** 题库里给创作者留的占位文字：读起来不像给学生的正文，所以用次要颜色显示。 */
private const val CREATOR_PLACEHOLDER = "由创作者自行输入"

/**
 * 问卷前的介绍页：给大一新生解释名词。
 *
 * 正文取自题库 `intro.preamble`，暂时是占位；内容定了改题库即可，不用改代码。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun IntroScreen(onStart: () -> Unit) {
    val container = LocalAppContainer.current
    var catalog by remember { mutableStateOf<QuestionnaireCatalog?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var reloadKey by remember { mutableIntStateOf(0) }

    LaunchedEffect(container, reloadKey) {
        loading = true
        error = null
        when (val result = container.profile.questionnaireCatalog()) {
            is ApiResult.Success -> catalog = result.value
            is ApiResult.Failure -> error = result.error.describe()
        }
        loading = false
    }

    Scaffold(topBar = { TopAppBar(title = { Text("写在前面") }) }) { padding ->
        Box(modifier = Modifier.padding(padding).fillMaxSize()) {
            val loaded = catalog
            when {
                loading -> LoadingBox("正在加载…")

                loaded == null -> RetryCard(
                    message = "介绍页没能加载出来：${error.orEmpty()}",
                    onRetry = { reloadKey += 1 },
                )

                else -> Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 20.dp, vertical = 16.dp),
                ) {
                    // 顶栏已经是「写在前面」，正文不再重复一遍标题。
                    Text(
                        text = loaded.preamble.ifBlank { "这一段会放给新生的名词解释，内容正在整理。" },
                        style = MaterialTheme.typography.bodyLarge,
                        lineHeight = 30.sp,
                        color = if (loaded.preamble == CREATOR_PLACEHOLDER) {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        } else {
                            MaterialTheme.colorScheme.onSurface
                        },
                    )
                    Spacer(Modifier.height(28.dp))
                    Button(onClick = onStart, modifier = Modifier.fillMaxWidth()) {
                        Text("开始刻画")
                    }
                    Spacer(Modifier.height(16.dp))
                }
            }
        }
    }
}

/** 加载失败时不给表单，避免带着未知版本往下填。 */
@Composable
internal fun RetryCard(message: String, onRetry: () -> Unit) {
    Column(modifier = Modifier.fillMaxSize().padding(20.dp)) {
        OutlinedCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = message,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                )
                Spacer(Modifier.height(8.dp))
                TextButton(onClick = onRetry) { Text("重试") }
            }
        }
    }
}
