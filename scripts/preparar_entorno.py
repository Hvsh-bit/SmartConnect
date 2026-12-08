"""Genera el archivo .env local con claves aleatorias, conservando uno existente."""
import os
from pathlib import Path
from secrets import token_urlsafe

proyecto = Path(__file__).resolve().parents[1]
contenido = (proyecto / ".env.example").read_text(encoding="utf-8")
for nombre, longitud in (
    ("DJANGO_SECRET_KEY", 48), ("JWT_SIGNING_KEY", 48),
    ("DEMO_PASSWORD", 18), ("DEMO_READER_KEY", 32),
):
    contenido = contenido.replace(f"{nombre}=\n", f"{nombre}={token_urlsafe(longitud)}\n")

try:
    descriptor = os.open(proyecto / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    print("El archivo .env ya existe. Se conservó su contenido.")
else:
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        archivo.write(contenido)
    print("Archivo .env local creado.")
