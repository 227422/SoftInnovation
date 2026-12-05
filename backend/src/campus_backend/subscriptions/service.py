"""Mild-blacklist subscription service with live eligibility and stable time ordering."""
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone

from campus_backend.core.errors import AppError
from campus_backend.notice_decisions.audience import audience_match, normalize_audience
from campus_backend.profile.service import require_complete_profile
from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.projection import project

from .contests import contest_features
from .cursor import CursorCodec, fingerprint

CATEGORIES = {'competition', 'further_study', 'employment', 'daily'}


def time_key(published_at, notice_id):
    if published_at is None:
        return (1, 0, notice_id)
    value = datetime.fromisoformat(published_at)
    # Official date-only values are Beijing calendar dates, not UTC instants.
    if value.utcoffset() is None:
        from campus_notice.deadlines import BEIJING
        value = value.replace(tzinfo=BEIJING)
    return (0, -value.timestamp(), notice_id)


def subscription_eligible(decision, identity, payload, now, *, strict=False, updating=False):
    """Q2/identity/time gate only; strict is not a complete delivery authorization.

    Future delivery must also require the device opt-in and edition/Q4 policy.
    """
    if decision['admission'] != 'eligible' or decision['category'] not in identity['notice_categories']:
        return False
    match = audience_match(normalize_audience(decision['audience'], payload), identity)
    if match == 'mismatch' or (strict and match != 'match'):
        return False
    if decision['open_state'] == 'closed' or (strict and decision['open_state'] != 'open'):
        return False
    if decision['closes_at'] is not None and now >= datetime.fromisoformat(decision['closes_at']):
        return False
    return not (strict and updating)


class SubscriptionService:
    def __init__(self, profiles, questionnaires, notices, decisions, *, clock=None, cursor_key=None):
        self.profiles, self.questionnaires = profiles, questionnaires
        self.notices, self.decisions = notices, decisions
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.cursors = CursorCodec(cursor_key)

    def subscribed(self, user_id, cursor=None, limit=20, category=None, q4_match=None, contest_badge=None):
        profile = require_complete_profile(self.profiles.get_profile(user_id))
        if (type(limit) is not int or not 1 <= limit <= 100
                or (category is not None and (not isinstance(category, str) or category not in CATEGORIES))
                or (q4_match is not None and q4_match is not True)
                or (contest_badge is not None and (not isinstance(contest_badge, str)
                                                   or contest_badge not in ('confirmed','unverified')))):
            raise AppError(422, 'validation_error', '订阅筛选参数无效')
        identity = asdict(profile) if is_dataclass(profile) else dict(profile)
        saved = self.questionnaires.get_questionnaire(user_id)
        identity = project(load_questionnaire_catalog(), saved.answers if saved else {},
                           identity | {'user_id': user_id})['for_notices']
        # Bind semantics, not unrelated profile/questionnaire versions or choice ordering.
        binding = identity | {k: sorted(identity[k]) for k in ('notice_categories','competition_preferences')}
        query = fingerprint(dict(identity=binding, category=category, q4_match=q4_match,
                                 contest_badge=contest_badge, order='published-desc-id-asc-v1'))
        now = self.clock()
        boundary, last = now.timestamp(), None
        if cursor is not None:
            state = self.cursors.decode(cursor, query=query)
            boundary, last, snapshot = state['boundary'], tuple(state['last']), state['snapshot']
            rows = self.notices.subscription_rows(identity['school_id'], snapshot=snapshot)
        else:
            rows, snapshot = self.notices.subscription_snapshot(identity['school_id'], boundary=boundary)
        candidates = sorted((time_key(row['pagination_published_at'], row['notice_id']), row['notice_id'])
                            for row in rows)
        items, keys = [], []
        for sort, notice_id in candidates:
            if last is not None and sort <= last:
                continue
            context = self.decisions.subscription_context(notice_id, now=now)
            if context is None:
                continue
            decision, payload = context['decision'], context['document']['payload']
            if not subscription_eligible(decision, identity, payload, now):
                continue
            if category is not None and decision['category'] != category:
                continue
            features = contest_features(identity, decision, payload, context['policies'], edition=context['edition'])
            if q4_match is True and not features['q4_match']:
                continue
            if contest_badge is not None and (features['contest_badge'] or {}).get('status') != contest_badge:
                continue
            items.append(dict(notice_id=notice_id, content_version=decision['content_version'],
                              category=decision['category'], decision_version=decision['version'],
                              open_state=decision['open_state'], closes_at=decision['closes_at'], **features))
            keys.append(sort)
            if len(items) > limit:
                break
        more = len(items) > limit
        return dict(items=items[:limit], next_cursor=self.cursors.encode(query=query, boundary=boundary,
                    last=keys[limit-1], snapshot=snapshot) if more else None)
