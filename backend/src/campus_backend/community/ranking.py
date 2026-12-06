"""Deterministic community ordering, using only the for_community projection."""
from typing import Protocol


class RankingStrategy(Protocol):
    def key(self, post: dict, sort: str, preferences: dict) -> tuple: ...
    def order(self, posts: list[dict], sort: str, preferences: dict) -> list[dict]: ...


class DeterministicRanking:
    def key(self, post: dict, sort: str, preferences: dict) -> tuple:
        time_key = (-post['created_at'], post['post_id'])
        if sort == 'latest':
            return time_key
        types = set(preferences.get('preferred_post_types', ()))
        topics = set(preferences.get('topic_tags', ()))
        return (-int(post['post_type'] in types),
                -int(bool(topics.intersection(post['topic_tags']))), *time_key)

    def order(self, posts: list[dict], sort: str, preferences: dict) -> list[dict]:
        return sorted(posts, key=lambda post: self.key(post, sort, preferences))
