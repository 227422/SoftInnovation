package campus.app.core.model

/**
 * 问卷答案：与服务端 `/v2/me/questionnaire` 的读写格式一一对应。
 *
 * 八题里 q1–q7 是多选（单选也是单元素数组），q8 是签名。
 * 空数组表示"这题没答"，不是"都不感兴趣"。
 */
data class QuestionnaireAnswers(
    val questionnaireVersion: Int = 1,
    val answers: Map<String, List<String>> = emptyMap(),
    val signature: String? = null,
    val version: Long = 0L,
) {
    fun selected(questionId: String): List<String> = answers[questionId].orEmpty()

    /** “暂不需要”是关闭订阅的选项。 */
    val subscribedCategoryCount: Int
        get() = selected("q2").count { it != "q2_7" }

    /** 一个问题都没答、也没写签名：用来判断"首次进入时的全跳过"。 */
    fun isBlank(): Boolean = answers.values.all { it.isEmpty() } && signature.isNullOrBlank()
}

/**
 * 一次保存。[signatureSpecified] 区分"没动签名"和"清空签名"：
 * 前者省略字段，后者显式传 null。
 */
data class QuestionnaireSave(
    val questionnaireVersion: Int,
    val answers: Map<String, List<String>>,
    val signature: String?,
    val signatureSpecified: Boolean = true,
    val expectedVersion: Long,
)

data class QuestionnaireOption(
    val id: String,
    /** 选项前的大标签，用来一眼扫出方向；题库没给就只显示正文。 */
    val label: String? = null,
    val text: String,
)

data class QuestionnaireQuestion(
    val id: String,
    val text: String,
    val single: Boolean,
    val exclusive: Set<String>,
    val options: List<QuestionnaireOption>,
    val hint: String? = null,
)

/**
 * 个性签名规范化与校验，与后端 `questionnaire/schemas.py` 保持完全一致：
 * - 仅去除契约规定的 25 个 Unicode White_Space 首尾空白（不包含 U+001C–001F）；
 * - 不折叠内部空白，不做 Unicode 归一化；
 * - 按 Unicode 码点计数，最多 60 个（不按 UTF-16 单元数计数，不截断代理对）；
 * - 去首尾空白后为空则规范化为 null。
 */
object SignatureRules {
    const val MAX_CODE_POINTS: Int = 60

    private val UNICODE_WHITE_SPACE: Set<Int> = setOf(
        0x0009, 0x000A, 0x000B, 0x000C, 0x000D,
        0x0020, 0x0085, 0x00A0, 0x1680,
        0x2000, 0x2001, 0x2002, 0x2003, 0x2004,
        0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200A,
        0x2028, 0x2029, 0x202F, 0x205F, 0x3000,
    )

    fun isContractWhitespace(codePoint: Int): Boolean = codePoint in UNICODE_WHITE_SPACE

    fun trimWhitespace(raw: String): String {
        var start = 0
        val len = raw.length
        while (start < len) {
            val cp = raw.codePointAt(start)
            if (!isContractWhitespace(cp)) break
            start += Character.charCount(cp)
        }
        var end = len
        while (end > start) {
            val cp = raw.codePointBefore(end)
            if (!isContractWhitespace(cp)) break
            end -= Character.charCount(cp)
        }
        return raw.substring(start, end)
    }

    fun codePointCount(value: String): Int = value.codePointCount(0, value.length)

    fun normalizeOrNull(raw: String?): String? {
        if (raw == null) return null
        val trimmed = trimWhitespace(raw)
        return trimmed.ifEmpty { null }
    }

    fun validate(raw: String?, maxCodePoints: Int = MAX_CODE_POINTS): SignatureValidation {
        val normalized = normalizeOrNull(raw)
        val count = normalized?.let { codePointCount(it) } ?: 0
        return SignatureValidation(
            normalized = normalized,
            codePoints = count,
            maxCodePoints = maxCodePoints,
            valid = count <= maxCodePoints,
        )
    }
}

data class SignatureValidation(
    val normalized: String?,
    val codePoints: Int,
    val maxCodePoints: Int = SignatureRules.MAX_CODE_POINTS,
    val valid: Boolean,
)

/** 跨页面保留的问卷草稿（例如遇 422 profile_incomplete 去补学籍后再返回继续提交）。 */
data class QuestionnaireDraft(
    val questionnaireVersion: Int,
    val version: Long,
    val answers: Map<String, List<String>>,
    val signature: String,
    val initialSignature: String,
    val step: Int,
)

/** 随 APK 打包的问卷题库，离线也能完整作答。 */
data class QuestionnaireCatalog(
    val version: Int,
    /** 问卷前的介绍页：标题与正文（正文暂为占位，等创作者提供）。 */
    val preambleTitle: String,
    val preamble: String,
    val instructions: String,
    val questions: List<QuestionnaireQuestion>,
    val signatureText: String,
    val signatureHint: String?,
    val signatureExample: String?,
    val signatureMaxLength: Int = SignatureRules.MAX_CODE_POINTS,
    /** 身份页的说明文字：学校和学院为什么已经填好。 */
    val identityHint: String? = null,
) {
    fun question(questionId: String): QuestionnaireQuestion? = questions.firstOrNull { it.id == questionId }
}
