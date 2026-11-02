"""Chequeo mínimo (sin conexión IMAP real) de imap/ingest.py.

Uso: uv run python -m pytest imap/test_ingest.py
"""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from imap import ingest as imap_ingest


def _multipart(plain=None, html=None):
    msg = MIMEMultipart("alternative")
    if plain is not None:
        msg.attach(MIMEText(plain, "plain", "utf-8"))
    if html is not None:
        msg.attach(MIMEText(html, "html", "utf-8"))
    return msg


class FakeConn:
    """Stand-in para imaplib.IMAP4_SSL: sirve un correo fijo y registra los STORE."""

    def __init__(self, raw_bytes):
        self._raw = raw_bytes
        self.stored = []

    def uid(self, cmd, *args):
        if cmd == "FETCH":
            return "OK", [(b"1 (RFC822 {123})", self._raw)]
        self.stored.append(args)  # STORE


def test_extract_body_prefers_plain():
    msg = _multipart(plain="hola $1.000 mundo", html="<b>hola</b>")
    assert imap_ingest._extract_body(msg) == "hola $1.000 mundo"


def test_extract_body_strips_html_when_only_html():
    msg = _multipart(html="<p>Compra por <b>$5.000</b></p>")
    body = imap_ingest._extract_body(msg)
    assert "<" not in body and "$5.000" in body


def test_process_message_marks_seen_on_unparseable_email():
    msg = _multipart(plain="correo sin datos de transaccion")
    conn = FakeConn(msg.as_bytes())
    imap_ingest._process_message(conn, b"1")
    assert conn.stored == [(b"1", "+FLAGS", "\\Seen")]


def test_process_message_marks_seen_after_successful_parse(monkeypatch):
    inserted = {}

    def fake_insert_movement(**kwargs):
        inserted.update(kwargs)
        return 42

    monkeypatch.setattr(imap_ingest.db, "insert_movement", fake_insert_movement)

    msg = _multipart(
        plain="Se ha realizado una compra por $10.000 con Tarjeta de Crédito "
        "****1234 en TIENDA XYZ el 01/03/2026 12:00."
    )
    conn = FakeConn(msg.as_bytes())
    imap_ingest._process_message(conn, b"2")

    assert inserted["amount"] == 10000.0
    assert conn.stored == [(b"2", "+FLAGS", "\\Seen")]


def test_search_criteria_no_senders():
    assert imap_ingest._search_criteria([]) == "(UNSEEN)"


def test_search_criteria_one_sender():
    senders = [{"address": "a@bank.cl", "parser": "banco_chile"}]
    assert imap_ingest._search_criteria(senders) == '(UNSEEN FROM "a@bank.cl")'


def test_search_criteria_multiple_senders():
    senders = [
        {"address": "a@bank.cl", "parser": "banco_chile"},
        {"address": "b@bank.cl", "parser": "banco_chile"},
    ]
    assert imap_ingest._search_criteria(senders) == '(UNSEEN OR FROM "a@bank.cl" FROM "b@bank.cl")'


def test_load_senders_missing_file(monkeypatch):
    monkeypatch.setattr(imap_ingest, "CONFIG_PATH", "/nonexistent/config.json")
    assert imap_ingest._load_senders() == []


def test_load_senders_malformed_json(tmp_path, monkeypatch):
    bad_config = tmp_path / "config.json"
    bad_config.write_text("{not valid json")
    monkeypatch.setattr(imap_ingest, "CONFIG_PATH", str(bad_config))
    assert imap_ingest._load_senders() == []


def test_parser_for_sender_matched():
    senders = [{"address": "a@bank.cl", "parser": "banco_chile"}]
    parser = imap_ingest._parser_for_sender(senders, "Banco <a@bank.cl>")
    assert parser is imap_ingest.PARSERS["banco_chile"]


def test_parser_for_sender_unmatched_falls_back():
    senders = [{"address": "a@bank.cl", "parser": "banco_chile"}]
    parser = imap_ingest._parser_for_sender(senders, "Otro <otro@bank.cl>")
    assert parser is imap_ingest.PARSERS[imap_ingest.DEFAULT_PARSER]


def test_parser_for_sender_unknown_parser_id_falls_back():
    senders = [{"address": "a@bank.cl", "parser": "no_existe"}]
    parser = imap_ingest._parser_for_sender(senders, "Banco <a@bank.cl>")
    assert parser is imap_ingest.PARSERS[imap_ingest.DEFAULT_PARSER]

def test_backfill_criteria():
    from datetime import date

    since = imap_ingest.imap_date(date(2026, 7, 5))
    assert since == "05-Jul-2026"
    senders = [{"address": "a@bank.cl"}]
    assert imap_ingest._search_criteria(senders, f"SINCE {since}") == '(SINCE 05-Jul-2026 FROM "a@bank.cl")'


def test_poll_once_resumes_from_last_uid(tmp_path, monkeypatch):
    """Sigue desde el último UID procesado (aunque el correo ya esté leído) y no avanza
    más allá de uno que falló; si cambia UIDVALIDITY, vuelve a los últimos 3 días."""
    import db

    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    db.init_db()
    ok = {4: True, 5: True, 6: True, 7: False, 8: True}
    searches, processed = [], []

    class Conn:
        validity = b"111"

        def response(self, code):
            return code, [self.validity]

        def uid(self, cmd, _charset, criteria):
            searches.append(criteria)
            return "OK", [b"4 5 6 7 8"]  # 4: "N:*" trae siempre el último aunque sea viejo

        def close(self):
            pass

        def logout(self):
            pass

    conn = Conn()
    monkeypatch.setattr(imap_ingest, "_connect", lambda: conn)
    monkeypatch.setattr(imap_ingest, "_load_senders", lambda: [])
    monkeypatch.setattr(imap_ingest, "_process_message",
                        lambda c, uid, s: processed.append(int(uid)) or ok[int(uid)])
    db.set_state("imap_last_uid", "111:4")
    imap_ingest._poll_once()
    assert searches[-1] == "(UID 5:*)" and processed == [5, 6, 7]  # 4 ya estaba; 7 falló → para
    assert db.get_state("imap_last_uid") == "111:6"
    conn.validity = b"222"
    imap_ingest._poll_once()
    assert searches[-1].startswith("(SINCE ")
