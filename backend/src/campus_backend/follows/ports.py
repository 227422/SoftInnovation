"""Storage operations shared by the notice and follow HTTP handlers."""
from typing import Protocol
from collections.abc import Callable


class FollowStore(Protocol):
    def starred(self, user_id: str, notice_ids) -> dict: ...
    def starred_ids(self, user_id: str) -> list[str]: ...
    def followed(self, user_id: str) -> dict: ...
    def set(self, user_id: str, notice_id: str, starred: bool, expected_version, now: float,
            *, check_visible: Callable[[], object] | None = None) -> dict | None: ...


def empty_view(notice_id, version=0):
    return {'notice_id': notice_id, 'starred': False, 'followed_at': None, 'version': version}
