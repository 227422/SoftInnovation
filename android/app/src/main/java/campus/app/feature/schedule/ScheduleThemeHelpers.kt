package campus.app.feature.schedule

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import campus.app.core.model.FlameLevel
import campus.app.core.model.ScheduleCategory
import campus.app.ui.theme.LocalZhiYaoColors

@Composable
fun ScheduleCategory.accentColor(): Color {
    val semantic = LocalZhiYaoColors.current
    return when (this) {
        ScheduleCategory.BENEFIT -> semantic.scheduleBenefit
        ScheduleCategory.PROFESSIONAL -> semantic.scheduleProfessional
        ScheduleCategory.BROAD -> semantic.scheduleBroad
    }
}

@Composable
fun FlameLevel.accentColor(): Color {
    val semantic = LocalZhiYaoColors.current
    return when (this) {
        FlameLevel.INTENSE -> semantic.flameIntense
        FlameLevel.MEDIUM -> semantic.flameMedium
        FlameLevel.MILD -> semantic.flameMild
        FlameLevel.NONE -> MaterialTheme.colorScheme.onSurfaceVariant
    }
}

/**
 * 卡片左侧分类色条：单分类纯色，双分类上下无缝拼接，
 * 在不增加额外文字标签的前提下直觉表达多属性竞赛。
 */
@Composable
fun CategoryStrip(
    categories: List<ScheduleCategory>,
    modifier: Modifier = Modifier,
    width: Dp = 3.5.dp,
) {
    val colors = categories.ifEmpty { listOf(ScheduleCategory.PROFESSIONAL) }.map { it.accentColor() }
    Column(
        modifier = modifier
            .width(width)
            .clip(RoundedCornerShape(99.dp)),
    ) {
        colors.forEach { color ->
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .background(color),
            )
        }
    }
}

/**
 * 三档实时火焰矢量指示器：
 * - INTENSE（≤7天）：深红主焰 + 亮橙内芯，轻微摇曳缩放；
 * - MEDIUM（8–21天）：橙红主焰 + 柔和呼吸感；
 * - MILD（已抓取/进行中）：稳定琥珀微焰；
 * - NONE（往届参考）：不渲染。
 */
@Composable
fun FlameIndicator(
    level: FlameLevel,
    modifier: Modifier = Modifier,
    size: Dp = 15.dp,
) {
    if (level == FlameLevel.NONE) return
    val outerColor = level.accentColor()
    val innerColor = when (level) {
        FlameLevel.INTENSE -> Color(0xFFFDE047)
        FlameLevel.MEDIUM -> Color(0xFFFEF08A)
        FlameLevel.MILD -> Color(0xFFFEF3C7)
        FlameLevel.NONE -> Color.Transparent
    }

    val scaleFactor = if (level == FlameLevel.INTENSE || level == FlameLevel.MEDIUM) {
        val transition = rememberInfiniteTransition(label = "flame_${level.wire}")
        val animated by transition.animateFloat(
            initialValue = if (level == FlameLevel.INTENSE) 0.92f else 0.95f,
            targetValue = if (level == FlameLevel.INTENSE) 1.09f else 1.04f,
            animationSpec = infiniteRepeatable(
                animation = tween(
                    durationMillis = if (level == FlameLevel.INTENSE) 760 else 1250,
                    easing = FastOutSlowInEasing,
                ),
                repeatMode = RepeatMode.Reverse,
            ),
            label = "flame_scale",
        )
        animated
    } else {
        1f
    }

    Canvas(modifier = modifier.size(size)) {
        val w = this.size.width
        val h = this.size.height
        scale(scaleX = scaleFactor, scaleY = scaleFactor) {
            val outer = Path().apply {
                moveTo(w * 0.50f, h * 0.06f)
                cubicTo(w * 0.72f, h * 0.28f, w * 0.88f, h * 0.48f, w * 0.82f, h * 0.72f)
                cubicTo(w * 0.77f, h * 0.88f, w * 0.64f, h * 0.96f, w * 0.50f, h * 0.96f)
                cubicTo(w * 0.34f, h * 0.96f, w * 0.21f, h * 0.87f, w * 0.17f, h * 0.71f)
                cubicTo(w * 0.12f, h * 0.50f, w * 0.26f, h * 0.34f, w * 0.33f, h * 0.24f)
                cubicTo(w * 0.34f, h * 0.36f, w * 0.40f, h * 0.36f, w * 0.42f, h * 0.26f)
                cubicTo(w * 0.44f, h * 0.17f, w * 0.47f, h * 0.11f, w * 0.50f, h * 0.06f)
                close()
            }
            drawPath(outer, color = outerColor)

            if (level != FlameLevel.MILD) {
                val inner = Path().apply {
                    moveTo(w * 0.50f, h * 0.44f)
                    cubicTo(w * 0.64f, h * 0.58f, w * 0.68f, h * 0.74f, w * 0.62f, h * 0.84f)
                    cubicTo(w * 0.58f, h * 0.90f, w * 0.54f, h * 0.92f, w * 0.50f, h * 0.92f)
                    cubicTo(w * 0.43f, h * 0.92f, w * 0.37f, h * 0.86f, w * 0.36f, h * 0.76f)
                    cubicTo(w * 0.35f, h * 0.64f, w * 0.42f, h * 0.54f, w * 0.50f, h * 0.44f)
                    close()
                }
                drawPath(inner, color = innerColor)
            }
        }
    }
}
