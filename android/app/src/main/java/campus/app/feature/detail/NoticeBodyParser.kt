package campus.app.feature.detail

/**
 * 通知正文结构化块：把纯文本正文拆成小标题、普通段落和制表符表格，
 * 供详情页用清晰的段距与表格/卡片视图展示。
 */
sealed interface BodyBlock {
    data class Heading(val text: String) : BodyBlock

    data class Paragraph(val text: String) : BodyBlock

    data class Table(
        val headers: List<String>,
        val rows: List<List<String>>,
    ) : BodyBlock
}

object NoticeBodyParser {

    private val SECTION_HEADING = Regex(
        """^([一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[）)]|\d+[、])""",
    )
    private val SENTENCE_END = setOf('。', '！', '？', '；', '.', '!', '?')

    fun parse(body: String, title: String = ""): List<BodyBlock> {
        if (body.isBlank()) return emptyList()

        val lines = body
            .split('\n')
            .map { raw ->
                val withoutCr = raw.trimEnd('\r')
                if ('\t' in withoutCr) withoutCr else withoutCr.trim()
            }
            .filter { it.isNotBlank() }
            .toMutableList()

        if (lines.isEmpty()) return emptyList()

        // 官网正文首行常把页面大标题原样再写一遍；完全重复时自动去掉，减少阅读干扰。
        if ('\t' !in lines.first() && title.isNotBlank() &&
            normalizeForCompare(lines.first()) == normalizeForCompare(title)
        ) {
            lines.removeAt(0)
        }

        val blocks = mutableListOf<BodyBlock>()
        var i = 0
        while (i < lines.size) {
            if ('\t' in lines[i]) {
                val start = i
                while (i < lines.size && '\t' in lines[i]) {
                    i += 1
                }
                val tableLines = lines.subList(start, i)
                if (tableLines.size >= 2) {
                    val rawRows = tableLines.map { row -> row.split('\t').map { it.trim() } }
                    val colCount = rawRows.maxOf { it.size }
                    val padded = rawRows.map { row -> List(colCount) { idx -> row.getOrElse(idx) { "" } } }
                    val headers = padded.first().mapIndexed { idx, cell ->
                        cell.ifBlank { "列${idx + 1}" }
                    }
                    val dataRows = padded.drop(1).filter { row -> row.any { it.isNotBlank() } }
                    if (dataRows.isNotEmpty()) {
                        blocks += BodyBlock.Table(headers = headers, rows = dataRows)
                    } else {
                        val fallback = headers.joinToString(" · ")
                        if (fallback.isNotBlank()) blocks += BodyBlock.Paragraph(fallback)
                    }
                } else {
                    val joined = tableLines.first()
                        .split('\t')
                        .map { it.trim() }
                        .filter { it.isNotEmpty() }
                        .joinToString(" · ")
                    if (joined.isNotEmpty()) blocks += BodyBlock.Paragraph(joined)
                }
            } else {
                val line = lines[i]
                blocks += if (isHeading(line)) {
                    BodyBlock.Heading(line)
                } else {
                    BodyBlock.Paragraph(line)
                }
                i += 1
            }
        }
        return blocks
    }

    private fun normalizeForCompare(text: String): String =
        text.filterNot { it.isWhitespace() }

    private fun isHeading(line: String): Boolean =
        line.length in 2..32 &&
            SECTION_HEADING.containsMatchIn(line) &&
            line.last() !in SENTENCE_END
}
