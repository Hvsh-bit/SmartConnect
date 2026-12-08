# SmartConnect en AWS

| Dato | Valor |
|---|---|
| URL base | [https://35.90.88.226](https://35.90.88.226) |
| Información pública | [GET /api/info/](https://35.90.88.226/api/info/) |
| Región | Oregón, us-west-2 |
| Instancia | EC2 t3.micro, Ubuntu Server 24.04 LTS |
| Proxy y certificado | Caddy y certificado público de Let's Encrypt para la IPv4 |
| Aplicación | Django y Gunicorn en 127.0.0.1:8000 |
| Base de datos | PostgreSQL en la misma instancia, mediante un socket Unix |
| Código desplegado | `0b2e9638d6643b77f4e2db8083e0398aa7719337` |

## Topología y configuración

La instalación de demostración usa una sola instancia. El grupo de seguridad permite 80 y 443 desde Internet y limita SSH a la IP usada para la instalación. El puerto de Gunicorn queda ligado a loopback. PostgreSQL escucha mediante socket Unix y autentica al usuario de servicio por identidad del sistema operativo. El volumen EBS raíz está cifrado.

Caddy escucha en 443 y redirige HTTP a HTTPS. La IPv4 pública se configura como SNI predeterminado para clientes que se conectan directamente por IP. Obtiene y renueva automáticamente un certificado para la IPv4 con el perfil `shortlived` de Let's Encrypt. Django reconoce HTTPS a través del proxy y se inicializa con `APP_ENV=production` y `DJANGO_DEBUG=0`. La aplicación usa un solo proceso de Gunicorn con cuatro hilos para compartir los límites por IP.

El archivo `/srv/smartconnect/.env` contiene claves independientes de Django y JWT y la configuración de PostgreSQL. Está restringido a root y al grupo del servicio. El servidor tiene una base con datos ficticios y credenciales propias de demostración. Para usar Postman desde el Mac preparado, copia `base_url`, `demo_password` y `reader_key` del archivo local `.env.aws`, que queda fuera de Git.

[Certificados de IP de Let's Encrypt](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability) · [Proxy inverso de Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

## Reproducir la instalación

1. Crea una instancia Ubuntu Server 24.04 x86_64, con IPv4 pública, acceso por clave SSH y un volumen raíz cifrado. Habilita 80 y 443 y limita 22 a la IP del administrador.
2. Empaqueta el commit a desplegar con `git archive --format=tar.gz --output=smartconnect-release.tar.gz HEAD` y transfiérelo a `/home/ubuntu/smartconnect-release.tar.gz` en la instancia. Transfiere también `deploy/instalar-ec2.sh`.
3. Ejecuta `sudo bash instalar-ec2.sh <IPv4-pública> <hash-del-commit>`. El script instala las dependencias, prepara PostgreSQL, configura los servicios, aplica migraciones, carga las semillas de demostración y arranca Caddy. Valida la integridad del binario de Caddy antes de instalarlo.
4. Comprueba que `curl --fail https://<IPv4-pública>/api/info/` devuelve 200 con validación del certificado habilitada. Consulta `sudo systemctl status smartconnect caddy postgresql` para revisar el estado de los servicios.

La IPv4 asignada puede cambiar si se detiene y vuelve a iniciar la instancia. En ese caso, actualiza `DJANGO_ALLOWED_HOSTS`, el sitio TLS de Caddy y el `base_url` que utilices para las pruebas.

## Pruebas desde AWS

Se incluye la [evidencia HTTP remota](evidencia-aws.json) y la [captura de la ruta pública](capturas/aws-info.png). Se verificaron 60 solicitudes con 122 aserciones mediante Newman, además de dos canjes HTTPS simultáneos para una misma invitación. El historial confirma que los intentos quedaron persistidos en PostgreSQL.
