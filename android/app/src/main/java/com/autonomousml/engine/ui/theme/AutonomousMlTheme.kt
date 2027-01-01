package com.autonomousml.engine.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.unit.dp
import com.autonomousml.engine.R

private val Editorial = FontFamily(
    Font(R.font.cormorant_garamond, FontWeight.Normal),
    Font(R.font.cormorant_garamond, FontWeight.Medium),
    Font(R.font.cormorant_garamond, FontWeight.SemiBold),
)
private val Sans = FontFamily(
    Font(R.font.inter, FontWeight.Normal),
    Font(R.font.inter, FontWeight.Medium),
    Font(R.font.inter, FontWeight.SemiBold),
    Font(R.font.inter, FontWeight.Bold),
)
private val Technical = FontFamily(
    Font(R.font.ibm_plex_mono, FontWeight.Normal),
    Font(R.font.ibm_plex_mono, FontWeight.Medium),
)

private val AppTypography = Typography(
    displayLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 42.sp, lineHeight = 48.sp, color = Palette.Ink, letterSpacing = (-1.2).sp),
    displayMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 36.sp, lineHeight = 42.sp, color = Palette.Ink, letterSpacing = (-1.1).sp),
    displaySmall = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 30.sp, lineHeight = 36.sp, color = Palette.Ink, letterSpacing = (-0.8).sp),
    headlineLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 28.sp, lineHeight = 34.sp, color = Palette.Ink, letterSpacing = (-0.7).sp),
    headlineMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 24.sp, lineHeight = 30.sp, color = Palette.Ink, letterSpacing = (-0.5).sp),
    headlineSmall = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 20.sp, lineHeight = 26.sp, color = Palette.Ink, letterSpacing = (-0.3).sp),
    titleLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 19.sp, lineHeight = 25.sp, color = Palette.Ink),
    titleMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Medium, fontSize = 16.sp, lineHeight = 22.sp, color = Palette.Ink),
    titleSmall = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Medium, fontSize = 14.sp, lineHeight = 20.sp, color = Palette.Ink),
    bodyLarge = TextStyle(fontFamily = Sans, fontSize = 16.sp, lineHeight = 24.sp, color = Palette.Ink),
    bodyMedium = TextStyle(fontFamily = Sans, fontSize = 14.sp, lineHeight = 21.sp, color = Palette.Ink),
    bodySmall = TextStyle(fontFamily = Sans, fontSize = 12.sp, lineHeight = 17.sp, color = Palette.SecondaryInk),
    labelLarge = TextStyle(fontFamily = Technical, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 18.sp, letterSpacing = 0.3.sp, color = Palette.Ink),
    labelMedium = TextStyle(fontFamily = Technical, fontSize = 12.sp, lineHeight = 17.sp, letterSpacing = 0.25.sp, color = Palette.SecondaryInk),
    labelSmall = TextStyle(fontFamily = Technical, fontSize = 11.sp, lineHeight = 16.sp, letterSpacing = 0.25.sp, color = Palette.SecondaryInk),
)

private val DarkColors = darkColorScheme(
    primary = Palette.Primary,
    onPrimary = Palette.OnPrimary,
    secondary = Palette.Success,
    background = Palette.Background,
    surface = Palette.Surface,
    onBackground = Palette.Ink,
    onSurface = Palette.Ink,
    outline = Palette.Border,
    error = Palette.Error,
    surfaceVariant = Palette.SurfaceRaised,
    onSurfaceVariant = Palette.SecondaryInk,
    primaryContainer = Color(0xFF251B3D),
    onPrimaryContainer = Color(0xFFE6DEFF),
)

@Composable
fun AutonomousMlTheme(content: @Composable () -> Unit) {
    val workspaceShapes = Shapes(
        extraSmall = RoundedCornerShape(4.dp), small = RoundedCornerShape(6.dp),
        medium = RoundedCornerShape(8.dp), large = RoundedCornerShape(10.dp), extraLarge = RoundedCornerShape(12.dp),
    )
    MaterialTheme(colorScheme = DarkColors, typography = AppTypography, shapes = workspaceShapes, content = content)
}
