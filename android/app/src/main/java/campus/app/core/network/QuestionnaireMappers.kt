package campus.app.core.network

import campus.app.core.model.QuestionnaireAnswers
import kotlinx.serialization.json.JsonObject

/** 问卷读写响应：`{questionnaire_version, version, answers, signature}`。 */
object QuestionnaireMappers {

    fun answers(o: JsonObject): QuestionnaireAnswers {
        val raw = o.obj("answers")
        val parsed = if (raw == null) {
            emptyMap()
        } else {
            raw.keys.associateWith { key -> raw.strList(key) }
        }
        return QuestionnaireAnswers(
            questionnaireVersion = o.int("questionnaire_version") ?: 1,
            answers = parsed,
            signature = o.str("signature"),
            version = o.long("version") ?: 0L,
        )
    }
}
