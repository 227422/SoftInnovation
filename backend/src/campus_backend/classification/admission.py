"""模块三前两步：原文证据体检与学生准入。

两个判定都不看分类规则，也不依赖模型：

1. ``assess_evidence`` 只回答"这份原文够不够支撑判定"——缺正文、正文等于标题、
   标题只有"通知"这类泛称、正文要求看附件但附件文字没取到，都算证据不足。
2. ``assess_admission`` 先看是否能用证据确认只涉及职工或单位内部事务，再决定
   是 eligible、excluded 还是 review。排除需要正面证据，证据不足只送 review。

判定结果都带 reasons 与出处，便于维护者复核，也便于模块四、五拿同一份结论。
"""
import re

from .student_scope import assess_student_scope, student_evidence

VERSION = '1.1'
# 正文短于这个长度且没有附件文字，认为不足以判断事项与对象。
MIN_BODY_CHARS = 60
# 附件正文少于这个长度，视为"没读到附件"。
MIN_ATTACHMENT_CHARS = 40
# 正文已写到这个长度，事项本身说得清楚，附件只补细节，不再因缺附件送审。
ATTACHMENT_DEPENDENT_BODY = 200

_PLACEHOLDER_TITLE = re.compile(
    r'^(?:通知|公告|公示|通知公告|新闻|详情|更多|more|正文|内容|详细内容|点击查看)'
    r'[\s!！。.、,，:：]*$', re.I)
_ATTACHMENT_POINTER = re.compile(
    r'详见附件|见附件|名单附后|附件(?:中|里|内)?(?:的)?(?:名单|表格|文件|材料|内容)'
    r'|详情(?:请)?(?:见|查看)(?:附件|原文|pdf)|以附件为准')
# 只是把名单、成绩这类明细放进附件时，事项本身已在正文说清，缺附件不构成判定缺口。
_DETAIL_ONLY = re.compile(r'名单|结果|成绩|排序|序号|汇总表|统计表|明细|附件\s*\d')
_SENTENCE = re.compile(r'[^。；;！？!?\n]+')
_SPACE = re.compile(r'\s+')


def _flat(text):
    return _SPACE.sub('', str(text or ''))


def _title_echo(title, body):
    """正文只是标题（或"单位名 + 标题"）时的重复，实质内容并未取得。"""
    head, merged = _flat(title), _flat(body)
    if not head or not merged:
        return False
    if merged == head:
        return True
    return merged.endswith(head) and len(merged) - len(head) <= 30


def _attachment_text(payload):
    parts = []
    for segment in payload.get('segments') or []:
        if not isinstance(segment, dict) or not segment.get('asset_id'):
            continue
        if str(segment.get('location') or '') == 'html:body':
            continue
        text = str(segment.get('text') or '').strip()
        if text:
            parts.append(text)
    return ''.join(parts)


def _readable_body(payload):
    """title_only 是权限边界：上游即使残留正文也不当作事实。"""
    if str(payload.get('body_status') or '').lower() in ('title_only', 'unavailable', 'restricted', 'login_required'):
        return ''
    return str(payload.get('content') or '')


def _quote(text, limit=40):
    return str(text or '').strip()[:limit]


def _needs_attachment(body):
    """正文是否把判定所需内容整体推给了附件。

    只把名单、成绩这类明细放进附件的，事项本身仍可判断，不算缺口。
    """
    for sentence in _SENTENCE.findall(body):
        if _ATTACHMENT_POINTER.search(sentence) and not _DETAIL_ONLY.search(sentence):
            return True
    return False


def assess_evidence(payload):
    """判断原文证据是否足以支撑一次判定，不产出任何分类结论。"""
    title = str(payload.get('title') or '').strip()
    body = _readable_body(payload).strip()
    flat_body = _flat(body)
    gaps = []
    if not body:
        gaps.append({'code': 'no_body', 'detail': '仅有标题，正文未取得'})
    elif _title_echo(title, body):
        gaps.append({'code': 'no_body', 'detail': '正文与标题相同，实质内容未取得'})
    elif len(flat_body) < MIN_BODY_CHARS:
        gaps.append({'code': 'body_too_short', 'detail': f'正文仅{len(flat_body)}字，不足以判断事项与对象'})
    if _PLACEHOLDER_TITLE.match(title) and len(flat_body) < MIN_BODY_CHARS:
        # 标题取成栏目名时，正文够长仍可判定；正文也读不到才是损坏页面。
        gaps.append({'code': 'placeholder_title', 'detail': '标题只有"通知""公告"等泛称，事项不明'})
    if (body and len(flat_body) < ATTACHMENT_DEPENDENT_BODY and _needs_attachment(body)
            and len(_flat(_attachment_text(payload))) < MIN_ATTACHMENT_CHARS):
        gaps.append({'code': 'attachment_unread', 'detail': '正文要求查看附件，附件文字未取得'})
    evidence = []
    if title:
        evidence.append({'source': 'title', 'quote': _quote(title)})
    if body:
        evidence.append({'source': 'content', 'quote': _quote(body)})
    sufficient = not gaps
    reason = '正文可用于判定' if sufficient else '；'.join(gap['detail'] for gap in gaps)
    return {'status': 'sufficient' if sufficient else 'insufficient',
            'body_status': str(payload.get('body_status') or '').lower() or 'unknown',
            'gaps': gaps, 'reason': reason, 'evidence': evidence,
            'rules_version': VERSION}


def assess_admission(payload, *, evidence=None, scope=None):
    """在证据体检之上给出 eligible / excluded / review。

    排除要先于证据不足：标题已写明"职工出国手续"这类事项时，缺正文不影响
    "学生用不上"这个结论；反过来，缺正文也绝不推断为可以给学生看。
    """
    evidence = evidence or assess_evidence(payload)
    scope = scope or assess_student_scope({
        'title': str(payload.get('title') or ''),
        'content': _readable_body(payload),
        'body_status': 'title_only' if not _readable_body(payload).strip() else 'full',
    })
    if scope['status'] == 'excluded':
        return {'status': 'excluded', 'reason': scope['reason'], 'evidence': scope['evidence'],
                'sources': sorted({item['source'] for item in scope['evidence']}),
                'rules_version': VERSION}
    if evidence['status'] == 'insufficient':
        return {'status': 'review', 'reason': evidence['reason'], 'evidence': evidence['evidence'],
                'sources': [item['source'] for item in evidence['evidence']],
                'rules_version': VERSION}
    positive = student_evidence({'title': payload.get('title'), 'content': _readable_body(payload)})
    if not positive:
        return {'status': 'review', 'reason': '正文可读，但未找到明确学生对象或学生专属事务的证据',
                'evidence': evidence['evidence'],
                'sources': [item['source'] for item in evidence['evidence']],
                'rules_version': VERSION}
    return {'status': 'eligible', 'reason': '正文可用于判定，且有明确学生对象或学生专属事务证据',
            'evidence': positive,
            'sources': sorted({item['source'] for item in positive}),
            'rules_version': VERSION}


def summarize(rows):
    """按状态汇总一批判定，供离线巡检与规则回归使用。

    ``rows`` 每项含 ``status``（准入结论）与可选的 ``gaps``（证据缺口代码表）。
    """
    counts = {'eligible': 0, 'excluded': 0, 'review': 0}
    gaps = {}
    for row in rows:
        counts[row['status']] = counts.get(row['status'], 0) + 1
        if row['status'] != 'review':
            continue
        for gap in row.get('gaps') or []:
            gaps[gap['code']] = gaps.get(gap['code'], 0) + 1
    return {'total': len(rows), 'status': counts, 'gaps': gaps}
