"""Official student notice categories and their historical equivalents."""
from typing import Literal, get_args

NoticeCategory = Literal['competition', 'further_study', 'employment', 'daily']
CATEGORIES = get_args(NoticeCategory)


def current_category(category: str | None) -> str | None:
    return 'daily' if category in ('research', 'aid') else category
