"""Textos de los emails de autenticación."""

from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.mail import Email
from app.users.models import User


def _greeting(user: User) -> str:
    return f"Hola {user.display_name or user.username},"


def verification_email(user: User, token: str) -> Email:
    settings = get_settings()
    link = f"{settings.frontend_url}/verify-email?{urlencode({'token': token})}"
    return Email(
        to=user.email,
        subject="Confirmá tu cuenta de Bibliotek",
        body=(
            f"{_greeting(user)}\n\n"
            "Para activar tu cuenta de Bibliotek, abrí este link:\n\n"
            f"{link}\n\n"
            f"El link vence en {settings.email_token_ttl_hours} horas.\n"
            "Si no creaste una cuenta, ignorá este mensaje.\n"
        ),
    )


def account_exists_email(user: User) -> Email:
    """Se manda cuando alguien intenta registrarse con un email que ya tiene cuenta.

    La API responde igual que en un registro nuevo (no revela que el email existe); el
    aviso le llega solo al dueño real de la casilla.
    """
    return Email(
        to=user.email,
        subject="Intento de registro en Bibliotek",
        body=(
            f"{_greeting(user)}\n\n"
            "Alguien intentó crear una cuenta de Bibliotek con este email, pero ya tenés "
            f"una: tu usuario es «{user.username}».\n\n"
            "Si fuiste vos, iniciá sesión con tu contraseña. Si no fuiste vos, no hace falta "
            "que hagas nada: tu cuenta sigue igual.\n"
        ),
    )
