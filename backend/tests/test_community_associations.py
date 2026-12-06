"""Display associations through the contest catalogue and student notice reader."""

from types import SimpleNamespace

import pytest
from fastapi import Request

from campus_backend.classification import competitions
from campus_backend.community.associations import association_fields
from campus_backend.core.errors import AppError
from campus_backend.core.storage import StorageError
from campus_backend.notice_decisions.contests import CONTESTS
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.providers import get_follow_store, get_notice_reader, get_read_store, get_subscription_service
from test_community_api import student
from test_notice_v2_api import notice
from test_profile import account
from test_subscriptions import NOW, OWN_SOURCE


def test_contest_names_use_the_readable_catalogue():
    entries = competitions.entries_by_id()
    names = {contest_id: association_fields({"contest_id": contest_id}, "student", None)["contest_name"]
             for contest_id in CONTESTS}
    assert names == {contest_id: entries[contest_id]["base_name"] for contest_id in CONTESTS}
    assert all(name.strip() for name in names.values())
    assert names["A02"] == "国际大学生程序设计竞赛 ICPC"
    assert names["A08"] == "中南大学大学生软件创新大赛"
    assert names["C01"] == "全国大学生数学建模竞赛（高教社杯/CUMCM）"


@pytest.mark.parametrize("contest_id", ["C00", "C01"])
def test_contest_name_requires_known_id_and_catalogue_entry(monkeypatch, contest_id):
    monkeypatch.setattr(competitions, "entries_by_id", lambda: {"C00": {"base_name": "未登记赛事"}})
    assert association_fields({"contest_id": contest_id}, "student", None)["contest_name"] is None


def test_missing_links_or_reader_return_null_display_fields():
    expected = {"notice_title": None, "contest_name": None}
    assert association_fields({}, "student", None) == expected
    assert association_fields({"notice_id": "linked-notice"}, "student", None) == expected


def test_notice_title_uses_current_reader_visibility(app, client, db):
    app.state.clock = lambda: NOW
    eligible_user = student(client)["user"]["id"]
    other_user = account(client, "association-viewer@example.com")["user"]["id"]
    notice(app, "college-notice", source_id=OWN_SOURCE)
    subscriptions = get_subscription_service(Request({"type": "http", "app": app}), db)
    reader = get_notice_reader(subscriptions, get_follow_store(db), get_read_store(db))
    linked = {"notice_id": "college-notice", "contest_id": "C01"}

    visible = association_fields(linked, eligible_user, reader)
    assert visible == {
        "notice_title": "本科生奖学金申请通知", "contest_name": "全国大学生数学建模竞赛（高教社杯/CUMCM）",
    }
    assert association_fields(linked, other_user, reader) == visible | {"notice_title": None}
    assert association_fields({"notice_id": "missing-notice"}, eligible_user, reader) == {
        "notice_title": None, "contest_name": None,
    }

    with app.state.session_factory.begin() as session:
        decision = session.get(DecisionRow, ("college-notice", "v1"))
        decision.decision = decision.decision | {"admission": "excluded", "category": None, "version": 2}
    assert association_fields(linked, eligible_user, reader) == visible | {"notice_title": None}


@pytest.mark.parametrize("error", [AppError(503, "notice_updating", "暂时不可用"), StorageError()])
def test_notice_reader_failures_other_than_404_propagate(error):
    def visible_context(user_id, notice_id):
        assert (user_id, notice_id) == ("student", "linked-notice")
        raise error

    reader = SimpleNamespace(visible_context=visible_context)
    with pytest.raises(type(error)) as raised:
        association_fields({"notice_id": "linked-notice"}, "student", reader)
    assert raised.value is error
