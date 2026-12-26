package com.orion.android.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.text.selection.TextSelectionColors
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.TextFieldColors
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.boolOr
import com.orion.android.data.model.strOr
import kotlinx.serialization.json.JsonObject

data class ThemePreset(
    val id: String,
    val name: String,
    val description: String,
    val mode: String,
    val bg: String,
    val rail: String,
    val sidebar: String,
    val surface: String,
    val surfaceHover: String,
    val surfaceSelected: String,
    val input: String,
    val border: String,
    val text: String,
    val textSecondary: String,
    val accent: String,
    val accentForeground: String,
)

object OrionThemePresets {
    val all: List<ThemePreset> = listOf(
        ThemePreset(
            "orion-dark", "ORION Default Dark", "Refined dark graphite workspace with ORION emerald accent.",
            "dark", "#0F0F11", "#131315", "#171719", "#202022", "#29292C", "#303033",
            "#262629", "#2A2A2D", "#EDEDED", "#99999F", "#10A37F", "#FFFFFF",
        ),
        ThemePreset(
            "orion-light", "ORION Light", "Crisp daylight palette with soft neutral surfaces.",
            "light", "#FFFFFF", "#F3F4F6", "#F7F7F8", "#EFEFF1", "#E5E7EB", "#E0E2E6",
            "#FFFFFF", "#E2E4E9", "#18181B", "#52525B", "#10A37F", "#FFFFFF",
        ),
        ThemePreset(
            "chatgpt-neutral", "ChatGPT Neutral", "Balanced neutral charcoal layout inspired by desktop productivity suites.",
            "dark", "#212121", "#171717", "#181818", "#2A2A2A", "#323232", "#383838",
            "#2F2F2F", "#343434", "#ECECEC", "#A1A1AA", "#10A37F", "#FFFFFF",
        ),
        ThemePreset(
            "linear", "Linear Precision", "Cool obsidian surfaces with subtle indigo-violet highlights.",
            "dark", "#0B0C10", "#0E1015", "#11131A", "#181B24", "#212531", "#272C3B",
            "#1D212B", "#252936", "#F3F4F6", "#94A3B8", "#5E6AD2", "#FFFFFF",
        ),
        ThemePreset(
            "github-dark", "GitHub Dark", "Deep slate canvas tuned for code reviews and security diffs.",
            "dark", "#0D1117", "#090C10", "#161B22", "#21262D", "#292E36", "#30363D",
            "#161B22", "#30363D", "#E6EDF3", "#8B949E", "#2F81F7", "#FFFFFF",
        ),
        ThemePreset(
            "catppuccin", "Catppuccin Mocha", "Warm pastel dark palette with soothing contrast.",
            "dark", "#1E1E2E", "#11111B", "#181825", "#24273A", "#313244", "#45475A",
            "#292C3C", "#313244", "#CDD6F4", "#A6ADC8", "#A6E3A1", "#11111B",
        ),
        ThemePreset(
            "dracula", "Dracula", "High-contrast dark violet theme for prolonged engineering sessions.",
            "dark", "#282A36", "#1D1E28", "#21222C", "#303341", "#3B3E50", "#44475A",
            "#343746", "#44475A", "#F8F8F2", "#B6B8D6", "#BD93F9", "#1E1F29",
        ),
        ThemePreset(
            "gruvbox", "Gruvbox Dark", "Retro warm earthy dark tones with amber accent.",
            "dark", "#1D2021", "#17191A", "#282828", "#32302F", "#3C3836", "#504945",
            "#282828", "#3C3836", "#EBDBB2", "#BDAE93", "#B8BB26", "#1D2021",
        ),
    )

    fun byId(id: String): ThemePreset = all.firstOrNull { it.id == id } ?: all.first()

    val appearanceDefaults: JsonObject get() = com.orion.android.data.model.SettingsDefaults.appearance()
}

data class OrionPalette(
    val isDark: Boolean,
    val background: Color,
    val drawerBg: Color,
    val cardBg: Color,
    val cardBgElevated: Color,
    val pillBg: Color,
    val pillBorder: Color,
    val divider: Color,
    val accent: Color,
    val accentFg: Color,
    val upgradePillBg: Color,
    val upgradeAccent: Color,
    val avatarTeal: Color,
    val textPrimary: Color,
    val textSecondary: Color,
    val textMuted: Color,
    val critical: Color,
    val high: Color,
    val medium: Color,
    val low: Color,
    val success: Color,
    val dangerBg: Color,
    val dangerBorder: Color,
    val successBg: Color,
    val successBorder: Color,
    val infoBg: Color,
    val infoBorder: Color,
)

object OrionThemeValidator {
    private val hexRegex = Regex("^#[0-9A-Fa-f]{6}$")

    fun isValidHexColor(value: String): Boolean = hexRegex.matches(value)

    fun parseColor(value: String?): Color? {
        if (value == null || !isValidHexColor(value)) return null
        val rgb = value.removePrefix("#").toLong(16)
        return Color((0xFF000000L or rgb).toInt())
    }

    private fun linear(c: Double): Double =
        if (c <= 0.03928) c / 12.92 else Math.pow((c + 0.055) / 1.055, 2.4)

    fun relativeLuminance(hex: String): Double {
        val clean = if (isValidHexColor(hex)) hex else "#0F0F11"
        val r = clean.substring(1, 3).toInt(16) / 255.0
        val g = clean.substring(3, 5).toInt(16) / 255.0
        val b = clean.substring(5, 7).toInt(16) / 255.0
        return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }

    fun contrastRatio(hexA: String, hexB: String): Double {
        val a = relativeLuminance(hexA)
        val b = relativeLuminance(hexB)
        val lighter = maxOf(a, b)
        val darker = minOf(a, b)
        return (lighter + 0.05) / (darker + 0.05)
    }

    fun validateContrast(bgHex: String, fgHex: String): Pair<Boolean, Double> {
        if (!isValidHexColor(bgHex) || !isValidHexColor(fgHex)) return false to 1.0
        val ratio = contrastRatio(bgHex, fgHex)
        return (ratio >= 4.5) to ratio
    }

    fun pickAccessibleForeground(bgHex: String): String {
        val white = contrastRatio(bgHex, "#FFFFFF")
        val dark = contrastRatio(bgHex, "#111113")
        return if (white >= dark) "#FFFFFF" else "#111113"
    }
}

private fun blend(a: Color, b: Color, fraction: Float): Color = Color(
    red = a.red + (b.red - a.red) * fraction,
    green = a.green + (b.green - a.green) * fraction,
    blue = a.blue + (b.blue - a.blue) * fraction,
    alpha = 1f,
)

fun buildOrionPalette(appearance: JsonObject, systemDark: Boolean): OrionPalette {
    val colorMode = appearance.strOr("color_mode", "dark")
    val effectiveDark = when (colorMode) {
        "light" -> false
        "dark" -> true
        else -> systemDark
    }
    val selected = OrionThemePresets.byId(appearance.strOr("preset", "orion-dark"))
    val structurePreset = when {
        selected.mode == if (effectiveDark) "dark" else "light" -> selected
        effectiveDark -> OrionThemePresets.byId("orion-dark")
        else -> OrionThemePresets.byId("orion-light")
    }
    val effectiveMode = if (effectiveDark) "dark" else "light"
    val modeMismatch = colorMode == "system" && selected.mode != effectiveMode
    val bgHex = if (modeMismatch) structurePreset.bg else {
        appearance.strOr("background_color", "").takeIf { OrionThemeValidator.isValidHexColor(it) }
            ?: structurePreset.bg
    }
    val fgHex = if (modeMismatch) structurePreset.text else {
        appearance.strOr("foreground_color", "").takeIf { OrionThemeValidator.isValidHexColor(it) }
            ?: structurePreset.text
    }
    val accentHex = appearance.strOr("accent_color", "").takeIf { OrionThemeValidator.isValidHexColor(it) }
        ?: structurePreset.accent

    val bg = OrionThemeValidator.parseColor(bgHex) ?: Color(0xFF0F0F11)
    val fg = OrionThemeValidator.parseColor(fgHex) ?: Color(0xFFEDEDED)
    val textSecondary = OrionThemeValidator.parseColor(structurePreset.textSecondary)
        ?: blend(fg, bg, 0.35f)
    val textMuted = blend(textSecondary, bg, 0.25f)
    val accent = OrionThemeValidator.parseColor(accentHex) ?: Color(0xFF10A37F)
    val accentFg = OrionThemeValidator.parseColor(
        if (selected.id == "orion-dark" && structurePreset.id == selected.id) selected.accentForeground else structurePreset.accentForeground,
    ) ?: Color.White

    fun surface(hex: String, fallback: Color): Color = OrionThemeValidator.parseColor(hex) ?: fallback

    return if (effectiveDark) {
        OrionPalette(
            isDark = true,
            background = bg,
            drawerBg = surface(structurePreset.rail, bg),
            cardBg = surface(structurePreset.surface, Color(0xFF1C1C1F)),
            cardBgElevated = surface(structurePreset.surfaceHover, Color(0xFF252529)),
            pillBg = surface(structurePreset.input, Color(0xFF26262B)),
            pillBorder = surface(structurePreset.border, Color(0xFF3A3A42)),
            divider = surface(structurePreset.border, Color(0xFF32323A)),
            accent = accent,
            accentFg = accentFg,
            upgradePillBg = surface(structurePreset.surfaceSelected, Color(0xFF24333F)),
            upgradeAccent = blend(accent, fg, 0.35f),
            avatarTeal = Color(0xFF14A89A),
            textPrimary = fg,
            textSecondary = textSecondary,
            textMuted = textMuted,
            critical = Color(0xFFFB7B7B),
            high = Color(0xFFFD9A4B),
            medium = Color(0xFFFBCB4B),
            low = Color(0xFF79B5FF),
            success = Color(0xFF4ADE9A),
            dangerBg = Color(0xFF3B1C1E),
            dangerBorder = Color(0xFF6B2C31),
            successBg = Color(0xFF163326),
            successBorder = Color(0xFF245A3F),
            infoBg = Color(0xFF1D2E3D),
            infoBorder = Color(0xFF2E4C63),
        )
    } else {
        OrionPalette(
            isDark = false,
            background = bg,
            drawerBg = surface(structurePreset.rail, Color(0xFFF3F4F6)),
            cardBg = surface(structurePreset.surface, Color(0xFFEFEFF1)),
            cardBgElevated = surface(structurePreset.surfaceHover, Color(0xFFE5E7EB)),
            pillBg = surface(structurePreset.input, Color.White),
            pillBorder = surface(structurePreset.border, Color(0xFFE2E4E9)),
            divider = surface(structurePreset.border, Color(0xFFE2E4E9)),
            accent = accent,
            accentFg = accentFg,
            upgradePillBg = surface(structurePreset.surfaceSelected, Color(0xFFE0E2E6)),
            upgradeAccent = accent,
            avatarTeal = Color(0xFF0F8A7F),
            textPrimary = fg,
            textSecondary = textSecondary,
            textMuted = textMuted,
            critical = Color(0xFFB3261E),
            high = Color(0xFFB45309),
            medium = Color(0xFF7A5A00),
            low = Color(0xFF1D5FA8),
            success = Color(0xFF177245),
            dangerBg = Color(0xFFFDECEC),
            dangerBorder = Color(0xFFF2B8B5),
            successBg = Color(0xFFE7F5EC),
            successBorder = Color(0xFFB4DDC2),
            infoBg = Color(0xFFE8F1FB),
            infoBorder = Color(0xFFBFD7F0),
        )
    }
}

private var orionPaletteState by mutableStateOf(
    buildOrionPalette(OrionThemePresets.appearanceDefaults, false),
)

val LocalOrionPalette = compositionLocalOf { orionPaletteState }

object OrionColors {
    val Black: Color get() = orionPaletteState.background
    val DrawerBg: Color get() = orionPaletteState.drawerBg
    val CardBg: Color get() = orionPaletteState.cardBg
    val CardBgElevated: Color get() = orionPaletteState.cardBgElevated
    val PillBg: Color get() = orionPaletteState.pillBg
    val PillBorder: Color get() = orionPaletteState.pillBorder
    val Divider: Color get() = orionPaletteState.divider

    val Lime: Color get() = orionPaletteState.accent
    val LimeInk: Color get() = orionPaletteState.accentFg
    val UpgradePillBg: Color get() = orionPaletteState.upgradePillBg
    val UpgradeAccent: Color get() = orionPaletteState.upgradeAccent
    val AvatarTeal: Color get() = orionPaletteState.avatarTeal

    val TextPrimary: Color get() = orionPaletteState.textPrimary
    val TextSecondary: Color get() = orionPaletteState.textSecondary
    val TextMuted: Color get() = orionPaletteState.textMuted

    val Critical: Color get() = orionPaletteState.critical
    val High: Color get() = orionPaletteState.high
    val Medium: Color get() = orionPaletteState.medium
    val Low: Color get() = orionPaletteState.low
    val Success: Color get() = orionPaletteState.success

    val DangerBg: Color get() = orionPaletteState.dangerBg
    val DangerBorder: Color get() = orionPaletteState.dangerBorder
    val SuccessBg: Color get() = orionPaletteState.successBg
    val SuccessBorder: Color get() = orionPaletteState.successBorder
    val InfoBg: Color get() = orionPaletteState.infoBg
    val InfoBorder: Color get() = orionPaletteState.infoBorder
}

private val OrionDarkScheme
    get() = darkColorScheme(
        primary = OrionColors.Lime,
        onPrimary = OrionColors.LimeInk,
        primaryContainer = Color(0xFF2E3612),
        onPrimaryContainer = Color(0xFFE4F79A),
        secondary = OrionColors.UpgradeAccent,
        onSecondary = OrionColors.Black,
        secondaryContainer = OrionColors.UpgradePillBg,
        onSecondaryContainer = Color(0xFFD7E9FA),
        tertiary = OrionColors.Success,
        onTertiary = OrionColors.Black,
        tertiaryContainer = OrionColors.SuccessBg,
        onTertiaryContainer = Color(0xFFC6F6DF),
        background = OrionColors.Black,
        onBackground = OrionColors.TextPrimary,
        surface = OrionColors.CardBg,
        onSurface = OrionColors.TextPrimary,
        surfaceVariant = OrionColors.PillBg,
        onSurfaceVariant = OrionColors.TextSecondary,
        surfaceContainer = OrionColors.CardBg,
        surfaceContainerLow = OrionColors.DrawerBg,
        surfaceContainerLowest = OrionColors.Black,
        surfaceContainerHigh = OrionColors.CardBgElevated,
        surfaceContainerHighest = OrionColors.PillBorder,
        error = OrionColors.Critical,
        onError = OrionColors.LimeInk,
        errorContainer = OrionColors.DangerBg,
        onErrorContainer = Color(0xFFFFD6D6),
        outline = OrionColors.PillBorder,
        outlineVariant = OrionColors.Divider,
        scrim = Color.Black,
        inverseSurface = Color(0xFFEDEDF2),
        inverseOnSurface = Color(0xFF17171A),
        inversePrimary = Color(0xFF4F6600),
    )

private val OrionLightScheme
    get() = lightColorScheme(
        primary = OrionColors.Lime,
        onPrimary = OrionColors.LimeInk,
        primaryContainer = Color(0xFFD7F6C8),
        onPrimaryContainer = Color(0xFF0D2A0C),
        secondary = Color(0xFF2D5F8A),
        onSecondary = Color.White,
        secondaryContainer = Color(0xFFD6E7F7),
        onSecondaryContainer = Color(0xFF0E2A42),
        tertiary = OrionColors.Success,
        onTertiary = Color.White,
        tertiaryContainer = OrionColors.SuccessBg,
        onTertiaryContainer = Color(0xFF0B3A21),
        background = OrionColors.Black,
        onBackground = OrionColors.TextPrimary,
        surface = OrionColors.CardBg,
        onSurface = OrionColors.TextPrimary,
        surfaceVariant = OrionColors.PillBg,
        onSurfaceVariant = OrionColors.TextSecondary,
        surfaceContainer = OrionColors.CardBg,
        surfaceContainerLow = OrionColors.DrawerBg,
        surfaceContainerLowest = OrionColors.Black,
        surfaceContainerHigh = OrionColors.CardBgElevated,
        surfaceContainerHighest = OrionColors.PillBorder,
        error = OrionColors.Critical,
        onError = Color.White,
        errorContainer = OrionColors.DangerBg,
        onErrorContainer = Color(0xFF5F1414),
        outline = OrionColors.PillBorder,
        outlineVariant = OrionColors.Divider,
        scrim = Color.Black,
        inverseSurface = Color(0xFF1F1F23),
        inverseOnSurface = Color(0xFFEDEDED),
        inversePrimary = Color(0xFF9BDA6E),
    )

/**
 * Typography intentionally leaves color unspecified. Material components
 * (buttons, fields, dialogs) supply their own content color via
 * LocalContentColor, which hardcoded typography colors would override and
 * make button labels invisible (for example on light or lime buttons).
 */
private fun orionTypography(family: androidx.compose.ui.text.font.FontFamily): Typography = OrionTypography.copy(
    headlineSmall = OrionTypography.headlineSmall.copy(fontFamily = family),
    titleLarge = OrionTypography.titleLarge.copy(fontFamily = family),
    titleMedium = OrionTypography.titleMedium.copy(fontFamily = family),
    titleSmall = OrionTypography.titleSmall.copy(fontFamily = family),
    bodyLarge = OrionTypography.bodyLarge.copy(fontFamily = family),
    bodyMedium = OrionTypography.bodyMedium.copy(fontFamily = family),
    bodySmall = OrionTypography.bodySmall.copy(fontFamily = family),
    labelLarge = OrionTypography.labelLarge.copy(fontFamily = family),
    labelMedium = OrionTypography.labelMedium.copy(fontFamily = family),
    labelSmall = OrionTypography.labelSmall.copy(fontFamily = family),
)

private val OrionTypography = Typography(
    headlineSmall = TextStyle(
        fontSize = 22.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = (-0.3).sp,
    ),
    titleLarge = TextStyle(
        fontSize = 20.sp,
        fontWeight = FontWeight.SemiBold,
    ),
    titleMedium = TextStyle(
        fontSize = 17.sp,
        fontWeight = FontWeight.SemiBold,
    ),
    titleSmall = TextStyle(
        fontSize = 15.sp,
        fontWeight = FontWeight.SemiBold,
    ),
    bodyLarge = TextStyle(
        fontSize = 16.sp,
        fontWeight = FontWeight.Normal,
        lineHeight = 23.sp,
    ),
    bodyMedium = TextStyle(
        fontSize = 14.sp,
        fontWeight = FontWeight.Normal,
        lineHeight = 20.sp,
    ),
    bodySmall = TextStyle(
        fontSize = 12.sp,
        fontWeight = FontWeight.Normal,
        lineHeight = 17.sp,
    ),
    labelLarge = TextStyle(
        fontSize = 15.sp,
        fontWeight = FontWeight.SemiBold,
    ),
    labelMedium = TextStyle(
        fontSize = 13.sp,
        fontWeight = FontWeight.Medium,
    ),
    labelSmall = TextStyle(
        fontSize = 11.sp,
        fontWeight = FontWeight.Medium,
    ),
)

/**
 * Shared text field colors so cursor, labels, placeholders, borders,
 * supporting/error text, and disabled states keep accessible contrast in
 * both dark and light ORION themes.
 */
@Composable
fun orionTextFieldColors(): TextFieldColors = OutlinedTextFieldDefaults.colors(
    focusedTextColor = OrionColors.TextPrimary,
    unfocusedTextColor = OrionColors.TextPrimary,
    disabledTextColor = OrionColors.TextMuted.copy(alpha = 0.6f),
    errorTextColor = OrionColors.TextPrimary,
    focusedContainerColor = OrionColors.CardBg,
    unfocusedContainerColor = OrionColors.CardBg,
    disabledContainerColor = OrionColors.CardBg,
    errorContainerColor = OrionColors.CardBg,
    cursorColor = OrionColors.Lime,
    errorCursorColor = OrionColors.Critical,
    selectionColors = TextSelectionColors(
        handleColor = OrionColors.Lime,
        backgroundColor = OrionColors.Lime.copy(alpha = 0.35f),
    ),
    focusedBorderColor = OrionColors.Lime,
    unfocusedBorderColor = OrionColors.PillBorder,
    disabledBorderColor = OrionColors.Divider,
    errorBorderColor = OrionColors.Critical,
    focusedLabelColor = OrionColors.Lime,
    unfocusedLabelColor = OrionColors.TextMuted,
    disabledLabelColor = OrionColors.TextMuted.copy(alpha = 0.6f),
    errorLabelColor = OrionColors.Critical,
    focusedPlaceholderColor = OrionColors.TextMuted,
    unfocusedPlaceholderColor = OrionColors.TextMuted,
    disabledPlaceholderColor = OrionColors.TextMuted.copy(alpha = 0.5f),
    focusedLeadingIconColor = OrionColors.TextSecondary,
    unfocusedLeadingIconColor = OrionColors.TextMuted,
    disabledLeadingIconColor = OrionColors.TextMuted.copy(alpha = 0.5f),
    errorLeadingIconColor = OrionColors.Critical,
    focusedTrailingIconColor = OrionColors.TextSecondary,
    unfocusedTrailingIconColor = OrionColors.TextMuted,
    disabledTrailingIconColor = OrionColors.TextMuted.copy(alpha = 0.5f),
    errorTrailingIconColor = OrionColors.Critical,
    focusedPrefixColor = OrionColors.TextMuted,
    unfocusedPrefixColor = OrionColors.TextMuted,
    focusedSuffixColor = OrionColors.TextMuted,
    unfocusedSuffixColor = OrionColors.TextMuted,
    focusedSupportingTextColor = OrionColors.TextSecondary,
    unfocusedSupportingTextColor = OrionColors.TextMuted,
    disabledSupportingTextColor = OrionColors.TextMuted.copy(alpha = 0.5f),
    errorSupportingTextColor = OrionColors.Critical,
)

@Composable
fun OrionTheme(
    appearance: JsonObject = OrionThemePresets.appearanceDefaults,
    content: @Composable () -> Unit,
) {
    val systemDark = isSystemInDarkTheme()
    val palette = remember(appearance, systemDark) { buildOrionPalette(appearance, systemDark) }
    SideEffect {
        orionPaletteState = palette
    }
    val fontSize = appearance.strOr("font_size", "md")
    val densityChoice = appearance.strOr("density", "comfortable")
    val sizeFactor = when (fontSize) {
        "sm" -> 0.9f
        "lg" -> 1.12f
        else -> 1.0f
    }
    val densityFactor = when (densityChoice) {
        "compact" -> 0.94f
        "spacious" -> 1.06f
        else -> 1.0f
    }
    val baseDensity = LocalDensity.current
    val scaledDensity = remember(baseDensity, sizeFactor, densityFactor) {
        Density(density = baseDensity.density, fontScale = baseDensity.fontScale * sizeFactor * densityFactor)
    }

    val fontMode = appearance.strOr("font_family", "inter")
    val fontFamily = when (fontMode) {
        "mono" -> androidx.compose.ui.text.font.FontFamily.Monospace
        else -> androidx.compose.ui.text.font.FontFamily.SansSerif
    }
    val typography = remember(fontFamily) { orionTypography(fontFamily) }

    MaterialTheme(
        colorScheme = if (palette.isDark) OrionDarkScheme else OrionLightScheme,
        typography = typography,
    ) {
        CompositionLocalProvider(
            LocalContentColor provides palette.textPrimary,
            LocalOrionPalette provides palette,
            LocalDensity provides scaledDensity,
        ) {
            content()
        }
    }
}
