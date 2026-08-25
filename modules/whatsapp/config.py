"""Configuration loading and WhatsApp address validation."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .exceptions import WhatsAppConfigurationError

_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_TWILIO_ENV_NAMES = {
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_API_KEY_SID",
    "TWILIO_API_KEY_SECRET",
    "TWILIO_WHATSAPP_FROM",
    "TWILIO_WHATSAPP_TO",
}


def load_twilio_env(path: str | Path, *, override: bool = False) -> bool:
    """Load only this package's keys from an env file.

    Restricting parsing to known keys lets a drop-in Edge module safely reuse a
    larger service env file even when unrelated lines use another dotenv syntax.
    """
    env_path = Path(path)
    if not env_path.is_file():
        return False
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name not in _TWILIO_ENV_NAMES:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if override or name not in os.environ:
            os.environ[name] = value
    return True


def normalize_mobile_number(value: str) -> str:
    """Return an E.164 number, accepting common 10-digit Indian input."""
    compact = re.sub(r"[\s()-]", "", str(value or "").strip())
    if compact.startswith("whatsapp:"):
        compact = compact[len("whatsapp:") :]
    if re.fullmatch(r"\d{10}", compact):
        compact = f"+91{compact}"
    elif re.fullmatch(r"91\d{10}", compact):
        compact = f"+{compact}"
    if not _E164.fullmatch(compact):
        raise WhatsAppConfigurationError(
            "WhatsApp number must be E.164 or a 10-digit Indian number."
        )
    return compact


def whatsapp_address(value: str) -> str:
    """Return Twilio's whatsapp:+E164 address format."""
    return f"whatsapp:{normalize_mobile_number(value)}"


@dataclass(frozen=True)
class WhatsAppConfig:
    """Credentials and defaults required by the Twilio Messages API."""

    account_sid: str
    from_number: str
    default_to: str
    auth_token: str | None = None
    api_key_sid: str | None = None
    api_key_secret: str | None = None
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        timeout_seconds: float = 15.0,
    ) -> "WhatsAppConfig":
        """Load the same TWILIO_* variables used by VisualAI-BackEnd."""
        env = os.environ if environ is None else environ

        def required(name: str) -> str:
            value = str(env.get(name, "")).strip()
            if not value:
                raise WhatsAppConfigurationError(
                    f"Missing required environment variable: {name}"
                )
            return value

        account_sid = required("TWILIO_ACCOUNT_SID")
        api_key_sid = str(env.get("TWILIO_API_KEY_SID", "")).strip() or None
        api_key_secret = str(env.get("TWILIO_API_KEY_SECRET", "")).strip() or None
        auth_token = str(env.get("TWILIO_AUTH_TOKEN", "")).strip() or None
        if bool(api_key_sid) != bool(api_key_secret) and not auth_token:
            raise WhatsAppConfigurationError(
                "Twilio API key credentials are incomplete and no auth token is set."
            )
        if not (api_key_sid and api_key_secret) and not auth_token:
            raise WhatsAppConfigurationError(
                "Set TWILIO_AUTH_TOKEN or both Twilio API key variables."
            )
        return cls(
            account_sid=account_sid,
            auth_token=auth_token,
            api_key_sid=api_key_sid,
            api_key_secret=api_key_secret,
            from_number=normalize_mobile_number(required("TWILIO_WHATSAPP_FROM")),
            default_to=normalize_mobile_number(required("TWILIO_WHATSAPP_TO")),
            timeout_seconds=float(timeout_seconds),
        )

    @property
    def basic_auth(self) -> tuple[str, str]:
        if self.api_key_sid and self.api_key_secret:
            return self.api_key_sid, self.api_key_secret
        return self.account_sid, str(self.auth_token)
