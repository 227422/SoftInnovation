from datetime import datetime

from campus_backend.core.artifacts import make_artifact

NOW = datetime.fromisoformat("2026-11-29T10:00:00+08:00")


def document(title, content, **extra):
    payload = dict(title=title, content=content, school_id="csu", source_id="s1",
                   source_url="https://example.org/n1", source_name="校级通知",
                   published_at="2026-11-29", body_status="complete", assets=[],
                   segments=[dict(location="html:body", text=content, page=None,
                                  method="html_text", asset_id=None)] if content else [])
    return make_artifact("document", "n1", "v1", payload | extra, now=NOW)


def publish(app, doc):
    from campus_backend.classification.service import analyze_document
    from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore
    store = SQLAlchemyNoticeStore(app.state.session_factory)
    raw = doc | {"stage": "raw"}
    store.save_raw(raw, NOW)
    assert store.publish(doc, analyze_document(doc, now=NOW), NOW)
