"""Límites de intentos de los endpoints de autenticación."""

from datetime import timedelta

from fastapi import Request

from app.core.rate_limit import Limit

# Logins fallidos: por cuenta (frena adivinar la contraseña de alguien desde muchas IPs) y
# por IP (frena probar muchas cuentas desde una IP). Un login correcto limpia el contador
# de la cuenta.
LOGIN_FAILURES_PER_ACCOUNT = Limit("login_failed_account", 5, timedelta(minutes=15))
LOGIN_FAILURES_PER_IP = Limit("login_failed_ip", 20, timedelta(minutes=15))

# Acciones que mandan emails: frena el spam a casillas ajenas.
REGISTER_PER_IP = Limit("register_ip", 10, timedelta(hours=1))
RESEND_PER_IP = Limit("resend_verification_ip", 5, timedelta(hours=1))
RESEND_PER_EMAIL = Limit("resend_verification_email", 3, timedelta(hours=1))
FORGOT_PASSWORD_PER_IP = Limit("forgot_password_ip", 5, timedelta(hours=1))
FORGOT_PASSWORD_PER_EMAIL = Limit("forgot_password_email", 3, timedelta(hours=1))


def account_key(identifier: str) -> str:
    """Clave del contador de logins fallidos de una cuenta (username o email, sin mayúsculas)."""
    return f"account:{identifier.strip().lower()}"


def client_ip(request: Request) -> str:
    """IP del cliente. Detrás de un proxy (en el deploy) uvicorn debe correr con
    --proxy-headers y --forwarded-allow-ips para que esta sea la IP real y no la del proxy."""
    return request.client.host if request.client else "unknown"
