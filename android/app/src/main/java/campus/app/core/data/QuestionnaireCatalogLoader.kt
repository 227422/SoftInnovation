package campus.app.core.data

import android.content.Context
import campus.app.core.model.QuestionnaireCatalog
import campus.app.core.model.QuestionnaireOption
import campus.app.core.model.QuestionnaireQuestion
import campus.app.core.network.JsonKit
import campus.app.core.network.array
import campus.app.core.network.obj
import campus.app.core.network.str
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * 读取随包附带的问卷题库（`assets/questionnaire/catalog.json`）。
 *
 * 题库与安卓同源：改题只改这一份 JSON。服务端只校验"题目和选项是否有效"，
 * 不会因为前端漏了一题就补默认值。
 */
object QuestionnaireCatalogLoader {

    private const val PATH = "questionnaire/catalog.json"

    /** 演示包专用：没有后端，题库随包附带。 */
    fun load(context: Context): QuestionnaireCatalog =
        parse(context.assets.open(PATH).bufferedReader().use { it.readText() })

    /** 正式包从 `/v1/catalog/questionnaire` 拿同一份内容解析。 */
    fun parse(text: String): QuestionnaireCatalog {
        val root = JsonKit.parseObject(text) ?: error("问卷题库无法解析")
        val questions = root.array("questions").mapNotNull { item ->
            val question = item as? JsonObject ?: return@mapNotNull null
            if (question.str("mode") == "text") return@mapNotNull null
            QuestionnaireQuestion(
                id = question.str("id") ?: return@mapNotNull null,
                text = question.str("text").orEmpty(),
                single = question.str("mode") == "single",
                exclusive = question.array("exclusive")
                    .mapNotNull { (it as? JsonPrimitive)?.content }
                    .toSet(),
                options = question.array("options").mapNotNull { raw ->
                    val option = raw as? JsonObject ?: return@mapNotNull null
                    QuestionnaireOption(
                        id = option.str("id") ?: return@mapNotNull null,
                        label = option.str("label")?.takeIf { it.isNotBlank() },
                        text = option.str("text").orEmpty(),
                    )
                },
                hint = question.str("hint"),
            )
        }
        val signature = root.array("questions")
            .mapNotNull { it as? JsonObject }
            .firstOrNull { it.str("mode") == "text" }
        val intro = root.obj("intro")
        return QuestionnaireCatalog(
            version = root.str("version")?.toIntOrNull() ?: 1,
            preambleTitle = intro?.str("preamble_title") ?: "写在前面",
            preamble = intro?.str("preamble").orEmpty(),
            instructions = intro?.str("instructions").orEmpty(),
            questions = questions,
            signatureText = signature?.str("text") ?: "写一个个性签名吧！",
            signatureHint = signature?.str("hint"),
            signatureExample = signature?.str("example"),
            signatureMaxLength = signature?.str("max_length")?.toIntOrNull()
                ?: campus.app.core.model.SignatureRules.MAX_CODE_POINTS,
            identityHint = intro?.str("identity_hint"),
        )
    }
}
