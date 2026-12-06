"""Deterministic community ordering from request-local ranking inputs."""
from collections import defaultdict
from math import fsum, log1p
from typing import Protocol


_AGE_SCALE_SECONDS = 24 * 60 * 60
_AGE_DECAY_EXPONENT = 1.3
_BASE_SCORE = 2.0
_EXPLICIT_TOPIC_WEIGHT = 0.8
_EXPLICIT_TOPIC_LIMIT = 2
_PREFERRED_TYPE_BONUS = 2.0
_LIKED_TOPIC_WEIGHT = 0.2
_BOOKMARKED_TOPIC_WEIGHT = 0.45
_IMPLICIT_TAG_CAP = 0.6
_IMPLICIT_TOTAL_CAP = 0.9
_QUALITY_LIKE_WEIGHT = 1
_QUALITY_COMMENT_WEIGHT = 2
_QUALITY_BOOKMARK_WEIGHT = 3
_QUALITY_LOG_WEIGHT = 0.6
_QUALITY_CAP = 2.4
_ASSOCIATION_BONUS = 0.7
_FOLLOW_BONUS = 0.9
_SAME_GRADE_BONUS = 0.22
_SAME_COLLEGE_BONUS = 0.28
_AUTHOR_DISCOUNT_RATE = 0.35


def _freshness(as_of: int, created_at: float) -> float:
    age = max(0, as_of - created_at)
    return (1 + age / _AGE_SCALE_SECONDS) ** -_AGE_DECAY_EXPONENT


def _implicit_interests(as_of: int, interactions: list[dict]) -> dict[str, float]:
    contributions = defaultdict(list)
    for post in interactions:
        if post.get('status', 'visible') != 'visible':
            continue
        weight = (_LIKED_TOPIC_WEIGHT * bool(post.get('liked'))
                  + _BOOKMARKED_TOPIC_WEIGHT * bool(post.get('bookmarked')))
        if not weight:
            continue
        signal = weight * _freshness(as_of, post['created_at'])
        for tag in set(post['topic_tags']):
            contributions[tag].append(signal)
    return {tag: min(_IMPLICIT_TAG_CAP, fsum(weights)) for tag, weights in contributions.items()}


def _same_profile_field(reader: dict, author: dict, name: str) -> bool:
    return reader.get(name) is not None and reader[name] == author.get(name)


def _base_score(post: dict, context: dict) -> float:
    tags = set(post['topic_tags'])
    explicit_matches = min(_EXPLICIT_TOPIC_LIMIT, len(tags & context['topic_tags']))
    implicit_interests = context['implicit_interests']
    implicit_bonus = min(_IMPLICIT_TOTAL_CAP, fsum(implicit_interests.get(tag, 0.0) for tag in tags))
    engagement = (_QUALITY_LIKE_WEIGHT * post['like_count']
                  + _QUALITY_COMMENT_WEIGHT * post['comment_count']
                  + _QUALITY_BOOKMARK_WEIGHT * post['bookmark_count'])
    quality_bonus = min(_QUALITY_CAP, _QUALITY_LOG_WEIGHT * log1p(engagement))

    author = context['authors'].get(post['author_id'], {})
    reader = context['reader']
    score = (_BASE_SCORE
             + _EXPLICIT_TOPIC_WEIGHT * explicit_matches
             + _PREFERRED_TYPE_BONUS * (post['post_type'] in context['preferred_post_types'])
             + implicit_bonus + quality_bonus
             + _ASSOCIATION_BONUS * (post.get('notice_title') is not None or post.get('contest_name') is not None)
             + _FOLLOW_BONUS * (post['author_id'] in context['following_ids'])
             + _SAME_GRADE_BONUS * _same_profile_field(reader, author, 'grade')
             + _SAME_COLLEGE_BONUS * _same_profile_field(reader, author, 'college_id'))
    return score * _freshness(context['as_of'], post['created_at'])


def _time_key(post: dict) -> tuple:
    return -post['created_at'], post['post_id']


def build_ranking_context(candidates: list[dict], preferences: dict, *, as_of: int,
                          interactions: list[dict], following_ids: set[str],
                          reader: dict, authors: dict[str, dict]) -> dict:
    """Prepare an input shared by key and order for one visible candidate set."""
    context = {
        'as_of': as_of,
        'topic_tags': frozenset(preferences.get('topic_tags', ())),
        'preferred_post_types': frozenset(preferences.get('preferred_post_types', ())),
        'implicit_interests': _implicit_interests(as_of, interactions),
        'following_ids': frozenset(following_ids),
        'reader': reader,
        'authors': authors,
    }
    base_scores = {post['post_id']: _base_score(post, context) for post in candidates}
    author_counts = defaultdict(int)
    author_ordinals = {}
    for post in sorted(candidates, key=lambda post: (-base_scores[post['post_id']], *_time_key(post))):
        author_id = post['author_id']
        author_ordinals[post['post_id']] = author_counts[author_id]
        author_counts[author_id] += 1
    return context | {'base_scores': base_scores, 'author_ordinals': author_ordinals}


class RankingStrategy(Protocol):
    def key(self, post: dict, sort: str, preferences: dict) -> tuple: ...
    def order(self, posts: list[dict], sort: str, preferences: dict) -> list[dict]: ...


class DeterministicRanking:
    def key(self, post: dict, sort: str, preferences: dict) -> tuple:
        time_key = _time_key(post)
        if sort == 'latest':
            return time_key
        post_id = post['post_id']
        ordinal = preferences['author_ordinals'][post_id]
        score = preferences['base_scores'][post_id] / (1 + _AUTHOR_DISCOUNT_RATE * ordinal)
        return -score, *time_key

    def order(self, posts: list[dict], sort: str, preferences: dict) -> list[dict]:
        return sorted(posts, key=lambda post: self.key(post, sort, preferences))
