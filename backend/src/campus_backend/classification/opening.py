"""开放状态：这条事项现在还能不能参与，什么时候截止。

和展示规则分开：这里只回答"学生此刻能不能用"，不问"该不该推给他"。
三个状态——open 明确仍可参与、closed 已结束、unknown 依据不足。
报名截止、材料提交、活动结束是三种不同的事实，不能合并成一个截止时间。
"""
from datetime import datetime

from .lifecycle import BEIJING, as_moment, deadline_moment


def _clip(value):
    return value.replace(microsecond=0).isoformat() if value else None


OPENING_RULES_VERSION = '1.0'


def evaluate_opening(notice, *, facts, action_deadline=None, now=None):
    """按报名截止 → 学生行动截止 → 活动结束的顺序判定，先到者为准。"""
    result = _evaluate(notice, facts=facts, action_deadline=action_deadline, now=now)
    result['rules_version'] = OPENING_RULES_VERSION
    return result


def _evaluate(notice, *, facts, action_deadline=None, now=None):
    moment = as_moment(now) if now is not None else datetime.now(BEIJING)
    if notice.get('body_status') == 'title_only':
        return {'state': 'unknown', 'closes_at': None, 'basis': None,
                'reason': '只有标题，无法判断是否仍可参与', 'evidence': None}

    registration = facts.get('registration_deadline') or {}
    if registration.get('status') == 'ambiguous':
        return {'state': 'unknown', 'closes_at': None, 'basis': 'registration',
                'reason': '报名截止存在冲突日期，需核对原文', 'evidence': registration.get('evidence')}
    registration_at = deadline_moment(registration)
    if registration_at is not None:
        return {'state': 'closed' if moment > registration_at else 'open',
                'closes_at': _clip(registration_at), 'basis': 'registration',
                'reason': '按报名截止时间判定', 'evidence': registration.get('evidence')}

    action = action_deadline or {}
    if action.get('status') == 'ambiguous':
        return {'state': 'unknown', 'closes_at': None, 'basis': 'action',
                'reason': '学生办理截止存在冲突日期，需核对原文', 'evidence': action.get('evidence')}
    action_at = None if action.get('year_inferred') else deadline_moment(action)
    if action_at is not None:
        return {'state': 'closed' if moment > action_at else 'open',
                'closes_at': _clip(action_at), 'basis': 'action',
                'reason': '按学生办理截止时间判定', 'evidence': action.get('evidence')}

    event = facts.get('event_end') or {}
    if event.get('status') == 'ended':
        return {'state': 'closed', 'closes_at': None, 'basis': 'event',
                'reason': '原文写明事项已结束', 'evidence': event.get('evidence')}
    event_at = deadline_moment(event)
    if event_at is not None:
        if moment > event_at:
            return {'state': 'closed', 'closes_at': _clip(event_at), 'basis': 'event',
                    'reason': '活动结束时间已过', 'evidence': event.get('evidence')}
        # 活动还没结束，但报名可能早已截止：只能说"还没结束"，不能说"能报名"。
        return {'state': 'unknown', 'closes_at': _clip(event_at), 'basis': 'event',
                'reason': '仅知活动结束时间，未见报名截止', 'evidence': event.get('evidence')}

    return {'state': 'unknown', 'closes_at': None, 'basis': None,
            'reason': '原文未给出可用于判断的截止时间', 'evidence': None}
