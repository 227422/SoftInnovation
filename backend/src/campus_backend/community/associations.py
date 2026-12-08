"""Resolve viewer-facing display names for links on community posts."""

from campus_backend.core.errors import AppError
from campus_backend.schedule import catalog


def association_fields(row: dict, user_id: str, notice_reader) -> dict[str, str | None]:
    notice_title = None
    notice_id = row.get("notice_id")
    if notice_id is not None and notice_reader is not None:
        try:
            context = notice_reader.visible_context(user_id, notice_id)
        except AppError as exc:
            if exc.status_code != 404:
                raise
        else:
            notice_title = context["document"]["payload"]["title"]

    contest_name = None
    contest_id = row.get("contest_id")
    if isinstance(contest_id, str):
        entry = catalog.entries_by_id().get(contest_id)
        contest_name = entry["base_name"] if entry else catalog.legacy_names().get(contest_id)

    return {"notice_title": notice_title, "contest_name": contest_name}
