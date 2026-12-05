"""Three-valued identity matching; legacy ambiguity never erases known exclusions."""
from collections.abc import Mapping
from copy import deepcopy
import re

GRADE = re.compile(r'大([一二三四五六七八])|(?<!\d)([一二三四五六七八1-8])年级')
ADMISSION_YEAR = re.compile(r'(?<!\d)((?:19|20)\d{2}|2100)\s*级')


def grade_values(text):
    values = (m[1] or m[2] for m in GRADE.finditer(text))
    return sorted({int(v) if v.isdigit() else '零一二三四五六七八'.index(v) for v in values})


def admission_year_values(text):
    return sorted({int(m[1]) for m in ADMISSION_YEAR.finditer(text)})


def normalize_audience(audience, payload):
    """Make stored legacy groups comparable without rewriting their decision.

    The private marker is comparison-only, never a Decision wire field. A legacy
    year in grades is converted only when a complete positive declaration in
    this document binds that year to the same known school/college/major scope.
    Otherwise retain known restrictions and mark the unresolved part unknown.
    """
    lines = [('title', payload.get('title') or ''), ('body', payload.get('content') or '')]
    lines.extend((s.get('location'), s['text']) for s in payload.get('segments', [])
                 if isinstance(s, dict) and isinstance(s.get('text'), str))
    if audience is None:
        from .eligibility import partial_audience_for
        return partial_audience_for(payload, lines)
    result = deepcopy(audience)
    parsed = None
    for row in result:
        values = row.get('grades', [])
        row['grades'] = [v for v in values if type(v) is int and 1 <= v <= 8]
        row.setdefault('admission_years', [])
        legacy = [v for v in values if type(v) is not int or not 1 <= v <= 8]
        if not legacy:
            continue
        if parsed is None:
            from .eligibility import audience_for
            parsed, _ = audience_for(payload | {'school_id': row.get('school_id')}, lines)
        candidates = [g for g in (parsed or []) if g['school_id'] == row.get('school_id')
                      and all(set(g[key]) == set(row.get(key, []))
                              for key in ('college_ids', 'major_ids'))]
        confirmed = {year for candidate in candidates for year in candidate['admission_years']}
        for value in legacy:
            if type(value) is int and value in confirmed:
                row['admission_years'] = sorted(set(row['admission_years']) | {value})
            else:
                row['_identity_unknown'] = True
    return result


def audience_match(audience, identity):
    """Return match/mismatch/unknown; groups are OR, dimensions within each AND.

    App subscription rejects only mismatch. Strict reminders require match.
    Missing admission_year is unknown when the notice explicitly limits it.
    """
    if audience is None:
        return 'unknown'
    statuses = []
    for group in audience:
        unknown, mismatch = bool(group.get('_identity_unknown')), False
        dimensions = [('school_id', 'school_id'), ('college_ids', 'college_id'),
                      ('major_ids', 'major_id'), ('grades', 'grade'),
                      ('admission_years', 'admission_year')]
        for field, identity_field in dimensions:
            allowed = group.get(field)
            if field == 'school_id':
                allowed = [allowed] if allowed else None
            elif field == 'admission_years' and field not in group:
                allowed = []  # Older decisions omitted the new optional dimension.
            if allowed is None:
                unknown = True
                continue
            if not allowed:
                continue
            actual = identity.get(identity_field) if isinstance(identity, Mapping) else getattr(identity, identity_field, None)
            if actual is None or actual == '':
                unknown = True
            elif actual not in allowed:
                mismatch = True
        statuses.append('mismatch' if mismatch else 'unknown' if unknown else 'match')
    if 'match' in statuses:
        return 'match'
    return 'unknown' if 'unknown' in statuses else 'mismatch'
