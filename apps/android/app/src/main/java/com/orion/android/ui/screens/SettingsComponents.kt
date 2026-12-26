package com.orion.android.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ArrowDropDown
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.SettingsDefaults
import com.orion.android.data.model.boolOr
import com.orion.android.data.model.strOr
import com.orion.android.data.model.strListOr
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.OrionThemePresets
import com.orion.android.ui.theme.OrionThemeValidator
import com.orion.android.ui.theme.orionTextFieldColors
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.Locale

@Composable
fun SettingsFeedback(state: OrionUiState, includeLegacy: Boolean = false) {
    val notice = state.settingsNotice?.takeIf { it.isNotBlank() }
    val error = state.settingsError?.takeIf { it.isNotBlank() }
    if (!notice.isNullOrBlank()) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(OrionColors.SuccessBg)
                .border(1.dp, OrionColors.SuccessBorder, RoundedCornerShape(12.dp))
                .padding(horizontal = 12.dp, vertical = 9.dp),
        ) {
            Text(text = notice, color = OrionColors.Success, fontSize = 13.sp, lineHeight = 18.sp)
        }
    }
    if (!error.isNullOrBlank()) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(OrionColors.DangerBg)
                .border(1.dp, OrionColors.DangerBorder, RoundedCornerShape(12.dp))
                .padding(horizontal = 12.dp, vertical = 9.dp),
        ) {
            Text(text = error, color = OrionColors.Critical, fontSize = 13.sp, lineHeight = 18.sp)
        }
    }
    if (includeLegacy) {
        if (!state.statusMessage.isNullOrBlank() && state.settingsNotice.isNullOrBlank()) {
            Text(
                text = state.statusMessage!!,
                color = OrionColors.Success,
                fontSize = 13.sp,
                modifier = Modifier.padding(vertical = 2.dp),
            )
        }
        if (!state.errorMessage.isNullOrBlank() && state.settingsError.isNullOrBlank()) {
            Text(
                text = state.errorMessage!!,
                color = OrionColors.Critical,
                fontSize = 13.sp,
                modifier = Modifier.padding(vertical = 2.dp),
            )
        }
    }
}

@Composable
fun SettingsSectionCard(
    title: String,
    description: String? = null,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(20.dp))
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                text = title,
                color = OrionColors.TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.SemiBold,
            )
            if (!description.isNullOrBlank()) {
                Text(
                    text = description,
                    color = OrionColors.TextSecondary,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
            }
        }
        content()
    }
}

@Composable
fun SettingToggleRow(
    title: String,
    description: String? = null,
    checked: Boolean,
    enabled: Boolean = true,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = if (enabled) OrionColors.TextPrimary else OrionColors.TextMuted,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
            )
            if (!description.isNullOrBlank()) {
                Text(
                    text = description,
                    color = OrionColors.TextMuted,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                )
            }
        }
        Spacer(modifier = Modifier.width(10.dp))
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange,
            enabled = enabled,
            colors = SwitchDefaults.colors(
                checkedThumbColor = OrionColors.LimeInk,
                checkedTrackColor = OrionColors.Lime,
                checkedBorderColor = OrionColors.Lime,
                uncheckedThumbColor = OrionColors.TextMuted,
                uncheckedTrackColor = OrionColors.PillBg,
                uncheckedBorderColor = OrionColors.PillBorder,
                disabledCheckedThumbColor = OrionColors.LimeInk.copy(alpha = 0.5f),
                disabledCheckedTrackColor = OrionColors.Lime.copy(alpha = 0.4f),
                disabledUncheckedThumbColor = OrionColors.TextMuted.copy(alpha = 0.5f),
                disabledUncheckedTrackColor = OrionColors.PillBg.copy(alpha = 0.5f),
            ),
        )
    }
}

@Composable
fun SettingField(
    title: String,
    value: String,
    onValueChange: (String) -> Unit,
    description: String? = null,
    placeholder: String? = null,
    singleLine: Boolean = true,
    minLines: Int = 1,
    enabled: Boolean = true,
    keyboardType: KeyboardType = KeyboardType.Text,
    visualTransformation: VisualTransformation = VisualTransformation.None,
) {
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(
            text = title,
            color = OrionColors.TextPrimary,
            fontSize = 13.sp,
            fontWeight = FontWeight.Medium,
        )
        if (!description.isNullOrBlank()) {
            Text(
                text = description,
                color = OrionColors.TextMuted,
                fontSize = 12.sp,
                lineHeight = 16.sp,
            )
        }
        OutlinedTextField(
            value = value,
            onValueChange = onValueChange,
            enabled = enabled,
            placeholder = if (placeholder != null) {
                { Text(placeholder, color = OrionColors.TextMuted) }
            } else {
                null
            },
            singleLine = singleLine,
            minLines = if (singleLine) 1 else minLines,
            keyboardOptions = KeyboardOptions(keyboardType = keyboardType),
            visualTransformation = visualTransformation,
            shape = RoundedCornerShape(14.dp),
            colors = orionTextFieldColors(),
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
fun SettingSelect(
    title: String,
    selectedValue: String,
    options: List<Pair<String, String>>,
    onSelect: (String) -> Unit,
    description: String? = null,
    enabled: Boolean = true,
) {
    var expanded by remember { mutableStateOf(false) }
    val selectedLabel = options.firstOrNull { it.first == selectedValue }?.second ?: selectedValue.ifBlank { "Select" }
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(
            text = title,
            color = OrionColors.TextPrimary,
            fontSize = 13.sp,
            fontWeight = FontWeight.Medium,
        )
        if (!description.isNullOrBlank()) {
            Text(
                text = description,
                color = OrionColors.TextMuted,
                fontSize = 12.sp,
                lineHeight = 16.sp,
            )
        }
        Box(modifier = Modifier.fillMaxWidth()) {
            OutlinedButton(
                onClick = { expanded = true },
                enabled = enabled,
                shape = RoundedCornerShape(14.dp),
                border = BorderStroke(1.dp, OrionColors.PillBorder),
                colors = ButtonDefaults.outlinedButtonColors(
                    containerColor = OrionColors.CardBg,
                    contentColor = OrionColors.TextPrimary,
                    disabledContentColor = OrionColors.TextMuted,
                ),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(text = selectedLabel, fontSize = 14.sp)
                    Icon(
                        imageVector = Icons.Outlined.ArrowDropDown,
                        contentDescription = null,
                        tint = OrionColors.TextMuted,
                    )
                }
            }
            DropdownMenu(
                expanded = expanded,
                onDismissRequest = { expanded = false },
                modifier = Modifier.background(OrionColors.CardBg),
            ) {
                options.forEach { (value, label) ->
                    DropdownMenuItem(
                        text = {
                            Text(
                                text = label,
                                color = if (value == selectedValue) OrionColors.Lime else OrionColors.TextPrimary,
                                fontSize = 14.sp,
                            )
                        },
                        trailingIcon = if (value == selectedValue) {
                            {
                                Icon(
                                    imageVector = Icons.Outlined.Check,
                                    contentDescription = null,
                                    tint = OrionColors.Lime,
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        } else {
                            null
                        },
                        onClick = {
                            expanded = false
                            onSelect(value)
                        },
                    )
                }
            }
        }
    }
}

@Composable
fun SettingPrimaryButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
    modifier: Modifier = Modifier.fillMaxWidth(),
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        shape = CircleShape,
        colors = ButtonDefaults.buttonColors(
            containerColor = OrionColors.Lime,
            contentColor = OrionColors.LimeInk,
            disabledContainerColor = OrionColors.PillBg,
            disabledContentColor = OrionColors.TextMuted,
        ),
        modifier = modifier,
    ) {
        Text(text = text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
    }
}

@Composable
fun SettingSecondaryButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
    destructive: Boolean = false,
    modifier: Modifier = Modifier,
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        shape = CircleShape,
        border = BorderStroke(1.dp, if (destructive) OrionColors.DangerBorder else OrionColors.PillBorder),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = OrionColors.PillBg,
            contentColor = if (destructive) OrionColors.Critical else OrionColors.TextPrimary,
            disabledContentColor = OrionColors.TextMuted.copy(alpha = 0.6f),
        ),
        modifier = modifier,
    ) {
        Text(text = text, fontWeight = FontWeight.Medium, fontSize = 13.sp)
    }
}

@Composable
fun SettingValueRow(
    label: String,
    value: String,
    description: String? = null,
    valueColor: Color = OrionColors.TextPrimary,
) {
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(text = label, color = OrionColors.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Medium)
        Text(text = value, color = valueColor, fontSize = 13.sp, lineHeight = 18.sp)
        if (!description.isNullOrBlank()) {
            Text(text = description, color = OrionColors.TextMuted, fontSize = 12.sp, lineHeight = 16.sp)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingMultiSelectChips(
    title: String,
    options: List<Pair<String, String>>,
    selected: Set<String>,
    onToggle: (String) -> Unit,
    description: String? = null,
) {
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(text = title, color = OrionColors.TextPrimary, fontSize = 13.sp, fontWeight = FontWeight.Medium)
        if (!description.isNullOrBlank()) {
            Text(text = description, color = OrionColors.TextMuted, fontSize = 12.sp, lineHeight = 16.sp)
        }
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            options.forEach { (value, label) ->
                val isSelected = value in selected
                Box(
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(if (isSelected) OrionColors.Lime else OrionColors.PillBg)
                        .border(1.dp, if (isSelected) OrionColors.Lime else OrionColors.PillBorder, CircleShape)
                        .clickable { onToggle(value) }
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text(
                        text = label,
                        color = if (isSelected) OrionColors.LimeInk else OrionColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingSingleChoiceChips(
    title: String,
    options: List<Pair<String, String>>,
    selected: String,
    onSelect: (String) -> Unit,
    description: String? = null,
) {
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(text = title, color = OrionColors.TextPrimary, fontSize = 13.sp, fontWeight = FontWeight.Medium)
        if (!description.isNullOrBlank()) {
            Text(text = description, color = OrionColors.TextMuted, fontSize = 12.sp, lineHeight = 16.sp)
        }
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            options.forEach { (value, label) ->
                val isSelected = value == selected
                Box(
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(if (isSelected) OrionColors.Lime else OrionColors.PillBg)
                        .border(1.dp, if (isSelected) OrionColors.Lime else OrionColors.PillBorder, CircleShape)
                        .clickable { onSelect(value) }
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text(
                        text = label,
                        color = if (isSelected) OrionColors.LimeInk else OrionColors.TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }
    }
}

@Composable
fun SettingCheckboxRow(
    title: String,
    description: String? = null,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(OrionColors.PillBg)
            .border(1.dp, if (checked) OrionColors.Lime else OrionColors.PillBorder, RoundedCornerShape(12.dp))
            .clickable { onCheckedChange(!checked) }
            .padding(horizontal = 12.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(18.dp)
                .clip(RoundedCornerShape(5.dp))
                .background(if (checked) OrionColors.Lime else Color.Transparent)
                .border(1.dp, if (checked) OrionColors.Lime else OrionColors.PillBorder, RoundedCornerShape(5.dp)),
            contentAlignment = Alignment.Center,
        ) {
            if (checked) {
                Icon(
                    imageVector = Icons.Outlined.Check,
                    contentDescription = null,
                    tint = OrionColors.LimeInk,
                    modifier = Modifier.size(14.dp),
                )
            }
        }
        Spacer(modifier = Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(text = title, color = OrionColors.TextPrimary, fontSize = 13.sp, fontWeight = FontWeight.Medium)
            if (!description.isNullOrBlank()) {
                Text(text = description, color = OrionColors.TextMuted, fontSize = 11.sp, lineHeight = 15.sp)
            }
        }
    }
}

@Composable
fun SettingBanner(text: String, tone: Color = OrionColors.UpgradeAccent) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(OrionColors.InfoBg)
            .border(1.dp, OrionColors.InfoBorder, RoundedCornerShape(12.dp))
            .padding(horizontal = 12.dp, vertical = 9.dp),
    ) {
        Text(text = text, color = tone, fontSize = 12.sp, lineHeight = 17.sp)
    }
}

fun formatBytesLabel(bytes: Long): String = when {
    bytes <= 0L -> "0 B"
    bytes < 1024L -> "$bytes B"
    bytes < 1024L * 1024L -> String.format(Locale.US, "%.1f KB", bytes / 1024.0)
    else -> String.format(Locale.US, "%.2f MB", bytes / (1024.0 * 1024.0))
}

fun formatTimestampLabel(raw: String?): String {
    if (raw.isNullOrBlank()) return "—"
    val cleaned = raw.replace("T", " ").replace("Z", "").take(16)
    return cleaned.ifBlank { raw }
}

fun formatUsd(value: Double): String = String.format(Locale.US, "$%.4f", value)
fun formatUsd2(value: Double): String = String.format(Locale.US, "$%.2f", value)

/**
 * Validates an imported theme JSON payload using the same rules as the web
 * parser (valid preset, valid hex colors, >= 4.5 WCAG contrast).
 */
fun parseAndValidateAppearanceJson(raw: String): Pair<JsonObject?, String?> {
    val parsed = runCatching { Json.parseToJsonElement(raw) as? JsonObject }.getOrNull()
        ?: return null to "Theme JSON must be an object."
    val presetId = parsed.strOr("preset", "orion-dark")
    val preset = OrionThemePresets.all.firstOrNull { it.id == presetId }
        ?: return null to "Unknown theme preset '$presetId'."
    val bg = parsed.strOr("background_color", preset.bg)
    val fg = parsed.strOr("foreground_color", preset.text)
    val accent = parsed.strOr("accent_color", preset.accent)
    if (!OrionThemeValidator.isValidHexColor(bg)) return null to "background_color must be a #RRGGBB hex color."
    if (!OrionThemeValidator.isValidHexColor(fg)) return null to "foreground_color must be a #RRGGBB hex color."
    if (!OrionThemeValidator.isValidHexColor(accent)) return null to "accent_color must be a #RRGGBB hex color."
    val (valid, ratio) = OrionThemeValidator.validateContrast(bg, fg)
    if (!valid) {
        return null to "Foreground/background contrast ${String.format(Locale.US, "%.2f", ratio)}:1 is below 4.5:1."
    }
    val mode = parsed.strOr("color_mode", preset.mode).let { if (it in listOf("dark", "light", "system")) it else preset.mode }
    val fontFamily = parsed.strOr("font_family", "inter").let { if (it in listOf("inter", "system", "mono")) it else "inter" }
    val fontSize = parsed.strOr("font_size", "md").let { if (it in listOf("sm", "md", "lg")) it else "md" }
    val density = parsed.strOr("density", "comfortable").let { if (it in listOf("compact", "comfortable", "spacious")) it else "comfortable" }
    val reducedMotion = parsed.boolOr("reduced_motion", false)
    val customOverrides = (parsed["custom_overrides"] as? JsonObject) ?: JsonObject(emptyMap())
    val normalized = buildJsonObject {
        put("color_mode", mode)
        put("preset", presetId)
        put("accent_color", accent.uppercase())
        put("background_color", bg.uppercase())
        put("foreground_color", fg.uppercase())
        put("font_family", fontFamily)
        put("font_size", fontSize)
        put("density", density)
        put("reduced_motion", reducedMotion)
        put("custom_overrides", customOverrides)
    }
    return normalized to null
}

fun themeJsonForExport(appearance: JsonObject): String {
    val json = buildJsonObject {
        appearance.forEach { (key, value) -> put(key, value) }
    }
    return Json { prettyPrint = true }.encodeToString(JsonObject.serializer(), json)
}

fun defaultAppearanceJson(): JsonObject = SettingsDefaults.appearance()

fun nestedPatch(section: String, field: String, value: JsonElement): JsonObject =
    buildJsonObject {
        put(
            section,
            buildJsonObject {
                put(field, value)
            },
        )
    }

fun nestedPatch(section: String, value: JsonObject): JsonObject =
    buildJsonObject {
        put(section, value)
    }
