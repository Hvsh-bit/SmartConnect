# SmartConnect

API REST para gestionar terrenos residenciales y registrar ingresos simulados por tarjeta RFID, JWT móvil o código QR de invitación. Proyecto de Programación Back End (TI3041), INACAP La Serena.

## Inicio en el Mac preparado

```bash
cd ~/Desktop/SmartConnect
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Abre [la información de la API local](http://127.0.0.1:8000/api/info/). Para recorrer el resto, importa `postman/SmartConnect.postman_collection.json` en Postman o Apidog.

## Instalación desde una copia limpia

Usa Python 3.11. El proyecto incluye las migraciones y las versiones de las dependencias verificadas.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/preparar_entorno.py
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

El script crea `.env` con claves aleatorias y conserva un archivo existente. `seed_demo` conserva los datos cargados y puede ejecutarse de nuevo. En una BD vacía deja 100 personas, 100 terrenos, 101 viviendas, 101 accesos y 25 intentos históricos sintéticos. El nombre publicado por `/api/info/` se configura en `PROJECT_AUTHORS`, con un nombre por integrante separado por coma.

## Demostración en Postman o Apidog

Crea un entorno local, selecciona `base_url=http://127.0.0.1:8000` y configura `demo_password` y `reader_key` con los valores de `DEMO_PASSWORD` y `DEMO_READER_KEY` en `.env`. Los valores se ingresan en el entorno de prueba. Los scripts de Postman guardan los tokens y los IDs en ese entorno durante la sesión. En Apidog, configura los mismos valores manualmente si la importación omite los scripts.

| Cuenta | Escenario |
|---|---|
| `super_demo` | Administra globalmente los cuatro maestros y registra terrenos o vínculos entre terrenos. |
| `admin_demo` | Administra Condominio Demo, revisa su historial y modifica las duraciones. |
| `propietario_demo` | Administra Casa Demo 01. Puede invitar al portón vehicular mediante su permiso explícito. |
| `residente_demo` | Arrendatario con permiso para la puerta peatonal. Consulta sus intentos. |
| `trabajador_demo` | Autorizado para el portón vehicular mediante móvil y UID. Tiene vínculo con el terreno sin vivienda asignada. |
| `operador_demo` | Consulta los maestros de su terreno. |
| `externo_demo` | Administra los otros terrenos y sirve para verificar el aislamiento del Condominio Demo. |

Ejecuta la carpeta **Demostración** de la colección en orden. Empieza por iniciar sesión y descubrir los accesos. El lector se identifica como `lector-demo`. Las credenciales sintéticas para probar UID son `DEMO-ACTIVA` y `DEMO-BLOQUEADA`. El comando de semillas imprime los IDs de ambas puertas, que son 1 y 2 en una BD vacía.

Un `201` con `resultado: "denegado"` confirma que se registró el intento. Un `400`, `401`, `403`, `404` o `429` indica un error de solicitud o de gestión. Las respuestas permitidas simulan la autorización de entrada, sin operar puertas ni comprobar distancia física.

## Código y verificación

- `smartconnect/` configura Django, JWT, errores JSON y base de datos.
- `control/` contiene modelos, serializers, permisos por contexto, vistas y la lógica de ingreso.
- `control/management/commands/seed_demo.py` prepara los escenarios reproducibles.
- `docs/API.md` describe rutas, cuerpos, permisos, respuestas y consultas.
- `docs/diagrama-er.mmd` describe las entidades y cardinalidades. `docs/modelo-fisico-postgresql.sql` contiene el DDL de la migración inicial del dominio.
- `docs/Informe-SmartConnect.pdf` contiene arquitectura, modelo y evidencias. `docs/evidencia-local.json` contiene las solicitudes HTTP locales y sus registros persistidos, con las credenciales ocultas.

```bash
.venv/bin/python manage.py test
.venv/bin/python manage.py makemigrations --check --dry-run
```

Las pruebas usan una BD separada y verifican, entre otros escenarios, ambos canjes de un QR en paralelo. Con variables PostgreSQL, el usuario de prueba necesita permiso para crear la BD temporal.

## AWS y repositorio

La API pública de demostración está disponible en [https://35.90.88.226/api/info/](https://35.90.88.226/api/info/). La [guía de AWS](docs/AWS.md) describe la instalación en EC2 con Caddy, Gunicorn y PostgreSQL. La [evidencia remota](docs/evidencia-aws.json) incluye las solicitudes verificadas y los registros persistidos.

Usa `base_url=https://35.90.88.226` en la colección para consumir la API remota. En el Mac preparado, el archivo local `.env.aws` contiene los valores `demo_password` y `reader_key` de ese entorno. La ejecución local usa las credenciales de `.env`.

El proyecto se gestiona en el [repositorio privado de GitHub](https://github.com/Hvsh-bit/SmartConnect).
