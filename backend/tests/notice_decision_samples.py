from datetime import datetime
import socket

from campus_backend.core.artifacts import make_artifact

NOW = datetime.fromisoformat("2026-11-29T10:00:00+08:00")


def forbid_external_network(monkeypatch):
    """禁掉外部连接，但放行回环地址。

    Windows 的 Proactor 事件循环建立时要开一对 loopback socket 做自唤醒管道，
    一律封 socket 会让 asyncio.run 直接失败，因此只拦非回环地址。
    """
    def is_loopback(address):
        return isinstance(address, tuple) and bool(address) and address[0] in ("127.0.0.1", "::1")

    def fail(*args, **kwargs):
        raise AssertionError("only loopback sockets are allowed in tests")

    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection

    def connect(self, address):
        return original_connect(self, address) if is_loopback(address) else fail()

    def create_connection(address, *args, **kwargs):
        return original_create_connection(address, *args, **kwargs) if is_loopback(address) else fail()

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "create_connection", create_connection)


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
