package com.h5.companion.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val H5ColorScheme = lightColorScheme(
    primary = Color(0xFF0B6E4F),
    onPrimary = Color.White,
    secondary = Color(0xFF1B4965),
    onSecondary = Color.White,
    error = Color(0xFFB00020),
    background = Color(0xFFF6F8FA),
    surface = Color.White
)

@Composable
fun H5Theme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = H5ColorScheme,
        content = content
    )
}
