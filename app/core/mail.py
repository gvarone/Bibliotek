"""Envío de emails.

Las rutas reciben un `Mailer` por dependencia y mandan los mails como tarea en segundo
plano (BackgroundTasks): la respuesta HTTP no espera al servidor SMTP, y el tiempo de
respuesta no revela qué camino tomó el código (p. ej. si el email ya estaba registrado).
"""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Annotated, Protocol

from fastapi import Depends, Request

from app.core.config import get_settings

logger = logging.getLogger("bibliotek.mail")


@dataclass(frozen=True, slots=True)
class Email:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


class SmtpMailer:
    def send(self, email: Email) -> None:
        settings = get_settings()
        message = EmailMessage()
        message["From"] = settings.mail_from
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                if settings.smtp_starttls:
                    smtp.starttls()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
        except OSError, smtplib.SMTPException:
            # Corre en segundo plano: no hay request a quien avisarle. Se registra sin el
            # cuerpo del mail (lleva tokens) ni la dirección (dato personal).
            logger.exception("No se pudo enviar el email %r", email.subject)


def get_mailer(request: Request) -> Mailer:
    """Mailer compartido, creado en el lifespan de app.main (los tests lo reemplazan)."""
    mailer: Mailer = request.app.state.mailer
    return mailer


MailerDep = Annotated[Mailer, Depends(get_mailer)]
