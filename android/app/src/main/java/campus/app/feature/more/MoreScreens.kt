package campus.app.feature.more

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import campus.app.core.LocalAppContainer
import campus.app.core.data.PageResult
import campus.app.core.model.Category
import campus.app.core.ui.describe
import campus.app.feature.common.LoadingBox
import campus.app.feature.common.MessageBox
import campus.app.feature.common.NoticeListContent

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MoreCategoriesScreen(onBack: () -> Unit, onOpenNotice: (String) -> Unit) {
    val container = LocalAppContainer.current
    var category by rememberSaveable { mutableStateOf(Category.COMPETITION) }
    var reload by remember { mutableIntStateOf(0) }
    var result by remember(category, reload) { mutableStateOf<PageResult?>(null) }
    LaunchedEffect(container, category, reload) {
        result = container.notice.feed(category)
    }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("分类浏览") },
            navigationIcon = { TextButton(onClick = onBack) { Text("返回") } },
        )
    }) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                contentPadding = PaddingValues(horizontal = 12.dp),
            ) {
                items(Category.tabs, key = { it.wire }) { tab ->
                    FilterChip(
                        selected = tab == category,
                        onClick = { category = tab },
                        label = { Text(tab.label) },
                    )
                }
            }
            when (val page = result) {
                null -> LoadingBox()
                is PageResult.Fresh -> NoticeListContent(page.page.items, false, null, onOpenNotice) { reload++ }
                is PageResult.Cached -> NoticeListContent(page.page.items, true, page.cachedAt, onOpenNotice) { reload++ }
                is PageResult.Failed -> MessageBox(
                    title = page.error.describe(), actionText = "重试", onAction = { reload++ },
                )
            }
        }
    }
}
