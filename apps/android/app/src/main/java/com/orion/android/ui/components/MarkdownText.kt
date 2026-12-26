package com.orion.android.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.ClickableText
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.ui.theme.OrionColors

private sealed interface MdBlock {
    data class Paragraph(val text: String) : MdBlock
    data class Heading(val level: Int, val text: String) : MdBlock
    data class Bullet(val text: String, val indent: Int) : MdBlock
    data class Numbered(val marker: String, val text: String, val indent: Int) : MdBlock
    data class Code(val language: String, val code: String) : MdBlock
    data class Quote(val text: String) : MdBlock
    data class Table(val rows: List<List<String>>) : MdBlock
    data object Divider : MdBlock
}

private sealed interface InlineNode {
    data class Plain(val text: String) : InlineNode
    data class Styled(val style: InlineStyle, val children: List<InlineNode>) : InlineNode
    data class Code(val text: String) : InlineNode
    data class Link(val label: String, val url: String) : InlineNode
    data object LineBreak : InlineNode
}

private enum class InlineStyle { BOLD, ITALIC, STRIKE }

private val headingRegex = Regex("^(#{1,6})\\s+(.*)$")
private val bulletRegex = Regex("^(\\s*)[-*+]\\s+(.*)$")
private val numberedRegex = Regex("^(\\s*)(\\d+)[.)]\\s+(.*)$")
private val tableSeparatorCell = Regex("^:?-{1,}:?$")
private val dividerRegex = Regex("^([-*_])(\\s*\\1){2,}\\s*$")

/** Lightweight Markdown renderer for chat messages (no WebView / external dependency). */
@Composable
fun MarkdownText(
    content: String,
    modifier: Modifier = Modifier,
) {
    val blocks = remember(content) { parseMarkdownBlocks(content) }
    val bodyStyle = TextStyle(
        color = OrionColors.TextPrimary,
        fontSize = 15.sp,
        lineHeight = 22.sp,
    )

    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        blocks.forEach { block ->
            when (block) {
                is MdBlock.Paragraph -> MarkdownInlineText(block.text, bodyStyle)

                is MdBlock.Heading -> {
                    val size = when (block.level) {
                        1 -> 20.sp
                        2 -> 18.sp
                        3 -> 16.5.sp
                        else -> 15.5.sp
                    }
                    MarkdownInlineText(
                        text = block.text,
                        style = TextStyle(
                            color = OrionColors.TextPrimary,
                            fontSize = size,
                            lineHeight = size * 1.35f,
                            fontWeight = FontWeight.Bold,
                        ),
                    )
                }

                is MdBlock.Bullet -> {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = (block.indent.coerceAtMost(4) * 12).dp),
                    ) {
                        Text(
                            text = "•",
                            color = OrionColors.TextSecondary,
                            fontSize = 15.sp,
                            lineHeight = 22.sp,
                            modifier = Modifier.width(16.dp),
                        )
                        MarkdownInlineText(
                            text = block.text,
                            style = bodyStyle,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }

                is MdBlock.Numbered -> {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = (block.indent.coerceAtMost(4) * 12).dp),
                    ) {
                        Text(
                            text = block.marker,
                            color = OrionColors.TextSecondary,
                            fontSize = 15.sp,
                            lineHeight = 22.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.width(28.dp),
                        )
                        MarkdownInlineText(
                            text = block.text,
                            style = bodyStyle,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }

                is MdBlock.Code -> {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(androidx.compose.foundation.shape.RoundedCornerShape(10.dp))
                            .background(OrionColors.Black.copy(alpha = 0.55f))
                            .border(
                                width = 1.dp,
                                color = OrionColors.PillBorder,
                                shape = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
                            )
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                    ) {
                        if (block.language.isNotBlank()) {
                            Text(
                                text = block.language.lowercase(),
                                color = OrionColors.TextMuted,
                                fontSize = 10.sp,
                                fontWeight = FontWeight.SemiBold,
                                fontFamily = FontFamily.Monospace,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                        }
                        Text(
                            text = block.code,
                            color = Color(0xFFE8E8F0),
                            fontSize = 12.5.sp,
                            lineHeight = 18.sp,
                            fontFamily = FontFamily.Monospace,
                        )
                    }
                }

                is MdBlock.Quote -> {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(IntrinsicSize.Min),
                    ) {
                        Box(
                            modifier = Modifier
                                .width(3.dp)
                                .fillMaxHeight()
                                .background(OrionColors.PillBorder),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        MarkdownInlineText(
                            text = block.text,
                            style = bodyStyle.copy(color = OrionColors.TextSecondary),
                            modifier = Modifier.weight(1f),
                        )
                    }
                }

                is MdBlock.Table -> {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(androidx.compose.foundation.shape.RoundedCornerShape(10.dp))
                            .background(OrionColors.Black.copy(alpha = 0.35f))
                            .border(
                                width = 1.dp,
                                color = OrionColors.PillBorder,
                                shape = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
                            )
                            .padding(horizontal = 8.dp, vertical = 6.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        block.rows.forEachIndexed { index, row ->
                            MarkdownInlineText(
                                text = row.joinToString("  │  "),
                                style = TextStyle(
                                    color = if (index == 0) OrionColors.TextPrimary else OrionColors.TextSecondary,
                                    fontSize = 12.sp,
                                    lineHeight = 17.sp,
                                    fontWeight = if (index == 0) FontWeight.SemiBold else FontWeight.Normal,
                                    fontFamily = FontFamily.Monospace,
                                ),
                            )
                        }
                    }
                }

                MdBlock.Divider -> {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 2.dp)
                            .height(1.dp)
                            .background(OrionColors.Divider),
                    )
                }
            }
        }
    }
}

@Suppress("DEPRECATION")
@Composable
private fun MarkdownInlineText(
    text: String,
    style: TextStyle,
    modifier: Modifier = Modifier,
) {
    val uriHandler = LocalUriHandler.current
    val annotated = remember(text) { buildInlineAnnotatedString(text) }

    ClickableText(
        text = annotated,
        style = style,
        modifier = modifier,
        onClick = { offset ->
            annotated
                .getStringAnnotations(tag = "URL", start = offset, end = offset)
                .firstOrNull()
                ?.item
                ?.takeIf { it.isNotBlank() }
                ?.let { url -> runCatching { uriHandler.openUri(url) } }
        },
    )
}

private fun parseMarkdownBlocks(source: String): List<MdBlock> {
    val lines = source.replace("\r\n", "\n").replace('\r', '\n').split('\n')
    val blocks = mutableListOf<MdBlock>()
    val paragraph = mutableListOf<String>()

    fun flushParagraph() {
        if (paragraph.isNotEmpty()) {
            blocks.add(MdBlock.Paragraph(paragraph.joinToString("\n")))
            paragraph.clear()
        }
    }

    var i = 0
    while (i < lines.size) {
        val line = lines[i]
        val trimmed = line.trim()

        if (trimmed.isEmpty()) {
            flushParagraph()
            i++
            continue
        }

        if (trimmed.startsWith("```")) {
            flushParagraph()
            val language = trimmed.removePrefix("```").trim()
            val code = mutableListOf<String>()
            i++
            while (i < lines.size && !lines[i].trim().startsWith("```")) {
                code.add(lines[i])
                i++
            }
            if (i < lines.size) i++
            blocks.add(MdBlock.Code(language, code.joinToString("\n")))
            continue
        }

        val heading = headingRegex.matchEntire(trimmed)
        if (heading != null) {
            flushParagraph()
            blocks.add(MdBlock.Heading(heading.groupValues[1].length, heading.groupValues[2].trim()))
            i++
            continue
        }

        if (dividerRegex.matches(trimmed)) {
            flushParagraph()
            blocks.add(MdBlock.Divider)
            i++
            continue
        }

        if (trimmed.startsWith(">")) {
            flushParagraph()
            val quoteLines = mutableListOf<String>()
            while (i < lines.size && lines[i].trim().startsWith(">")) {
                val content = lines[i].trim().removePrefix(">").trimStart()
                quoteLines.add(content)
                i++
            }
            blocks.add(MdBlock.Quote(quoteLines.joinToString("\n")))
            continue
        }

        val bullet = bulletRegex.matchEntire(line)
        if (bullet != null) {
            flushParagraph()
            blocks.add(MdBlock.Bullet(bullet.groupValues[2].trim(), bullet.groupValues[1].length / 2))
            i++
            continue
        }

        val numbered = numberedRegex.matchEntire(line)
        if (numbered != null) {
            flushParagraph()
            blocks.add(
                MdBlock.Numbered(
                    marker = numbered.groupValues[2] + ".",
                    text = numbered.groupValues[3].trim(),
                    indent = numbered.groupValues[1].length / 2,
                ),
            )
            i++
            continue
        }

        if (trimmed.startsWith("|") && trimmed.endsWith("|") && trimmed.length > 1) {
            flushParagraph()
            val tableLines = mutableListOf<String>()
            while (i < lines.size) {
                val candidate = lines[i].trim()
                if (!candidate.startsWith("|") || !candidate.endsWith("|") || candidate.length <= 1) break
                tableLines.add(candidate)
                i++
            }
            val rows = tableLines.map { row ->
                row.removePrefix("|").removeSuffix("|").split("|").map { it.trim() }
            }.filterNot { row ->
                row.isNotEmpty() && row.all { tableSeparatorCell.matches(it) }
            }
            if (rows.isEmpty()) {
                blocks.add(MdBlock.Paragraph(tableLines.joinToString("\n")))
            } else {
                blocks.add(MdBlock.Table(rows))
            }
            continue
        }

        paragraph.add(line.trimEnd())
        i++
    }

    flushParagraph()
    return blocks
}

private fun buildInlineAnnotatedString(text: String): AnnotatedString {
    val nodes = parseInline(text)
    return buildAnnotatedString {
        appendInlineNodes(this, nodes)
    }
}

private fun appendInlineNodes(
    builder: AnnotatedString.Builder,
    nodes: List<InlineNode>,
) {
    nodes.forEach { node ->
        when (node) {
            is InlineNode.Plain -> builder.append(node.text)
            is InlineNode.LineBreak -> builder.append('\n')
            is InlineNode.Code -> {
                builder.withStyle(
                    SpanStyle(
                        fontFamily = FontFamily.Monospace,
                        fontSize = 13.5.sp,
                        color = OrionColors.Medium,
                        background = OrionColors.PillBg,
                    ),
                ) {
                    append(node.text)
                }
            }
            is InlineNode.Link -> {
                builder.pushStringAnnotation(tag = "URL", annotation = node.url)
                builder.withStyle(
                    SpanStyle(
                        color = OrionColors.UpgradeAccent,
                        textDecoration = TextDecoration.Underline,
                    ),
                ) {
                    append(node.label)
                }
                builder.pop()
            }
            is InlineNode.Styled -> {
                val style = when (node.style) {
                    InlineStyle.BOLD -> SpanStyle(fontWeight = FontWeight.Bold)
                    InlineStyle.ITALIC -> SpanStyle(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic)
                    InlineStyle.STRIKE -> SpanStyle(textDecoration = TextDecoration.LineThrough)
                }
                builder.withStyle(style) {
                    appendInlineNodes(this, node.children)
                }
            }
        }
    }
}

private fun parseInline(text: String): List<InlineNode> {
    val nodes = mutableListOf<InlineNode>()
    val plain = StringBuilder()

    fun flushPlain() {
        if (plain.isNotEmpty()) {
            nodes.add(InlineNode.Plain(plain.toString()))
            plain.clear()
        }
    }

    var i = 0
    while (i < text.length) {
        val ch = text[i]

        if (ch == '\\' && i + 1 < text.length) {
            plain.append(text[i + 1])
            i += 2
            continue
        }

        if (ch == '\n') {
            flushPlain()
            nodes.add(InlineNode.LineBreak)
            i++
            continue
        }

        // Inline code: `code`
        if (ch == '`') {
            val end = text.indexOf('`', i + 1)
            if (end > i + 1) {
                flushPlain()
                nodes.add(InlineNode.Code(text.substring(i + 1, end).replace("\n", " ")))
                i = end + 1
                continue
            }
        }

        // Markdown link: [label](url)
        if (ch == '[') {
            val labelEnd = text.indexOf(']', i + 1)
            if (labelEnd > i + 1 && labelEnd + 1 < text.length && text[labelEnd + 1] == '(') {
                val urlEnd = text.indexOf(')', labelEnd + 2)
                if (urlEnd > labelEnd + 2) {
                    val label = text.substring(i + 1, labelEnd)
                    val url = text.substring(labelEnd + 2, urlEnd).trim().trim('<', '>')
                    if (url.isNotBlank()) {
                        flushPlain()
                        nodes.add(InlineNode.Link(label = label, url = url))
                        i = urlEnd + 1
                        continue
                    }
                }
            }
        }

        // Bare URL: https://...
        if (text.startsWith("http://", i) || text.startsWith("https://", i)) {
            var end = i
            while (end < text.length && !text[end].isWhitespace() && text[end] != ')' && text[end] != ']') {
                end++
            }
            var url = text.substring(i, end)
            while (url.isNotEmpty() && url.last() in ".,;:!?") {
                url = url.dropLast(1)
            }
            if (url.length > 8) {
                flushPlain()
                nodes.add(InlineNode.Link(label = url, url = url))
                i += url.length
                continue
            }
        }

        // Bold: **text** or __text__
        if ((text.startsWith("**", i) || text.startsWith("__", i)) && i + 2 < text.length) {
            val marker = text.substring(i, i + 2)
            val end = text.indexOf(marker, i + 2)
            if (end > i + 2) {
                flushPlain()
                nodes.add(InlineNode.Styled(InlineStyle.BOLD, parseInline(text.substring(i + 2, end))))
                i = end + 2
                continue
            }
        }

        // Strikethrough: ~~text~~
        if (text.startsWith("~~", i) && i + 2 < text.length) {
            val end = text.indexOf("~~", i + 2)
            if (end > i + 2) {
                flushPlain()
                nodes.add(InlineNode.Styled(InlineStyle.STRIKE, parseInline(text.substring(i + 2, end))))
                i = end + 2
                continue
            }
        }

        // Italic: *text* or _text_
        if ((ch == '*' || ch == '_') && i + 1 < text.length && text[i + 1] != ch) {
            val end = text.indexOf(ch, i + 1)
            if (end > i + 1) {
                // Avoid treating snake_case identifiers as italics.
                val startsInsideWord = ch == '_' && i > 0 && text[i - 1].isLetterOrDigit()
                val endsInsideWord = ch == '_' && end + 1 < text.length && text[end + 1].isLetterOrDigit()
                if (!startsInsideWord && !endsInsideWord) {
                    flushPlain()
                    nodes.add(InlineNode.Styled(InlineStyle.ITALIC, parseInline(text.substring(i + 1, end))))
                    i = end + 1
                    continue
                }
            }
        }

        plain.append(ch)
        i++
    }

    flushPlain()
    return nodes
}
