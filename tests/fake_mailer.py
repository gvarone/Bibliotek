import re
from dataclasses import dataclass, field

from app.core.mail import Email


@dataclass
class FakeMailer:
    """Guarda los emails en memoria en vez de mandarlos."""

    sent: list[Email] = field(default_factory=list)

    def send(self, email: Email) -> None:
        self.sent.append(email)

    def to(self, address: str) -> list[Email]:
        return [email for email in self.sent if email.to == address]

    def last_token(self, address: str) -> str:
        """Token del último link (verificación o reset de contraseña) enviado a `address`."""
        match = re.search(r"token=([\w-]+)", self.to(address)[-1].body)
        assert match, "el email no tiene link con token"
        return match.group(1)
