package com.autonomousml.engine.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable

private val LightColors = lightColorScheme(
    primary = Palette.DeepGreen,
    onPrimary = Palette.Surface,
    secondary = Palette.Green,
    background = Palette.Background,
    surface = Palette.Surface,
    onBackground = Palette.Ink,
    onSurface = Palette.Ink,
    error = Palette.Error,
)

@Composable
fun AutonomousMlTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = LightColors, content = content)
}
