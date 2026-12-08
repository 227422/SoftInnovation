"""Shared student visibility, presentation features and snapshot/keyset paging."""
from dataclasses import asdict, is_dataclass
from datetime import datetime

from campus_backend.core.errors import AppError
from campus_backend.notice_decisions.audience import audience_match, normalize_audience
from campus_backend.notice_decisions.contests import match_contest_whitelist
from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.projection import project
from campus_backend.sources.visibility import (
    bind_relative_college,
    publication_contest_official_ids,
    publication_matches,
    publication_units,
)
from .contests import COLLEGE_CONTESTS, contest_features
from .cursor import fingerprint

CATEGORIES = {'competition', 'further_study', 'employment', 'daily'}


def notice_identity(profile, user_id=None, answers=None):
    identity = (asdict(profile) if is_dataclass(profile) else dict(profile)) if profile is not None else {'school_id': 'csu'}
    return project(load_questionnaire_catalog(), answers or {}, identity | {'user_id': user_id})['for_notices']


def student_visible(decision, identity, payload, *, corrected=False):
    """Apply shared identity exclusions, then publication/college contest scope."""
    school = identity.get('school_id')
    if school and payload.get('school_id') and school != payload['school_id']:
        return False
    if decision['admission'] != 'eligible':
        return False
    if not any(unit['school_id'] == school for unit in publication_units(payload)):
        return False
    if payload.get('body_status') in ('title_only', 'unavailable', 'restricted', 'login_required'):
        payload = payload | {'content': '', 'segments': []}
    if corrected:
        # The saved audience is authoritative, including None (unknown) and [].
        if audience_match(decision['audience'], identity) == 'mismatch':
            return False
    else:
        bound = bind_relative_college(payload)
        if (audience_match(normalize_audience(decision['audience'], bound), identity) == 'mismatch'
                or audience_match(normalize_audience(None, bound), identity) == 'mismatch'):
            return False
    own, school_source = publication_matches(payload, identity)
    if decision.get('category') != 'competition':
        return own or school_source
    official_ids = publication_contest_official_ids(payload | {'school_id': school})
    catalog = COLLEGE_CONTESTS.get(identity.get('college_id'))
    if catalog is None:
        return own or school_source or bool(official_ids)
    return own or match_contest_whitelist(payload, catalog) or bool(official_ids.intersection(catalog))


def time_key(published_at, notice_id):
    if published_at is None:
        return (1, 0, notice_id)
    value = datetime.fromisoformat(published_at)
    if value.utcoffset() is None:
        from campus_notice.deadlines import BEIJING
        value = value.replace(tzinfo=BEIJING)
    return (0, -value.timestamp(), notice_id)


def validate_filters(limit, category, q4_match, contest_badge):
    if (type(limit) is not int or not 1 <= limit <= 100
            or (category is not None and (not isinstance(category, str) or category not in CATEGORIES))
            or (q4_match is not None and q4_match is not True)
            or (contest_badge is not None and (not isinstance(contest_badge, str)
                                             or contest_badge not in ('confirmed', 'unverified')))):
        raise AppError(422, 'validation_error', '通知筛选参数无效')


def notice_ref(identity, context):
    decision, payload = context['decision'], context['document']['payload']
    features = contest_features(identity, decision, payload, context['policies'], edition=context['edition'])
    return dict(notice_id=decision['notice_id'], content_version=decision['content_version'],
                category=decision['category'], decision_version=decision['version'],
                open_state=decision['open_state'], closes_at=decision['closes_at'], **features)


def matches_filters(ref, category, q4_match, contest_badge):
    return ((category is None or ref['category'] == category)
            and (q4_match is None or ref['q4_match'])
            and (contest_badge is None or (ref['contest_badge'] or {}).get('status') == contest_badge))


def select_page(notices, decisions, cursors, identity, *, now, view, eligible,
                cursor=None, limit=20, category=None, q4_match=None, contest_badge=None, only_ids=None,
                selection=None):
    """Filter live contexts before taking a page; sorting membership stays frozen."""
    validate_filters(limit, category, q4_match, contest_badge)
    binding = identity | {k: sorted(identity[k]) for k in ('notice_categories', 'competition_preferences')}
    query = fingerprint(dict(identity=binding, view=view, category=category, q4_match=q4_match,
                             contest_badge=contest_badge, order='published-desc-id-asc-v1'))
    boundary, last = now.timestamp(), None
    if selection is not None:
        if selection['query'] != query:
            raise AppError(409, 'list_changed', '订阅或筛选条件已变化，请重新读取首屏')
        boundary, last, snapshot = selection['boundary'], selection['last'], selection['snapshot']
        rows = notices.subscription_rows(identity['school_id'], snapshot=snapshot)
    elif cursor is not None:
        state = cursors.decode(cursor, query=query)
        boundary, last, snapshot = state['boundary'], tuple(state['last']), state['snapshot']
        rows = notices.subscription_rows(identity['school_id'], snapshot=snapshot)
    else:
        rows, snapshot = notices.subscription_snapshot(identity['school_id'], boundary=boundary)
    candidates = sorted((time_key(row['pagination_published_at'], row['notice_id']), row['notice_id']) for row in rows)
    items, keys, contexts = [], [], {}
    for sort, notice_id in candidates:
        if (last is not None and sort <= last) or (only_ids is not None and notice_id not in only_ids):
            continue
        context = decisions.subscription_context(notice_id, now=now)
        if context is None or not eligible(context['decision'], identity, context['document']['payload'], now,
                                           corrected=context['corrected']):
            continue
        ref = notice_ref(identity, context)
        if not matches_filters(ref, category, q4_match, contest_badge):
            continue
        items.append(ref)
        keys.append(sort)
        contexts[notice_id] = context
        if len(items) > limit:
            break
    more = len(items) > limit
    page = dict(items=items[:limit], next_cursor=cursors.encode(query=query, boundary=boundary,
                last=keys[limit-1], snapshot=snapshot) if more else None)
    return page, contexts, dict(query=query, boundary=boundary, last=last, snapshot=snapshot)
