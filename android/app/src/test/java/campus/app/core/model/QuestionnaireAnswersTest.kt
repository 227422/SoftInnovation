package campus.app.core.model

import org.junit.Assert.assertEquals
import org.junit.Test

class QuestionnaireAnswersTest {
    @Test
    fun `订阅计数只包含已选通知类别`() {
        fun count(vararg selections: String) =
            QuestionnaireAnswers(answers = mapOf("q2" to selections.toList())).subscribedCategoryCount

        assertEquals(0, count())
        assertEquals(0, count("q2_7"))
        assertEquals(2, count("q2_3", "q2_6"))
        assertEquals(4, count("q2_1", "q2_3", "q2_4", "q2_6"))
    }
}
