"""Synchronous Twilio WhatsApp client with no provider SDK dependency."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import requests

from .config import WhatsAppConfig, whatsapp_address
from .exceptions import WhatsAppConfigurationError, WhatsAppSendError


@dataclass(frozen=True)
class WhatsAppResult:
    sid: str
    status: str
    to: str


class WhatsAppClient:
    """Reusable client for Twilio WhatsApp text and public-URL media messages."""

    def __init__(
        self,
        config: WhatsAppConfig,
        *,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config
        self._session = session or requests.Session()

    @classmethod
    def from_env(cls, **kwargs: object) -> "WhatsAppClient":
        return cls(WhatsAppConfig.from_env(), **kwargs)

    def send(
        self,
        message: str,
        *,
        to: str | None = None,
        media_urls: str | Iterable[str] | None = None,
    ) -> WhatsAppResult:
        body = str(message or "").strip()
        if not body:
            raise WhatsAppConfigurationError("WhatsApp message cannot be empty.")

        data: list[tuple[str, str]] = [
            ("From", whatsapp_address(self.config.from_number)),
            ("To", whatsapp_address(to or self.config.default_to)),
            ("Body", body),
        ]
        if media_urls:
            urls = [media_urls] if isinstance(media_urls, str) else list(media_urls)
            data.extend(("MediaUrl", str(url).strip()) for url in urls if str(url).strip())

        url = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{self.config.account_sid}/Messages.json"
        )
        try:
            response = self._session.post(
                url,
                data=data,
                auth=self.config.basic_auth,
                timeout=self.config.timeout_seconds,
            )
        except requests.RequestException as error:
            raise WhatsAppSendError(f"Twilio request failed: {error}") from error

        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not response.ok:
            detail = payload.get("message") or response.text or response.reason
            raise WhatsAppSendError(
                f"Twilio rejected WhatsApp message ({response.status_code}): {detail}"
            )
        return WhatsAppResult(
            sid=str(payload.get("sid", "")),
            status=str(payload.get("status", "queued")),
            to=str(payload.get("to", whatsapp_address(to or self.config.default_to))),
        )

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "WhatsAppClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

