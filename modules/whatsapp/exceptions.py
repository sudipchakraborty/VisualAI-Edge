"""WhatsApp package exceptions."""


class WhatsAppError(RuntimeError):
    """Base error raised by the WhatsApp package."""


class WhatsAppConfigurationError(WhatsAppError):
    """Raised when required credentials or addresses are invalid."""


class WhatsAppSendError(WhatsAppError):
    """Raised when Twilio rejects or cannot process a message."""

