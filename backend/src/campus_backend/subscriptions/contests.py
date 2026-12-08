"""College presentation derived from the authoritative contest and policy records."""
from campus_backend.notice_decisions.contests import CONTESTS, YES, match_contest
from campus_backend.schedule.catalog import load_master

# Each college uses its own catalog and recognition.
COLLEGE_CONTESTS = {load_master()['target_scope']['college_id']: CONTESTS}


def contest_features(identity: dict, decision: dict, payload: dict, policies,
                     *, edition: str | None = None) -> dict:
    """Return a college badge and policy-independent Q4 hint for one decision.

    ``policies`` contains current PolicyRow.record values, never the old
    classification directory. A reviewed edition may bind an unfamiliar event
    alias, but the authoritative matcher still rejects printed conflicts.
    """
    empty = {'contest_badge': None, 'q4_match': False}
    college_id = identity.get('college_id')
    catalog = COLLEGE_CONTESTS.get(college_id, {})
    contest_id = decision.get('contest_id')
    if decision.get('category') != 'competition' or contest_id not in catalog:
        return empty
    if payload.get('body_status') in ('title_only', 'unavailable', 'restricted', 'login_required'):
        payload = payload | {'content': '', 'segments': []}
    matched = match_contest(payload, policies, edition=edition, reviewed_id=contest_id)
    if matched['contest_id'] != contest_id:
        return empty

    rule = catalog[contest_id]
    directions = {direction for direction, mark in zip(('benefit', 'professional', 'broad'), rule.q4)
                  if mark == YES}
    status = matched['contest_policy']
    return {
        'contest_badge': {
            'college_id': college_id, 'contest_id': contest_id, 'status': status,
            'label': '本院已核实' if status == 'confirmed' else '在册待核',
        },
        'q4_match': bool(directions.intersection(identity.get('competition_preferences') or ())),
    }
