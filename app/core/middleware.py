"""Headers de seguridad agregados a todas las respuestas."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.core.config import AUTH_PREFIX, get_settings

# Páginas de documentación: cargan Swagger UI/ReDoc desde un CDN, así que no pueden llevar
# la Content-Security-Policy estricta de la API.
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

BASE_HEADERS = {
    # El navegador no "adivina" el tipo de contenido (evita ejecutar JSON como HTML/JS).
    "X-Content-Type-Options": "nosniff",
    # Nadie puede mostrar la API dentro de un <iframe> (clickjacking).
    "X-Frame-Options": "DENY",
    # No se filtra la URL de origen al seguir links.
    "Referrer-Policy": "no-referrer",
    # La API no necesita cámara, micrófono, ubicación, etc.
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
# La API solo devuelve JSON: no se permite cargar ni ejecutar nada.
API_CSP = "default-src 'none'; frame-ancestors 'none'"
# En producción el navegador recuerda por 2 años que el sitio es solo HTTPS.
HSTS = "max-age=63072000; includeSubDomains"


async def security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    path = request.url.path
    response.headers.update(BASE_HEADERS)
    if not path.startswith(DOCS_PATHS):
        response.headers["Content-Security-Policy"] = API_CSP
    if path.startswith(AUTH_PREFIX):
        # Tokens y datos de sesión: que ningún proxy ni el navegador los guarde en caché.
        response.headers["Cache-Control"] = "no-store"
    if get_settings().is_production:
        response.headers["Strict-Transport-Security"] = HSTS
    return response
