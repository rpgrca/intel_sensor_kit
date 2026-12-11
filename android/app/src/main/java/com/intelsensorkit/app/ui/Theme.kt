package com.intelsensorkit.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val LightColors = lightColorScheme(
    primary = Color(0xFF1F6FEB),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFDCE9FF),
    onPrimaryContainer = Color(0xFF10233D),
    secondary = Color(0xFFE67E22),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFFFE8D4),
    onSecondaryContainer = Color(0xFF3D2410),
    background = Color(0xFFF4F7FA),
    onBackground = Color(0xFF1F2A36),
    surface = Color.White,
    onSurface = Color(0xFF1F2A36),
    surfaceVariant = Color(0xFFE7EDF4),
    onSurfaceVariant = Color(0xFF4B5B6B),
    error = Color(0xFFB3261E),
    onError = Color.White,
)

@Composable
fun IntelSensorKitTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = LightColors,
        typography = Typography(),
        content = content,
    )
}
