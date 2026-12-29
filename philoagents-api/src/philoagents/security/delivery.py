"""Verification-code delivery adapters.

``disabled`` is the default and fails closed. ``console`` is for explicit local
development and writes to stdout, never the application logger. SMTP and the
SMS webhook read configuration from the environment and surface only a
sanitized DeliveryError.
"""

from __future__ import annotations

from collections.abc import Mapping
from email.message import EmailMessage
import logging
import smtplib
import ssl

import httpx

logger = logging.getLogger(__name__)

PURPOSE_LABELS = {
    "register": "注册",
    "reset": "找回密码",
    "bind_email": "绑定邮箱",
    "bind_phone": "绑定手机号",
}


class DeliveryError(RuntimeError):
    """Delivery failed. Messages never contain contacts, codes, or credentials."""


class DeliveryConfigurationError(ValueError):
    """A fixed, safe delivery configuration error."""


def _label(purpose: str) -> str:
    return PURPOSE_LABELS.get(purpose, "账号验证")


def _email_message(email: str, purpose: str, code: str, sender: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Subject"] = "哲学小镇 · 柱廊 验证码"
    message.set_content(
        f"您正在{_label(purpose)}哲学小镇账号。\n验证码：{code}\n"
        "10 分钟内有效，单次使用，最多尝试 5 次。请勿向任何人泄露此验证码。"
    )
    return message


class DisabledEmailSender:
    """Fail closed without logging, formatting or transmitting a code."""

    def send_code(self, email: str, purpose: str, code: str) -> None:
        raise DeliveryError("Verification email is disabled")


class ConsoleEmailSender:
    """Explicit local development only; prints the code to the dev console."""

    def send_code(self, email: str, purpose: str, code: str) -> None:
        print(f"[dev-email] to={email} purpose={purpose} code={code}", flush=True)


class SmtpEmailSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
        timeout: float = 10.0,
    ):
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender
        self._timeout = timeout

    def send_code(self, email: str, purpose: str, code: str) -> None:
        message = _email_message(email, purpose, code, self._sender)
        try:
            if self._port == 465:
                server = smtplib.SMTP_SSL(
                    self._host,
                    self._port,
                    timeout=self._timeout,
                    context=ssl.create_default_context(),
                )
            else:
                server = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
            try:
                server.ehlo()
                if self._port != 465:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                if self._username:
                    server.login(self._username, self._password)
                server.send_message(message)
            finally:
                try:
                    server.quit()
                except Exception:
                    pass
        except Exception:
            raise DeliveryError("Verification email delivery failed") from None


class DisabledSmsSender:
    """Fail closed without logging, formatting or transmitting a code."""

    def send_code(self, phone: str, purpose: str, code: str) -> None:
        raise DeliveryError("Verification SMS is disabled")


class ConsoleSmsSender:
    """Explicit local development only; prints the code to the dev console."""

    def send_code(self, phone: str, purpose: str, code: str) -> None:
        print(f"[dev-sms] to={phone} purpose={purpose} code={code}", flush=True)


class WebhookSmsSender:
    def __init__(
        self,
        *,
        url: str,
        token: str = "",
        timeout: float = 10.0,
        client: httpx.Client | None = None,
    ):
        self._url = url
        self._token = token
        self._timeout = timeout
        self._client = client

    def send_code(self, phone: str, purpose: str, code: str) -> None:
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        payload = {
            "phone": phone,
            "purpose": purpose,
            "code": code,
            "message": (
                f"哲学小镇验证码：{code}。您正在{_label(purpose)}，"
                "10 分钟内有效，请勿泄露。"
            ),
        }
        try:
            if self._client is not None:
                response = self._client.post(
                    self._url, json=payload, headers=headers, timeout=self._timeout
                )
            else:
                response = httpx.post(
                    self._url, json=payload, headers=headers, timeout=self._timeout
                )
            if response.status_code >= 400:
                raise DeliveryError("Verification SMS delivery failed")
        except DeliveryError:
            raise
        except Exception:
            raise DeliveryError("Verification SMS delivery failed") from None


def build_email_sender(env: Mapping[str, str] | None = None):
    values = env if env is not None else {}
    mode = (values.get("EMAIL_MODE") or "disabled").strip().lower()
    if mode in ("", "disabled"):
        return DisabledEmailSender()
    if mode == "console":
        return ConsoleEmailSender()
    if mode == "smtp":
        host = values.get("SMTP_HOST") or ""
        username = values.get("SMTP_USERNAME") or ""
        password = values.get("SMTP_PASSWORD") or ""
        sender = values.get("SMTP_FROM") or ""
        try:
            port = int(values.get("SMTP_PORT") or "587")
        except ValueError:
            raise DeliveryConfigurationError("SMTP port must be an integer") from None
        if not host or not sender or not 1 <= port <= 65535:
            raise DeliveryConfigurationError(
                "Explicit SMTP host, port and from address required"
            )
        if username and not password:
            raise DeliveryConfigurationError("SMTP password required when username is set")
        return SmtpEmailSender(
            host=host,
            port=port,
            username=username,
            password=password,
            sender=sender,
        )
    raise DeliveryConfigurationError("Select an explicit email mode: disabled, console or smtp")


def build_sms_sender(env: Mapping[str, str] | None = None):
    values = env if env is not None else {}
    mode = (values.get("SMS_MODE") or "disabled").strip().lower()
    if mode in ("", "disabled"):
        return DisabledSmsSender()
    if mode == "console":
        return ConsoleSmsSender()
    if mode == "webhook":
        url = (values.get("SMS_WEBHOOK_URL") or "").strip()
        token = values.get("SMS_WEBHOOK_TOKEN") or ""
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
            raise DeliveryConfigurationError("SMS webhook URL must be http(s)")
        return WebhookSmsSender(url=url, token=token)
    raise DeliveryConfigurationError("Select an explicit SMS mode: disabled, console or webhook")
