import pytest


@pytest.fixture(autouse=True)
def disable_live_bot(monkeypatch):
    # При тестовом запуске не читаем обновления и не рассылаем сообщения.
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
