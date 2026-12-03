"""Student-facing topics after admission. Subject rules follow the notice-decisions classifier."""
import re
from typing import Literal, get_args

from .competitions import recognize
from .product_context import reading_text

StudentCategory = Literal['competition', 'further_study', 'employment', 'daily']
CATEGORIES = get_args(StudentCategory)
CATEGORY_VERSION = '1.0'

_SUBJECTS = {
    "competition": re.compile(
        r"竞赛|比赛|大赛|赛事|选拔赛|挑战赛|锦标赛|联赛|邀请赛|决赛|初赛|复赛|预赛|"
        r"田径运动会|运动会.{0,10}(?:报名|赛程|成绩|代表队)|辩论赛|擂台赛|技能比武|程序设计天梯赛|挑战杯|蓝桥杯|数学建模|数模国赛|"
        r"ICPC|CCPC|ACM[/\-]ICPC|NECCS|RoboMaster", re.I),
    "aid": re.compile(
        r"奖[助学]金|奖助|助学金|助学贷|助学岗|勤工[助俭]学|勤助(?:岗|工资)|资助政策|"
        r"(?:学生|毕业生|本科生|研究生|新生|留学生).{0,5}(?:资助|补助)|学费(?:补偿|减免|补助)|"
        r"经济困难|困难(?:学生)?(?:认定|补助|补贴|补偿|帮扶)|临时困难|绿色通道|"
        r"奖励金|获助学生|受助学生|学生奖|研究生奖|本科生奖|优秀毕业生|三好学生|[评争]先评优|评奖|评优|"
        r"优秀(?:本科)?(?:毕业)?论文.{0,10}(?:获奖|评选|获评|推荐)|获评.{0,14}优秀(?:本科)?毕业论文|优秀学业奖|学业奖|先进班集体|优秀(?:学子|学生|班集体|团员|共青团员|团干)|五四(?:红旗|评选|表彰)|"
        r"优秀(?:本科)?毕业(?:论文|设计).{0,10}(?:推荐|评选)|励志奖|求职(?:创业)?补贴"),
    "further_study": re.compile(
        r"推免|保研|推荐免试|同等学力.{0,12}(?:复试|加试)|招生(?:宣讲|咨询|开放日)|(?:硕士|博士|研究生).{0,16}考核及录取|免试(?:攻读|研究生)|考研|研考|研招|考博|直博|硕博连读|"
        r"(?:研究生|硕士|博士|MBA|MPA|MPAcc|博士生|硕士生).{0,10}(?:招[考生]|复试|调剂|拟录取|报考|招生|入学考试|招生考核|考核工作|申请考核)|"
        r"(?:招[收录]|报考|录取|调剂|攻读).{0,12}(?:硕士|博士|研究生)|夏令营|"
        r"留学|访学|交换生|交换(?:学习|项目|计划)|交流生|"
        r"(?:出国|出境|海外|境外|赴外|赴港|赴台|国际|港澳台|寒暑假|短期|学期).{0,20}"
        r"(?:交流|研修|研习|交换|研学|联合培养|暑期学校)|(?:交流|交换)(?:学习|项目)|"
        r"国际合作培养|赴(?:国外|境外|海外).{0,14}(?:学习|交流|交换)|国家公派|公派出国|国际组织人才培养|联合培养(?:硕士|博士)", re.I),
    "employment": re.compile(
        r"毕业生.{0,8}(?:招聘|招考)|(?:招聘|录用).{0,10}毕业生|就业|求职|校招|[春秋]招|校园招聘|招聘会|招聘(?:简章|信息)|双选会|招聘宣讲|"
        r"实习(?:项目|生|岗|招[募聘]|招聘|计划|机会|岗位|申请|就业)|(?:暑期|寒假|企业|专业|校外|生产|毕业)实习|"
        r"招聘实习|见习(?:生|岗)|毕业(?:生去向|去向登记|派遣)|(?:就业|三方)协议|"
        r"职业(?:生涯|规划|发展)|选调.{0,10}毕业生|选聘.{0,12}兼职|选调生|定向选调|公务员招(?:录|考)|三支一扶|西部计划"),
    "research": re.compile(
        r"科研(?:项目|训练|实践|立项|课题|团队|助理|实训|计划|实习)|研究(?:训练|课题|项目|团队)|"
        r"创新(?:创业)?(?:训练|实践|培育)(?:计划|项目)|创新创业(?:训练|项目)|"
        r"(?:学生|本科生)(?:科技)?创新(?:项目|课题)|大学生创新性实验|大创(?:项目|计划|立项|申报|结题)|"
        r"创新性实验计划|开放(?:课题|基金)|(?:实验室|科研)课题|开放实验课题|(?:课题组|实验室).{0,22}(?:招募|招收|招聘|纳新|招新|招生|遴选)|"
        r"(?:加入|进入|招募).{0,16}(?:课题组|科研|实验室)|学术研究基金|科研立项|"
        r"(?:SRTP|SRT|SRIP|URTP|SITP)\b", re.I),
    "daily": re.compile(
        r"专业实践|开题(?:报告|答辩)|创业.{0,12}(?:对接活动|实践活动)|选课|退课|补选|停课|调课|补课|课表|开课|开学|放假|寒假|暑假|教学安排|教学日历|"
        r"成绩(?:单|查询|复核)|学分认定|学分转换|考试|补考|缓考|重修|免修|四六级|四、六级|"
        r"学位(?:申请|授予|答辩)|毕业(?:论文|设计|答辩|典礼|资格|审核|证书)|学籍|学费|"
        r"学年注册|报到|转(?:换)?专业|跨专业|专业分流|大类分流|辅修|微专业|培养方案|"
        r"人才培养项目|创新创业人才项目|科创班|实[验试]班|培养班|图像采集|图书馆|体(?:测|质(?:健康(?:标准)?)?测试|质健康标准)|体育测试|军训|征兵|"
        r"宿舍|学生公寓|食堂|停水|停电|供暖|班车|校车|校园(?:网|卡|跑)|"
        r"社团|招新|学生会|志愿者|志愿服务|心理普测|心理健康|社会实践|团日活动|"
        r"寒招|开学典礼|运动会|学生干部|新生入学|研学|讲座|报告会|论坛|培训班|活动场地|"
        r"学生证|学生医保|医疗保险|返校|离校|迎新|入党积极分子|毕业季"),
}


def _topic(text: str) -> str | None:
    # Material requirements are often attached to the core subject in a subtitle.
    focus = re.split(r"[(（]附|附[：:]|申请材料[：:]|所需材料[：:]|(?:须|需)提交.{0,4}(?:以下|下列)", text, 1)[0]
    # A helper recruited for a competition, or a spectator invited to observe
    # one, is doing a different activity from an entrant.
    if re.search(r"志愿者.{0,8}(?:招募|报名)|(?:招募|征集).{0,12}志愿者|竞赛观摩", focus):
        return "daily"
    if re.search(r"(?:资助|补助).{0,10}(?:学生|本科生).{0,12}(?:出国|出境)|(?:交流|留学|出国).{0,8}(?:资助|补助).{0,4}(?:申请|申报|评审)|出国.{0,4}资助管理", focus):
        return "aid"
    for category, pattern in _SUBJECTS.items():
        if pattern.search(focus):
            return category
    return None


def student_category(payload, admission, contest_hint=None):
    if admission != 'eligible':
        return None
    title = reading_text(payload.get('title') or '')
    topic = _topic(title)
    if not topic:
        hint = contest_hint if contest_hint is not None else recognize(title, payload.get('content'))
        if hint.get('status') in ('matched', 'ambiguous') or hint.get('candidates'):
            topic = 'competition'
    if not topic and payload.get('body_status') != 'title_only':
        for clause in re.split(r'[。；;！？!?\n]+', payload.get('content') or ''):
            if re.search(r'申请材料|证明材料|获奖证书|有助于?|旨在|为进一步|作为.{0,6}依据|背景', clause):
                continue
            topic = _topic(reading_text(clause))
            if topic:
                break
    return topic if topic in ('competition', 'further_study', 'employment') else 'daily'
