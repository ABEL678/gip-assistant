"""Тесты SMTP-адаптера `EmailPort` (аудит S4).

Сети нет: `smtplib.SMTP` подменяется заглушкой-контекстным менеджером.
Проверяются: отказ при пустом `SMTP_HOST`, сборка `EmailMessage`
(From/To/Subject + plain text), `starttls`/`login` по настройкам и
преобразование `OSError`/`SMTPException` в `EmailDeliveryError` без утечки
текста письма и учётных данных.
"""

import smtplib
from typing import Any, Self

import pytest

from backend.src.adapters.notifications.email_sender import SmtpEmailSender
from backend.src.config.settings import validate_email_config
from backend.src.domain.ports.email_port import EmailDeliveryError


class _FakeSmtp:
    """Заглушка smtplib.SMTP: пишет вызовы, умеет падать по команде."""

    instances: list["_FakeSmtp"] = []
    fail_on: str | None = None
    error: Exception | None = None

    def __init__(
        self, host: str, port: int, timeout: float | None = None
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.started_tls = False
        self.logged_in: tuple[str, str] | None = None
        self.message: Any = None
        _FakeSmtp.instances.append(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None

    def _maybe_fail(self, action: str) -> None:
        if _FakeSmtp.fail_on == action:
            raise _FakeSmtp.error or smtplib.SMTPException("boom")

    def starttls(self) -> None:
        self._maybe_fail("starttls")
        self.started_tls = True

    def login(self, user: str, password: str) -> None:
        self._maybe_fail("login")
        self.logged_in = (user, password)

    def send_message(self, message: Any) -> None:
        self._maybe_fail("send_message")
        self.message = message


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch):
    _FakeSmtp.instances = []
    _FakeSmtp.fail_on = None
    _FakeSmtp.error = None
    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)
    return _FakeSmtp


def _sender(**overrides) -> SmtpEmailSender:
    params = {
        "host": "smtp.example.ru",
        "port": 587,
        "user": "",
        "password": "",
        "sender": "noreply@gip-assistant.ru",
        "use_tls": True,
        "timeout_seconds": 5.0,
    }
    params.update(overrides)
    return SmtpEmailSender(**params)


class TestDelivery:
    async def test_empty_host_refuses_to_send(self):
        """Пустой SMTP_HOST — отказ транспорта, а не тихое «отправлено»."""
        sender = _sender(host="")

        with pytest.raises(EmailDeliveryError):
            await sender.send(to="ivan@example.com", subject="Тема", text="Тело")

        assert _FakeSmtp.instances == []

    async def test_message_is_built_for_recipient(self, fake_smtp):
        sender = _sender()

        await sender.send(
            to="ivan@example.com", subject="Подтверждение", text="Тело письма"
        )

        smtp = fake_smtp.instances[0]
        assert (smtp.host, smtp.port, smtp.timeout) == ("smtp.example.ru", 587, 5.0)
        message = smtp.message
        assert message["To"] == "ivan@example.com"
        assert message["From"] == "noreply@gip-assistant.ru"
        assert message["Subject"] == "Подтверждение"
        assert "Тело письма" in message.get_content()
        assert message.get_content_type() == "text/plain"
        assert smtp.started_tls is True
        # Пустой SMTP_USER — login не вызывается (анонимная отправка).
        assert smtp.logged_in is None

    async def test_login_only_with_user(self, fake_smtp):
        sender = _sender(user="robot", password="secret")

        await sender.send(to="ivan@example.com", subject="Тема", text="Тело")

        assert fake_smtp.instances[0].logged_in == ("robot", "secret")

    async def test_tls_can_be_disabled(self, fake_smtp):
        sender = _sender(use_tls=False)

        await sender.send(to="ivan@example.com", subject="Тема", text="Тело")

        assert fake_smtp.instances[0].started_tls is False


class TestFailures:
    @pytest.mark.parametrize("action", ["starttls", "login", "send_message"])
    async def test_smtp_errors_become_delivery_error(self, fake_smtp, action, caplog):
        _FakeSmtp.fail_on = action
        _FakeSmtp.error = smtplib.SMTPException("отказ сервера")
        sender = _sender(user="robot", password="secret")

        with pytest.raises(EmailDeliveryError) as err:
            await sender.send(
                to="ivan@example.com", subject="Тема", text="Тело письма"
            )

        # Наружу — ни текста письма, ни учётных данных, ни адресата.
        assert "Тело письма" not in str(err.value)
        assert "secret" not in str(err.value)
        assert "ivan@example.com" not in str(err.value)
        assert "ivan@example.com" not in caplog.text

    async def test_os_error_becomes_delivery_error(self, fake_smtp):
        _FakeSmtp.fail_on = "send_message"
        _FakeSmtp.error = OSError("нет маршрута")

        with pytest.raises(EmailDeliveryError):
            await _sender().send(
                to="ivan@example.com", subject="Тема", text="Тело"
            )


class TestConfigValidation:
    """Аудит M4: localhost не уезжает в письмо молча."""

    def test_public_url_passes(self):
        validate_email_config("prod", "https://gip-assistant.ru", "smtp.example.ru")

    def test_prod_with_smtp_and_empty_base_url_fails(self):
        with pytest.raises(RuntimeError):
            validate_email_config("prod", "", "smtp.example.ru")

    def test_prod_with_smtp_and_localhost_fails(self):
        with pytest.raises(RuntimeError):
            validate_email_config(
                "prod", "http://localhost:5173", "smtp.example.ru"
            )

    def test_prod_without_smtp_only_warns(self, caplog):
        validate_email_config("prod", "", "")

        assert "APP_PUBLIC_BASE_URL" in caplog.text

    def test_dev_with_localhost_only_warns(self, caplog):
        validate_email_config("dev", "http://localhost:5173", "smtp.example.ru")

        assert "APP_PUBLIC_BASE_URL" in caplog.text


def test_settings_defaults_have_no_silent_localhost():
    """Дефолт `APP_PUBLIC_BASE_URL` больше не указывает на localhost."""
    from backend.src.config import Settings

    assert Settings.model_fields["APP_PUBLIC_BASE_URL"].default == ""
    assert (
        Settings.model_fields[
            "EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS"
        ].default
        > 0
    )
