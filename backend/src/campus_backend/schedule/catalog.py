"""Packaged competition catalog shared by schedules, notices and community."""

import json
import re
from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=1)
def load_master() -> dict:
    """Load the approved master data. Treat returned entries as read-only."""
    resource = files(__package__).joinpath('data', 'competitions_master.json')
    return json.loads(resource.read_text(encoding='utf-8'))


def competitions() -> tuple[dict, ...]:
    return tuple(load_master()['competitions'])


def entries_by_id() -> dict[str, dict]:
    return {entry['contest_id']: entry for entry in competitions()}


def legacy_names() -> dict[str, str]:
    return {entry['legacy_id']: entry['name'] for entry in load_master()['removed_from_legacy_28']}


# The source audit specifies additional matching details for shared organizers.
# Keep the approved data intact and apply these at the matching boundary.
_CHALLENGE_CUP = r'挑战杯|升华杯'
_OUTSOURCING = r'中国大学生服务外包(?:创新创业)?大赛|服务外包创新创业大赛|服创大赛|服务外包大赛'
_SOFTWARE_CAMPUS = r'中南大学(?:大学生)?软件创新赛'
# 美赛 is also a substring of geographic divisions such as 北美赛区.
_US_MATH_SHORT_NAME = r'(?<![北南中])美赛'
_US_MATH = rf'(?<![a-z])(?:mcm|icm)(?![a-z])|{_US_MATH_SHORT_NAME}'
_C4_TRACKS = r'网络技术|移动应用|aigc|人工智能创意|ai创意'


def matching_rule(entry: dict) -> dict:
    """Derive audited subject and track expressions for the active catalog."""
    contest_id = entry['contest_id']
    source = entry['matching']
    family = source['family_regex']
    qualifiers = tuple(value.casefold() for value in source['qualifiers'])
    other_tracks = source['other_tracks'].casefold()
    if contest_id == 'A08':
        family = f'{family}|{_SOFTWARE_CAMPUS}'
    elif contest_id == 'A12':
        qualifiers = (f'{qualifiers[0]}|攻防',)
    elif contest_id in ('C10', 'C11'):
        family = _OUTSOURCING
        qualifiers = (qualifiers[0].replace('(?:赛题|赛道)', ''),)
        other_tracks = other_tracks.replace('(?:赛题|赛道)', '')
    elif contest_id in ('C06', 'C07'):
        by_id = entries_by_id()
        challenge_tracks = (by_id[cid]['matching']['family_regex'] for cid in ('C06', 'C07'))
        family = '|'.join((*challenge_tracks, _CHALLENGE_CUP))
    elif contest_id == 'AS05':
        family = qualifiers[0]
    elif contest_id == 'AS07':
        track_names = qualifiers[0].replace('aigc', r'aigc\s*')
        family = rf'{track_names}|{family}[—–:：·\s-]*(?:{_C4_TRACKS})'
        qualifiers = ()
    elif contest_id == 'C01':
        other_tracks = other_tracks.replace('美赛', _US_MATH_SHORT_NAME)
        other_tracks = f'{other_tracks}|{_US_MATH}'
    elif contest_id == 'C19':
        family = family.replace('美赛', _US_MATH_SHORT_NAME)
        family = f'{family}|{_US_MATH}'
    return {'family': family, 'qualifiers': qualifiers, 'other_tracks': other_tracks}


def classification_patterns(entry: dict) -> tuple[list[str], str | None]:
    """Preserve the compatibility classifier's title aliases and stage checks."""
    contest_id = entry['contest_id']
    source = entry['matching']
    rule = matching_rule(entry)
    aliases = source['classification_aliases']
    requirement = source['classification_requirement']
    if contest_id in {'A02', 'A16', 'A17', 'A18', 'AS05', 'AS06', 'AS07', 'C01', 'C06', 'C07', 'C18', 'C19'}:
        # These audited families use precise track names or guarded acronyms.
        return [rule['family']], requirement
    if contest_id in ('A11', 'A12', 'C10', 'C11'):
        return [rule['family'], *(re.escape(alias) for alias in aliases)], rf'(?i:{requirement})'
    if contest_id == 'C05':
        return [rule['family'], r'互联网[+＋]'], requirement
    if contest_id == 'C08':
        return [rule['family'], *aliases], requirement
    return [rule['family'], *(re.escape(alias) for alias in aliases)], requirement
