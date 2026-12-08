"""Publication ownership stays distinct from the notice's declared audience."""
from functools import cache
import re

from campus_backend.catalog.seed import load_seed
from .service import load_all_registries


@cache
def _source_units():
    registry = load_all_registries()
    colleges = {row['name']: row['id'] for row in load_seed()['colleges']}
    units = {row['unit_id']: row | {
        # Teaching units outside the undergraduate catalog retain independent
        # ownership; a failed catalog lookup must never mean school-wide.
        'college_id': colleges.get(row['name'], row['unit_id'])
        if row['unit_type'] == 'education' else None,
    } for row in registry['units']}
    return {row['source_id']: units[row['unit_id']] | {'school_id': row['school_id']}
            for row in registry['sources'] if row['unit_id'] in units}


def publication_units(payload):
    """Resolve all known sources, retaining disabled units for historical reads."""
    lookup = _source_units()
    ids = [payload.get('source_id'), *(payload.get('source_ids') or [])]
    return [lookup[source_id] for source_id in dict.fromkeys(ids) if source_id in lookup]


def publication_matches(payload, identity):
    units = [unit for unit in publication_units(payload)
             if not identity.get('school_id') or unit['school_id'] == identity['school_id']]
    own = any(unit['unit_type'] == 'education' and unit['college_id'] == identity.get('college_id')
              for unit in units)
    school = any(unit['unit_type'] == 'department' for unit in units)
    return own, school


def publication_contest_official_ids(payload) -> set[str]:
    """Resolve competition bindings from the registered publication units."""
    school = payload.get('school_id')
    return {
        contest_id
        for unit in publication_units(payload)
        if unit['unit_type'] == 'contest_official' and (not school or unit['school_id'] == school)
        for contest_id in unit['bound_contest_ids']
    }


def bind_relative_college(payload):
    """Resolve relative words before parsing grade/cohort qualifications."""
    unit = _source_units().get(payload.get('source_id'))
    if not unit or unit['unit_type'] != 'education':
        return payload
    def bind(text):
        return re.sub(r'本院|我院', unit['name'], text or '')
    return payload | {'title': bind(payload.get('title')), 'content': bind(payload.get('content')),
                      'segments': [s | {'text': bind(s.get('text'))} for s in payload.get('segments', [])
                                   if isinstance(s, dict)]}
