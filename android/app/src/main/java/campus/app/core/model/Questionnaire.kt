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
    /** 身份页的说明文字：学校和学院为什么已经填好。 */
    val identityHint: String? = null,
) {
    fun question(questionId: String): QuestionnaireQuestion? = questions.firstOrNull { it.id == questionId }
}
