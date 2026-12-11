"""Errors for catalog secrets. None of these messages include a secret value."""
from __future__ import annotations


class CatalogSecretError(Exception):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class SecretUnavailable(CatalogSecretError):
    """The consumer is not bound to the named secret, or the secret is gone."""

    def __init__(self, full_name: str) -> None:
        self.full_name = full_name
        super().__init__(
            f"The catalog secret {full_name} is missing or not bound.",
            status_code=400,
        )


class SecretExpired(SecretUnavailable):
    """The secret exists and is bound, but its expiry date has passed."""

    def __init__(self, full_name: str) -> None:
        self.full_name = full_name
        CatalogSecretError.__init__(
            self,
            f"The catalog secret {full_name} has expired.",
            status_code=400,
        )


APP_SECRET_MISSING = "The catalog secret for this app is missing or not bound."


class AppSecretUnavailable(CatalogSecretError):
    def __init__(self) -> None:
        super().__init__(APP_SECRET_MISSING, status_code=400)
