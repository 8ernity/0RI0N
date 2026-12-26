package com.orion.android.ui.components

import android.graphics.Color as AndroidColor
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.drag
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.ui.theme.OrionColors
import java.util.Locale
import kotlin.math.roundToInt

private enum class ColorPickerTab(val label: String) {
    GRID("Grid"),
    SPECTRUM("Spectrum"),
    SLIDERS("Sliders"),
}

private val ColorGrid: List<List<Color>> by lazy {
    val grayscale = (0 until 12).map { index ->
        val value = 1f - (index / 11f) * 0.82f
        Color(value, value, value)
    }
    val hueRows = listOf(
        0.88f to 0.55f,
        0.92f to 0.72f,
        1.00f to 0.92f,
        0.62f to 1.00f,
        0.32f to 1.00f,
    ).map { (saturation, value) ->
        (0 until 12).map { column ->
            hsvToColor(column * 30f, saturation, value)
        }
    }
    listOf(grayscale) + hueRows
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OrionColorPickerSheet(
    title: String,
    initialHex: String,
    defaultHex: String,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    val initialColor = parsePickerColor(initialHex) ?: Color(0xFF10A37F)
    val defaultColor = parsePickerColor(defaultHex) ?: initialColor
    val initialHsv = colorToHsv(initialColor)
    var pickerColor by remember { mutableStateOf(initialColor) }
    var hue by remember { mutableStateOf(initialHsv[0]) }
    var saturation by remember { mutableStateOf(initialHsv[1]) }
    var value by remember { mutableStateOf(initialHsv[2]) }
    var hexText by remember { mutableStateOf(colorToHex(initialColor)) }
    var selectedTab by remember { mutableStateOf(ColorPickerTab.GRID) }
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    fun applyColor(color: Color) {
        pickerColor = color
        val hsv = colorToHsv(color)
        hue = hsv[0]
        saturation = hsv[1]
        value = hsv[2]
        hexText = colorToHex(color)
    }

    fun applyHsv(newHue: Float, newSaturation: Float, newValue: Float) {
        hue = ((newHue % 360f) + 360f) % 360f
        saturation = newSaturation.coerceIn(0f, 1f)
        value = newValue.coerceIn(0f, 1f)
        val color = hsvToColor(hue, saturation, value)
        pickerColor = color
        hexText = colorToHex(color)
    }

    val hexValid = parsePickerColor(hexText) != null

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = OrionColors.Black,
        contentColor = OrionColors.TextPrimary,
        shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp),
        dragHandle = null,
        tonalElevation = 0.dp,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 22.dp)
                .padding(top = 22.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = title,
                    color = OrionColors.TextPrimary,
                    fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "Cancel",
                    color = OrionColors.Lime,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable(onClick = onDismiss)
                        .padding(horizontal = 4.dp, vertical = 4.dp),
                )
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(50))
                    .background(OrionColors.CardBg)
                    .padding(4.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                ColorPickerTab.entries.forEach { tab ->
                    val selected = tab == selectedTab
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(50))
                            .background(
                                if (selected) OrionColors.TextPrimary.copy(alpha = 0.18f) else Color.Transparent,
                            )
                            .clickable { selectedTab = tab }
                            .padding(vertical = 11.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = tab.label,
                            color = if (selected) OrionColors.TextPrimary else OrionColors.TextSecondary,
                            fontSize = 14.sp,
                            fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                        )
                    }
                }
            }

            when (selectedTab) {
                ColorPickerTab.GRID -> ColorGridPicker(
                    selectedColor = pickerColor,
                    onSelect = { color -> applyColor(color) },
                )
                ColorPickerTab.SPECTRUM -> SpectrumPicker(
                    hue = hue,
                    saturation = saturation,
                    value = value,
                    onHueChange = { newHue -> applyHsv(newHue, saturation, value) },
                    onSvChange = { newSaturation, newValue -> applyHsv(hue, newSaturation, newValue) },
                )
                ColorPickerTab.SLIDERS -> ColorSliders(
                    color = pickerColor,
                    onChange = { color -> applyColor(color) },
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(52.dp)
                        .clip(CircleShape)
                        .background(pickerColor)
                        .border(1.dp, OrionColors.PillBorder, CircleShape),
                )
                OutlinedTextField(
                    value = hexText,
                    onValueChange = { raw ->
                        val filtered = raw
                            .filter { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }
                            .take(6)
                            .uppercase(Locale.US)
                        hexText = filtered
                        if (filtered.length == 6) {
                            parsePickerColor(filtered)?.let { color -> applyColor(color) }
                        }
                    },
                    singleLine = true,
                    textStyle = TextStyle(
                        fontSize = 18.sp,
                        fontWeight = FontWeight.SemiBold,
                    ),
                    keyboardOptions = KeyboardOptions(
                        capitalization = KeyboardCapitalization.Characters,
                        keyboardType = KeyboardType.Ascii,
                    ),
                    shape = RoundedCornerShape(16.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedTextColor = OrionColors.TextPrimary,
                        unfocusedTextColor = OrionColors.TextPrimary,
                        cursorColor = OrionColors.Lime,
                        focusedBorderColor = OrionColors.Lime,
                        unfocusedBorderColor = OrionColors.PillBorder,
                        focusedContainerColor = OrionColors.Black,
                        unfocusedContainerColor = OrionColors.Black,
                    ),
                    modifier = Modifier.weight(1f),
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Button(
                    onClick = { applyColor(defaultColor) },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.CardBg,
                        contentColor = OrionColors.TextPrimary,
                    ),
                    contentPadding = PaddingValues(vertical = 14.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Text(text = "Reset", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                }
                Button(
                    onClick = { onConfirm("#$hexText") },
                    enabled = hexValid,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                        disabledContainerColor = OrionColors.Lime.copy(alpha = 0.35f),
                        disabledContentColor = OrionColors.LimeInk.copy(alpha = 0.6f),
                    ),
                    contentPadding = PaddingValues(vertical = 14.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Text(text = "OK", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@Composable
private fun ColorGridPicker(
    selectedColor: Color,
    onSelect: (Color) -> Unit,
) {
    val selectedHex = colorToHex(selectedColor)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        ColorGrid.forEach { row ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                row.forEach { color ->
                    val selected = colorToHex(color) == selectedHex
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .aspectRatio(1f)
                            .clip(CircleShape)
                            .background(color)
                            .border(
                                width = if (selected) 2.dp else 0.dp,
                                color = if (selected) OrionColors.TextPrimary else Color.Transparent,
                                shape = CircleShape,
                            )
                            .clickable { onSelect(color) },
                    )
                }
            }
        }
    }
}

@Composable
private fun SpectrumPicker(
    hue: Float,
    saturation: Float,
    value: Float,
    onHueChange: (Float) -> Unit,
    onSvChange: (Float, Float) -> Unit,
) {
    val currentOnHueChange = rememberUpdatedState(onHueChange)
    val currentOnSvChange = rememberUpdatedState(onSvChange)
    val hueColor = hsvToColor(hue, 1f, 1f)

    Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1.42f)
                .clip(RoundedCornerShape(18.dp))
                .pointerInput(Unit) {
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        down.consume()
                        val width = size.width.coerceAtLeast(1).toFloat()
                        val height = size.height.coerceAtLeast(1).toFloat()
                        currentOnSvChange.value(
                            (down.position.x / width).coerceIn(0f, 1f),
                            (1f - down.position.y / height).coerceIn(0f, 1f),
                        )
                        drag(down.id) { change ->
                            change.consume()
                            currentOnSvChange.value(
                                (change.position.x / width).coerceIn(0f, 1f),
                                (1f - change.position.y / height).coerceIn(0f, 1f),
                            )
                        }
                    }
                },
        ) {
            drawRect(brush = Brush.horizontalGradient(listOf(Color.White, hueColor)))
            drawRect(brush = Brush.verticalGradient(listOf(Color.Transparent, Color.Black)))
            val center = Offset(
                x = saturation.coerceIn(0f, 1f) * size.width,
                y = (1f - value.coerceIn(0f, 1f)) * size.height,
            )
            drawCircle(
                color = Color.Black.copy(alpha = 0.55f),
                radius = 11.dp.toPx(),
                center = center,
                style = Stroke(width = 3.dp.toPx()),
            )
            drawCircle(
                color = Color.White,
                radius = 9.5.dp.toPx(),
                center = center,
                style = Stroke(width = 2.5.dp.toPx()),
            )
        }

        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(30.dp)
                .clip(RoundedCornerShape(50))
                .pointerInput(Unit) {
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        down.consume()
                        val width = size.width.coerceAtLeast(1).toFloat()
                        currentOnHueChange.value((down.position.x / width).coerceIn(0f, 1f) * 360f)
                        drag(down.id) { change ->
                            change.consume()
                            currentOnHueChange.value((change.position.x / width).coerceIn(0f, 1f) * 360f)
                        }
                    }
                },
        ) {
            drawRoundRect(
                brush = Brush.horizontalGradient(
                    listOf(
                        Color.Red,
                        Color.Yellow,
                        Color.Green,
                        Color.Cyan,
                        Color.Blue,
                        Color.Magenta,
                        Color.Red,
                    ),
                ),
                cornerRadius = CornerRadius(size.height / 2f, size.height / 2f),
            )
            val thumbRadius = 10.dp.toPx()
            val rawX = (hue / 360f).coerceIn(0f, 1f) * size.width
            val x = rawX.coerceIn(thumbRadius, (size.width - thumbRadius).coerceAtLeast(thumbRadius))
            val center = Offset(x, size.height / 2f)
            drawCircle(
                color = Color.Black.copy(alpha = 0.55f),
                radius = thumbRadius + 1.5.dp.toPx(),
                center = center,
            )
            drawCircle(color = Color.White, radius = thumbRadius, center = center)
            drawCircle(
                color = hsvToColor(hue, 1f, 1f),
                radius = thumbRadius - 3.5.dp.toPx(),
                center = center,
            )
        }
    }
}

@Composable
private fun ColorSliders(
    color: Color,
    onChange: (Color) -> Unit,
) {
    val red = (color.red * 255f).roundToInt().coerceIn(0, 255)
    val green = (color.green * 255f).roundToInt().coerceIn(0, 255)
    val blue = (color.blue * 255f).roundToInt().coerceIn(0, 255)

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        PickerSlider(
            label = "Red",
            valueLabel = red.toString(),
            fraction = red / 255f,
            trackBrush = Brush.horizontalGradient(listOf(Color.Black, Color.Red)),
            onFractionChange = { fraction ->
                val newRed = (fraction * 255f).roundToInt().coerceIn(0, 255)
                onChange(Color(newRed / 255f, green / 255f, blue / 255f))
            },
        )
        PickerSlider(
            label = "Green",
            valueLabel = green.toString(),
            fraction = green / 255f,
            trackBrush = Brush.horizontalGradient(listOf(Color.Black, Color.Green)),
            onFractionChange = { fraction ->
                val newGreen = (fraction * 255f).roundToInt().coerceIn(0, 255)
                onChange(Color(red / 255f, newGreen / 255f, blue / 255f))
            },
        )
        PickerSlider(
            label = "Blue",
            valueLabel = blue.toString(),
            fraction = blue / 255f,
            trackBrush = Brush.horizontalGradient(listOf(Color.Black, Color.Blue)),
            onFractionChange = { fraction ->
                val newBlue = (fraction * 255f).roundToInt().coerceIn(0, 255)
                onChange(Color(red / 255f, green / 255f, newBlue / 255f))
            },
        )
    }
}

@Composable
private fun PickerSlider(
    label: String,
    valueLabel: String,
    fraction: Float,
    trackBrush: Brush,
    onFractionChange: (Float) -> Unit,
) {
    val currentOnFractionChange = rememberUpdatedState(onFractionChange)

    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = label,
                color = OrionColors.TextPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
            )
            Text(
                text = valueLabel,
                color = OrionColors.TextSecondary,
                fontSize = 13.sp,
            )
        }
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(30.dp)
                .pointerInput(Unit) {
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        down.consume()
                        val width = size.width.coerceAtLeast(1).toFloat()
                        currentOnFractionChange.value((down.position.x / width).coerceIn(0f, 1f))
                        drag(down.id) { change ->
                            change.consume()
                            currentOnFractionChange.value((change.position.x / width).coerceIn(0f, 1f))
                        }
                    }
                },
        ) {
            val trackHeight = 8.dp.toPx()
            val top = (size.height - trackHeight) / 2f
            drawRoundRect(
                brush = trackBrush,
                topLeft = Offset(0f, top),
                size = Size(size.width, trackHeight),
                cornerRadius = CornerRadius(trackHeight / 2f, trackHeight / 2f),
            )
            val thumbRadius = 9.dp.toPx()
            val x = fraction.coerceIn(0f, 1f) * (size.width - thumbRadius * 2f) + thumbRadius
            val center = Offset(x, size.height / 2f)
            drawCircle(
                color = Color.Black.copy(alpha = 0.5f),
                radius = thumbRadius + 2.dp.toPx(),
                center = center,
            )
            drawCircle(color = Color.White, radius = thumbRadius, center = center)
        }
    }
}

private fun parsePickerColor(raw: String): Color? {
    val clean = raw.trim().removePrefix("#").uppercase(Locale.US)
    if (clean.length != 6) return null
    if (clean.any { it !in '0'..'9' && it !in 'A'..'F' }) return null
    return try {
        Color(AndroidColor.parseColor("#$clean"))
    } catch (_: Exception) {
        null
    }
}

private fun colorToHex(color: Color): String =
    String.format(Locale.US, "%06X", color.toArgb() and 0xFFFFFF)

private fun colorToHsv(color: Color): FloatArray {
    val hsv = FloatArray(3)
    AndroidColor.colorToHSV(color.toArgb(), hsv)
    return hsv
}

private fun hsvToColor(hue: Float, saturation: Float, value: Float): Color {
    val h = ((hue % 360f) + 360f) % 360f
    val s = saturation.coerceIn(0f, 1f)
    val v = value.coerceIn(0f, 1f)
    return Color(AndroidColor.HSVToColor(floatArrayOf(h, s, v)))
}
