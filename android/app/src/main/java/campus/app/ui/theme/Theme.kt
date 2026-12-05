package campus.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

@Immutable
data class ZhiYaoSemanticColors(
    val starAccent: Color,
    val warningAccent: Color,
    val deadlineUrgent: Color,
)

val LocalZhiYaoColors = staticCompositionLocalOf {
    ZhiYaoSemanticColors(
        starAccent = StarAmberLight,
        warningAccent = StarAmberLight,
        deadlineUrgent = DeadlineRedLight,
    )
}

private val DarkColorScheme = darkColorScheme(
    primary = CampusBlueDarkPrimary,
    onPrimary = CampusBlueDarkOnPrimary,
    primaryContainer = CampusBlueDarkContainer,
    onPrimaryContainer = CampusBlueDarkOnContainer,
    secondary = CampusSlateContainer,
    onSecondary = CampusSlateOnContainer,
    background = CampusDarkBackground,
    onBackground = CampusDarkOnSurface,
    surface = CampusDarkSurface,
    onSurface = CampusDarkOnSurface,
    surfaceVariant = CampusDarkSurfaceVariant,
    onSurfaceVariant = CampusDarkOnSurfaceVariant,
    outline = CampusDarkOutline,
    outlineVariant = CampusDarkOutlineVariant,
)

private val LightColorScheme = lightColorScheme(
    primary = CampusBluePrimary,
    onPrimary = CampusBlueOnPrimary,
    primaryContainer = CampusBlueContainer,
    onPrimaryContainer = CampusBlueOnContainer,
    secondary = CampusSlateSecondary,
    onSecondary = CampusSlateOnSecondary,
    secondaryContainer = CampusSlateContainer,
    onSecondaryContainer = CampusSlateOnContainer,
    background = CampusLightBackground,
    onBackground = CampusLightOnSurface,
    surface = CampusLightSurface,
    onSurface = CampusLightOnSurface,
    surfaceVariant = CampusLightSurfaceVariant,
    onSurfaceVariant = CampusLightOnSurfaceVariant,
    outline = CampusLightOutline,
    outlineVariant = CampusLightOutlineVariant,
)

@Composable
fun ZhiYaoTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    dynamicColor: Boolean = false,
    content: @Composable () -> Unit,
) {
    val colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme
    val semantic = if (darkTheme) {
        ZhiYaoSemanticColors(
            starAccent = StarAmberDark,
            warningAccent = StarAmberDark,
            deadlineUrgent = DeadlineRedDark,
        )
    } else {
        ZhiYaoSemanticColors(
            starAccent = StarAmberLight,
            warningAccent = StarAmberLight,
            deadlineUrgent = DeadlineRedLight,
        )
    }

    CompositionLocalProvider(LocalZhiYaoColors provides semantic) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = Typography,
            content = content,
        )
    }
}
