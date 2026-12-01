"""`.env.example` tiene que estar sincronizado con la configuración real.

Evita dos errores silenciosos: documentar una variable que nadie lee (p. ej. tras renombrar
un setting) y agregar un setting obligatorio que el ejemplo no menciona (la app no arranca
para quien clona el repo).
"""

import re
from pathlib import Path

from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent


def _example_keys() -> set[str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^([A-Z][A-Z0-9_]*)=", text, flags=re.MULTILINE))


def _compose_keys() -> set[str]:
    """Variables que docker-compose.yml lee del .env (`${VAR}` o `${VAR:?mensaje}`)."""
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    return set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", text))


def _settings_keys() -> set[str]:
    return {name.upper() for name in Settings.model_fields}


def test_env_example_no_documenta_variables_que_nadie_lee() -> None:
    sobrantes = _example_keys() - _settings_keys() - _compose_keys()
    assert not sobrantes, f"En .env.example pero no en Settings ni en docker-compose: {sobrantes}"


def test_env_example_incluye_los_settings_obligatorios() -> None:
    obligatorios = {name.upper() for name, f in Settings.model_fields.items() if f.is_required()}
    faltantes = obligatorios - _example_keys()
    assert not faltantes, f"Settings obligatorios que faltan en .env.example: {faltantes}"


def test_env_example_incluye_las_variables_de_docker_compose() -> None:
    faltantes = _compose_keys() - _example_keys()
    assert not faltantes, (
        f"docker-compose.yml usa variables que faltan en .env.example: {faltantes}"
    )
