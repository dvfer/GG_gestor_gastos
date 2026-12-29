"""Bot de Telegram sin red: api() reemplazada por un registro de llamadas.

Uso: uv run python -m pytest test_telegram.py
"""

from datetime import date

import pytest

import db
import telegram_bot as tg


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    db.init_db()
    calls = []
    monkeypatch.setattr(tg, "api", lambda method, **p: calls.append((method, p)) or {})
    return calls


def _press(data, message_id=1):
    tg.handle_update({"callback_query": {"id": "q", "data": data,
                                         "message": {"chat": {"id": 42}, "message_id": message_id}}})


def test_daily_flow(bot):
    db.upsert_rule("UBER", "Transporte")
    db.upsert_rule("PUNTOTICKET", "Ocio", "Tocata")
    db.insert_movement(5_000, "****3670", "UBER *TRIP", "23/10/2026 10:00", "s", "b")   # ya categorizado
    mid = db.insert_movement(20_000, "****3670", "BAR LA CUEVA", "23/10/2026 22:00", "s", "b")
    db.insert_movement(9_000, "****3670", "VIEJO", "01/10/2026 10:00", "s", "b")         # fuera de hoy/ayer

    assert tg.send_pending(date(2026, 10, 23)) == 1
    method, p = bot[-1]
    assert method == "sendMessage" and "BAR LA CUEVA" in p["text"] and p["text"].endswith(f"#{mid}")
    assert tg.send_pending(date(2026, 10, 23)) == 0  # idempotente

    _press(f"c|{mid}|Ocio")                       # categoría → ofrece subcategorías de Ocio
    edit = next(p for m, p in reversed(bot) if m == "editMessageText")
    assert "Tocata" in str(edit["reply_markup"])
    _press(f"s|{mid}|Tocata")
    _press(f"r|{mid}")                            # 📌 crea la regla
    m = db.get_movement(mid)
    assert (m["category"], m["subcategory"]) == ("Ocio", "Tocata")
    assert {"pattern": "BAR LA CUEVA", "category": "Ocio", "subcategory": "Tocata"} in db.list_rules()
    assert bot[-1][0] == "answerCallbackQuery"


def test_reply_with_text(bot):
    mid = db.insert_movement(7_000, "****3670", "FERIA", "23/10/2026 12:00", "s", "b")
    replied = f"🧾 FERIA\n$7.000\n#{mid}\n→ Algo"  # mensaje ya editado: el #id no está al final
    tg.handle_update({"message": {"chat": {"id": 42}, "text": "Comida / Feria",
                                  "reply_to_message": {"text": replied}}})
    m = db.get_movement(mid)
    assert (m["category"], m["subcategory"]) == ("Comida", "Feria")


def test_ignores_other_chats(bot):
    mid = db.insert_movement(7_000, "****3670", "FERIA", "23/10/2026 12:00", "s", "b")
    tg.handle_update({"message": {"chat": {"id": 666}, "text": "Hack", "reply_to_message": {"text": f"#{mid}"}}})
    assert db.get_movement(mid)["category"] == "Sin categoría" and bot == []


def test_note(bot):
    mid = db.insert_movement(12_000, "****3670", "FALABELLA", "23/10/2026 12:00", "s", "b")
    _press(f"t|{mid}")                                  # 🗒 Nota → pide escribirla
    method, p = bot[-2]                                 # (el último es answerCallbackQuery)
    assert method == "sendMessage" and p["text"].startswith(tg.NOTE_PROMPT) and p["reply_markup"]["force_reply"]
    tg.handle_update({"message": {"chat": {"id": 42}, "text": "Regalo cumpleaños Cata",
                                  "reply_to_message": {"text": p["text"]}}})
    m = db.get_movement(mid)
    assert (m["note"], m["category"]) == ("Regalo cumpleaños Cata", "Sin categoría")  # la nota no toca la categoría
    assert "🗒" in bot[-1][1]["text"] and f"x|{mid}" in str(bot[-1][1]["reply_markup"])  # sigue ofreciendo categorizar


def test_spending_query(bot):
    db.insert_movement(5_000, "****1111", "JUMBO", "23/10/2026 10:00", "s", "b")
    db.insert_movement(2_500, "****1111", "CAFE", "22/10/2026 10:00", "s", "b")
    db.insert_movement(30_000, "****2222", "LATAM", "23/10/2026 11:00", "s", "b", is_credit=True)
    today = date(2026, 10, 23)

    assert tg.answer_spending("cuánto gasté con débito hoy", today) == "💸 Gasto hoy con débito:\n🏦 Débito: $5.000 (1 mov.)"
    assert "$2.500" in tg.answer_spending("cuanto gaste ayer", today)
    both = tg.answer_spending("gasto del mes", today)
    assert "$7.500 (2 mov.)" in both and "$30.000" in both
    assert tg.answer_spending("gasté con crédito anteayer", today).endswith("nada 🎉")
    assert tg.answer_spending("hola", today) is None
    tg.handle_message({"chat": {"id": 42}, "text": "cuanto gaste con credito hoy"}, today_fn=lambda: today)
    assert "$30.000" in bot[-1][1]["text"]


def test_budget(bot):
    today = date(2026, 10, 10)  # día 10 de 31 → ritmo ~32%
    db.upsert_budget("Delivery", 50_000)
    db.insert_movement(40_000, "****3670", "RAPPI", "05/10/2026 20:00", "s", "b")
    mid = db.insert_movement(15_000, "****3670", "PEDIDOSYA", "10/10/2026 21:00", "s", "b")
    db.update_movement(mid - 1, category="Delivery")

    tg.send_pending(today)
    method, p = bot[0]
    assert method == "sendMessage" and "🟡 Delivery: $40.000 de $50.000 (80%) · quedan $10.000" in p["text"]

    _press(f"c|{mid}|delivery")  # sin distinguir mayúsculas
    edit = next(p for m, p in reversed(bot) if m == "editMessageText")
    assert "🔴 Delivery: $55.000 de $50.000 (110%) · te pasaste por $5.000" in edit["text"]

    tg.handle_message({"chat": {"id": 42}, "text": "/presupuesto"}, today_fn=lambda: today)
    assert "🔴 Delivery" in bot[-1][1]["text"]


def test_budget_subcategory(bot):
    db.upsert_budget("Ocio", 20_000, "Steam")
    db.upsert_budget("Ocio", 100_000)
    mid = db.insert_movement(25_000, "****3670", "KUSHKI", "10/10/2026 21:00", "s", "b")
    tg.handle_update({"message": {"chat": {"id": 42}, "text": "Ocio / Steam", "reply_to_message": {"text": f"#{mid}"}}})
    text = bot[-1][1]["text"]
    assert "🔴 Ocio › Steam: $25.000 de $20.000" in text and "Ocio: $25.000 de $100.000" in text


def test_hormiga_toggle(bot):
    mid = db.insert_movement(4_000, "****7801", "CAFE", "23/10/2026 10:00", "s", "b")
    db.update_movement(mid, category="Comida", subcategory="Fuera")
    _press(f"h|{mid}")
    assert db.get_movement(mid)["hormiga"] == 1
    edited = lambda: next(p for method, p in reversed(bot) if method == "editMessageText")
    assert "🐜" in edited()["text"]
    assert any(b["callback_data"] == f"h|{mid}" for row in edited()["reply_markup"]["inline_keyboard"] for b in row)
    _press(f"h|{mid}")
    assert db.get_movement(mid)["hormiga"] == 0 and "🐜" not in edited()["text"]


def test_event_flow(bot):
    old = db.insert_movement(10_000, "****1", "ENTRADA", "01/10/2026 10:00", "s", "b")
    db.update_movement(old, event="Tocata Briceño")
    mid = db.insert_movement(5_000, "****1", "CERVEZA", "23/10/2026 23:00", "s", "b")
    db.update_movement(mid, category="Comida", subcategory="Fuera")
    edited = lambda: next(p for method, p in reversed(bot) if method == "editMessageText")
    buttons = lambda: [b["callback_data"] for row in edited()["reply_markup"]["inline_keyboard"] for b in row]

    _press(f"e|{mid}")
    assert f"v|{mid}|Tocata Briceño" in buttons() and f"w|{mid}" in buttons()
    _press(f"v|{mid}|Tocata Briceño")
    assert db.get_movement(mid)["event"] == "Tocata Briceño" and "🎫 Tocata Briceño" in edited()["text"]

    _press(f"w|{mid}")  # nuevo: pide el nombre respondiendo
    prompt = bot[-1][1]["text"] if bot[-1][0] == "sendMessage" else next(
        p["text"] for m, p in reversed(bot) if m == "sendMessage")
    assert prompt.startswith(tg.EVENT_PROMPT)
    tg.handle_update({"message": {"chat": {"id": 42}, "text": "Viaje al sur",
                                  "reply_to_message": {"text": prompt}}})
    assert db.get_movement(mid)["event"] == "Viaje al sur"

    _press(f"v|{mid}|")  # quitar
    assert db.get_movement(mid)["event"] is None
