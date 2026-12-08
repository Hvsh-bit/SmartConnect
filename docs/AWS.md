# Publicación de SmartConnect en AWS

**Estado de la entrega.** La URL pública y la evidencia remota están pendientes. El procedimiento requiere una cuenta de AWS autorizada, un entorno de demostración y un dominio con DNS administrable.

## Infraestructura

1. Crea una instancia EC2 con Ubuntu 24.04 en una subred pública. Asocia una dirección estable y crea el registro DNS `A` del dominio que se usará en la demostración.
2. Configura el grupo de seguridad de la instancia para recibir conexiones web en 80 y 443. Accede por Session Manager si está configurado o limita el puerto 22 a tu IP. Gunicorn escucha únicamente en `127.0.0.1:8000`.
3. Configura PostgreSQL en Amazon RDS sin acceso público y en la misma VPC. Permite 5432 desde el grupo de seguridad de la instancia EC2. Prepara una BD y un usuario de aplicación con permisos sobre su esquema y las migraciones.
4. Instala Python 3.12 con soporte para `venv` y Caddy desde las fuentes de paquetes correspondientes. Transfiere el código revisado a `/srv/smartconnect`, asigna ese directorio a un usuario de servicio sin privilegios y prepara `.venv` con `requirements.txt`. Excluye la base SQLite, la carpeta de dependencias local y el `.env` del Mac.

[Configuración de EC2 y RDS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/tutorial-connect-ec2-instance-to-rds-database.html) · [Instalación de Caddy](https://caddyserver.com/docs/install)

## Configuración de Django

Crea `/srv/smartconnect/.env` con permisos 0600 y acceso del usuario del servicio. Usa `.env.example` como referencia. Define:

- `APP_ENV=production`, `DJANGO_DEBUG=0` y `DJANGO_ALLOWED_HOSTS` igual al dominio, sin esquema.
- `DJANGO_SECRET_KEY` y `JWT_SIGNING_KEY` con valores aleatorios distintos. Si activas semillas remotas, genera credenciales específicas para esa BD.
- `POSTGRES_HOST` con el endpoint DNS de RDS, `POSTGRES_PORT=5432`, `POSTGRES_DB`, `POSTGRES_USER` y `POSTGRES_PASSWORD`.
- `POSTGRES_SSLMODE=verify-full` y `POSTGRES_SSLROOTCERT` con el camino absoluto al [certificado de CA de RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html).
- `PROJECT_AUTHORS` con los nombres de los integrantes, separados por comas.

Ejecuta como usuario del servicio y desde `/srv/smartconnect`:

```bash
.venv/bin/python manage.py check --deploy --fail-level WARNING
.venv/bin/python manage.py migrate --noinput
```

En una BD dedicada a datos ficticios de evaluación puedes configurar `DEMO_PASSWORD`, `DEMO_READER_KEY` y ejecutar `.venv/bin/python manage.py seed_demo --confirmar-demo`. Mantén las credenciales en el entorno privado de demostración.

## Gunicorn y HTTPS

Ejemplo de unidad systemd `/etc/systemd/system/smartconnect.service`. Crea antes el usuario Linux `smartconnect` y verifica que tenga permisos sobre la aplicación.

```ini
[Unit]
Description=SmartConnect
After=network-online.target
Wants=network-online.target

[Service]
User=smartconnect
WorkingDirectory=/srv/smartconnect
ExecStart=/srv/smartconnect/.venv/bin/gunicorn --no-control-socket --workers 1 --threads 4 --bind 127.0.0.1:8000 smartconnect.wsgi:application
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Aplica `sudo systemctl daemon-reload` y `sudo systemctl enable --now smartconnect`. En `/etc/caddy/Caddyfile`, sustituye el dominio por el real:

```caddyfile
api.smartconnect.example {
    reverse_proxy 127.0.0.1:8000
}
```

Valida `sudo caddy validate --config /etc/caddy/Caddyfile` y recarga Caddy con `sudo systemctl reload caddy`. Django reconoce HTTPS mediante el encabezado del proxy de confianza. El único proceso de Gunicorn comparte la caché de los límites entre sus hilos. Si se amplía a varios procesos o instancias, configura antes una caché compartida o un limitador en el borde.

[HTTPS automático de Caddy](https://caddyserver.com/docs/automatic-https) · [Encabezados del proxy inverso](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [Lista de verificación de Django](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)

## Evidencia remota para la entrega

Verifica `https://<dominio>/api/info/` y usa la URL HTTPS como `base_url` de la colección. Ejecuta autenticación, renovación, CRUD, asignación, paginación y los seis ingresos. Para cada ingreso conserva la solicitud y la respuesta, luego consulta el `intento_id` con la cuenta administradora y registra su evidencia. Incluye puerta equivocada, revocación y vencimiento. Para un vencimiento remoto reproducible, ajusta una invitación a 1 minuto y espera a que pase su `vence_en`.

Incorpora al informe la URL verificada, las capturas redactadas y el hash del código revisado. Oculta contraseñas, JWT, la clave del lector y códigos QR. Publica el proyecto en el repositorio acordado, revisa la rama en un pull request y registra el vínculo del repositorio y los aportes reales.
