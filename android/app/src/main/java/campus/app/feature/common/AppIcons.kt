package campus.app.feature.common

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** 轻量矢量小图标：零额外依赖，适配浅色/深色主题。 */

@Composable
fun StarIcon(
    filled: Boolean,
    tint: Color,
    size: Dp = 18.dp,
    modifier: Modifier = Modifier,
) {
    Canvas(modifier = modifier.size(size)) {
        val cx = this.size.width / 2f
        val cy = this.size.height / 2f
        val outer = this.size.minDimension * 0.44f
        val inner = outer * 0.44f
        val path = Path()
        for (i in 0 until 10) {
            val angle = -PI / 2.0 + i * PI / 5.0
            val r = if (i % 2 == 0) outer else inner
            val x = cx + (r * cos(angle)).toFloat()
            val y = cy + (r * sin(angle)).toFloat()
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        path.close()
        if (filled) {
            drawPath(path, color = tint, style = Fill)
        } else {
            drawPath(
                path,
                color = tint,
                style = Stroke(width = this.size.minDimension * 0.1f, join = StrokeJoin.Round),
            )
        }
    }
}

@Composable
fun BellTabIcon(tint: Color, size: Dp = 20.dp) {
    Canvas(modifier = Modifier.size(size)) {
        val stroke = Stroke(width = this.size.minDimension * 0.09f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val w = this.size.width
        val h = this.size.height
        val bell = Path().apply {
            moveTo(w * 0.24f, h * 0.72f)
            lineTo(w * 0.76f, h * 0.72f)
            lineTo(w * 0.70f, h * 0.54f)
            cubicTo(w * 0.70f, h * 0.28f, w * 0.62f, h * 0.18f, w * 0.50f, h * 0.18f)
            cubicTo(w * 0.38f, h * 0.18f, w * 0.30f, h * 0.28f, w * 0.30f, h * 0.54f)
            close()
        }
        drawPath(bell, color = tint, style = stroke)
        drawLine(tint, Offset(w * 0.42f, h * 0.84f), Offset(w * 0.58f, h * 0.84f), strokeWidth = stroke.width, cap = StrokeCap.Round)
    }
}

@Composable
fun ChatTabIcon(tint: Color, size: Dp = 20.dp) {
    Canvas(modifier = Modifier.size(size)) {
        val stroke = Stroke(width = this.size.minDimension * 0.09f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val w = this.size.width
        val h = this.size.height
        val bubble = Path().apply {
            moveTo(w * 0.18f, h * 0.22f)
            lineTo(w * 0.82f, h * 0.22f)
            lineTo(w * 0.82f, h * 0.68f)
            lineTo(w * 0.42f, h * 0.68f)
            lineTo(w * 0.22f, h * 0.84f)
            lineTo(w * 0.22f, h * 0.68f)
            lineTo(w * 0.18f, h * 0.68f)
            close()
        }
        drawPath(bubble, color = tint, style = stroke)
    }
}

@Composable
fun CalendarTabIcon(tint: Color, size: Dp = 20.dp) {
    Canvas(modifier = Modifier.size(size)) {
        val strokeW = this.size.minDimension * 0.09f
        val stroke = Stroke(width = strokeW, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val w = this.size.width
        val h = this.size.height
        drawRoundRect(
            color = tint,
            topLeft = Offset(w * 0.16f, h * 0.24f),
            size = Size(w * 0.68f, h * 0.60f),
            cornerRadius = CornerRadius(w * 0.10f, w * 0.10f),
            style = stroke,
        )
        drawLine(tint, Offset(w * 0.16f, h * 0.42f), Offset(w * 0.84f, h * 0.42f), strokeWidth = strokeW)
        drawLine(tint, Offset(w * 0.34f, h * 0.14f), Offset(w * 0.34f, h * 0.30f), strokeWidth = strokeW, cap = StrokeCap.Round)
        drawLine(tint, Offset(w * 0.66f, h * 0.14f), Offset(w * 0.66f, h * 0.30f), strokeWidth = strokeW, cap = StrokeCap.Round)
    }
}

@Composable
fun PersonTabIcon(tint: Color, size: Dp = 20.dp) {
    Canvas(modifier = Modifier.size(size)) {
        val strokeW = this.size.minDimension * 0.09f
        val stroke = Stroke(width = strokeW, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val w = this.size.width
        val h = this.size.height
        drawCircle(color = tint, radius = w * 0.16f, center = Offset(w * 0.50f, h * 0.32f), style = stroke)
        val body = Path().apply {
            moveTo(w * 0.20f, h * 0.82f)
            cubicTo(w * 0.20f, h * 0.60f, w * 0.80f, h * 0.60f, w * 0.80f, h * 0.82f)
        }
        drawPath(body, color = tint, style = stroke)
    }
}
