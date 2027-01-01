package com.autonomousml.engine.ui.theme

import androidx.compose.ui.graphics.Color

/** Semantic colors for the AutonomousML editorial interface. */
object Palette {
    val Background = Color(0xFF09090F)
    val Surface = Color(0xFF13131D)
    val SurfaceRaised = Color(0xFF191923)
    val Ink = Color(0xFFF4F4F5)
    val SecondaryInk = Color(0xFFA1A1AA)
    val Muted = Color(0xFF85858F)
    val Decorative = Color(0xFF666672)
    val Border = Color(0xFF282833)
    val Primary = Color(0xFF8B5CF6)
    val OnPrimary = Color(0xFFFFFFFF)
    val Accent = Color(0xFF8B5CF6)
    val AccentSoft = Color(0xFFC4B5FD)
    val Cyan = Color(0xFF22D3EE)
    val Success = Color(0xFF75B88A)
    val Warning = Color(0xFFE0B86D)
    val Error = Color(0xFFE47F86)
    val Cancelled = Color(0xFF85858F)

    // Compatibility aliases used by existing presentation code.
    val Green = Success
    val DeepGreen = Accent
}
