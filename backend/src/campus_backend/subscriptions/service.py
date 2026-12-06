"""Mild-blacklist subscription service with live eligibility and stable time ordering."""
from datetime import datetime, timezone

from campus_backend.notice_decisions.audience import audience_match, normalize_audience
from campus_backend.profile.service import require_complete_profile
from .cursor import CursorCodec
from .query import CATEGORIES, notice_identity, select_page, student_visible, time_key


def subscription_eligible(decision, identity, payload, now, *, strict=False, updating=False, corrected=False):
    """Q2/identity/time gate only; strict is not a complete delivery authorization."""
    if (not student_visible(decision, identity, payload, corrected=corrected)
            or decision['category'] not in identity['notice_categories']):
        return False
    audience = decision['audience'] if corrected else normalize_audience(decision['audience'], payload)
    if strict and audience_match(audience, identity) != 'match':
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
        return self._select(user_id, None, dict(cursor=cursor, limit=limit, category=category,
                                              q4_match=q4_match, contest_badge=contest_badge))

    def reselect_subscribed(self, user_id, **options):
        """Retry this request's handoff without admitting new first-page members."""
        return self._select(user_id, self._selection, options)

    def _select(self, user_id, selection, options):
        profile = require_complete_profile(self.profiles.get_profile(user_id))
        saved = self.questionnaires.get_questionnaire(user_id)
        identity = notice_identity(profile, user_id, saved.answers if saved else {})
        page, _, self._selection = select_page(self.notices, self.decisions, self.cursors, identity,
                             now=self.clock(), view='subscribed', eligible=subscription_eligible,
                             selection=selection, **options)
        return page
