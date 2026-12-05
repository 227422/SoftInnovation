package campus.app.feature.detail

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NoticeBodyParserTest {

    @Test
    fun `正文首行与大标题仅空白差异时自动消重`() {
        val blocks = NoticeBodyParser.parse(
            body = "中南大学第十九届“升华杯”竞赛\n人文学院拟推荐名单公示\n公示时间：3月11日。",
            title = "中南大学第十九届 “升华杯”竞赛",
        )
        assertEquals(
            listOf(
                BodyBlock.Paragraph("人文学院拟推荐名单公示"),
                BodyBlock.Paragraph("公示时间：3月11日。"),
            ),
            blocks,
        )
    }

    @Test
    fun `连续制表符行解析为表格块并补齐缺列`() {
        val body = listOf(
            "现将名单公示如下：",
            "序号\t项目名称\t负责人\t分数",
            "1\t文暖桑榆\t罗惟\t91.4",
            "\t清辉照古\t袁昕月",
            "如有异议请联系学院团委。",
        ).joinToString("\n")

        val blocks = NoticeBodyParser.parse(body, title = "名单公示")
        assertEquals(3, blocks.size)
        assertEquals(BodyBlock.Paragraph("现将名单公示如下："), blocks[0])
        val table = blocks[1] as BodyBlock.Table
        assertEquals(listOf("序号", "项目名称", "负责人", "分数"), table.headers)
        assertEquals(
            listOf(
                listOf("1", "文暖桑榆", "罗惟", "91.4"),
                listOf("", "清辉照古", "袁昕月", ""),
            ),
            table.rows,
        )
        assertEquals(BodyBlock.Paragraph("如有异议请联系学院团委。"), blocks[2])
    }

    @Test
    fun `孤立单行制表符不误判为表格且识别中文小标题`() {
        val body = listOf(
            "一、参赛对象",
            "面向全体在读本科生。",
            "联系人\t李老师",
            "1、本条太长而且带句号所以不算小标题。",
        ).joinToString("\n")

        val blocks = NoticeBodyParser.parse(body)
        assertEquals(
            listOf(
                BodyBlock.Heading("一、参赛对象"),
                BodyBlock.Paragraph("面向全体在读本科生。"),
                BodyBlock.Paragraph("联系人 · 李老师"),
                BodyBlock.Paragraph("1、本条太长而且带句号所以不算小标题。"),
            ),
            blocks,
        )
    }

    @Test
    fun `空正文返回空列表`() {
        assertTrue(NoticeBodyParser.parse("   \n\t  ").isEmpty())
    }
}
