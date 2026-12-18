package com.autonomousml.engine.ui.theme

import androidx.compose.ui.graphics.Color

/** Semantic colors for the AutonomousML editorial interface. */
object Palette {
    val Background = Color(0xFFF5F5F3)
    val Surface = Color(0xFFFAFAF8)
    val Ink = Color(0xFF171717)
    val SecondaryInk = Color(0xFF626262)
    val Muted = Color(0xFF626262)
    val Decorative = Color(0xFFA3A3A3)
    val Border = Color(0xFFDFDFDF)
    val Primary = Color(0xFF171717)
    val OnPrimary = Color(0xFFFFFFFF)
    val Success = Color(0xFF39704E)
    val Warning = Color(0xFF986D36)
    val Error = Color(0xFFAC4040)
    val Cancelled = Color(0xFF858585)

    // Compatibility aliases used by existing presentation code.
    val Green = Success
    val DeepGreen = Primary
}
