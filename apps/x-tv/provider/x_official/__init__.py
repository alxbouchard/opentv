"""Adaptateur X API v2 officielle (stdlib, transport injecté). Contrat : ../README.md."""
from .provider import (KIND_BOOKMARK, KIND_LIKE, STATUS_ACCEPTED, STATUS_CONFIRMED, STATUS_DENIED, STATUS_UNKNOWN,
                       CapabilityDisabled, Credential, ProviderConfig, ProviderError, XOfficialProvider)
from .transport import HttpRequest, HttpResponse, TransportError, UrllibTransport

__all__ = [
    "XOfficialProvider", "ProviderConfig", "Credential", "ProviderError", "CapabilityDisabled",
    "HttpRequest", "HttpResponse", "TransportError", "UrllibTransport",
    "KIND_LIKE", "KIND_BOOKMARK", "STATUS_CONFIRMED", "STATUS_ACCEPTED", "STATUS_DENIED", "STATUS_UNKNOWN",
]
