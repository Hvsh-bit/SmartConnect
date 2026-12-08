# Contrato HTTP de SmartConnect

Base local `http://127.0.0.1:8000`. Los ejemplos suponen la carga inicial de `seed_demo`. Envía cuerpos con `Content-Type: application/json`. Todas las rutas llevan barra final.

## Autenticación y roles

| Identidad | Alcance |
|---|---|
| Superusuario de Django | Gestión global. Registra terrenos, reasigna administradores y vincula personas existentes a otros terrenos. Para emitir una invitación necesita una persona activa asociada. |
| Administrador de terreno | Gestiona los maestros de los terrenos que administra, sus personas, viviendas, autorizaciones, invitaciones e historial. Puede cambiar duraciones. |
| Propietario administrador | Gestiona ocupaciones de sus viviendas. Para invitar necesita un permiso activo con `puede_invitar` en la puerta y una vivienda que administre en el mismo terreno. |
| Otros residentes y trabajadores | Consultan su propio historial y usan sus autorizaciones de ingreso. El trabajador puede ingresar sin ocupación. |
| Operador | Consulta maestros en su terreno. Cada ingreso exige el permiso aplicable. |
| Lector | El encabezado `Authorization: Lector <identificador>:<clave>` lo vincula a una puerta. Consultar un UID requiere esta identidad de dispositivo. |
| Invitado | Canjea el código QR en la puerta indicada, sin cuenta. |

`POST /api/token/` recibe `{"username":"trabajador_demo","password":"<contraseña demo>"}` y devuelve `200 {"access":"<JWT>","refresh":"<JWT>"}`. Envía `Authorization: Bearer <access>` en las rutas protegidas. El JWT de acceso dura 15 minutos. `POST /api/token/refresh/` recibe `{"refresh":"<JWT>"}` y devuelve `200 {"access":"<JWT nuevo>"}`. La renovación vence al día. Ambos endpoints se limitan en conjunto a 20 solicitudes por minuto por IP.

`GET /api/info/` devuelve `200 {"autor":["Harold Concha"],"asignatura":"Programación Back End","proyecto":"SmartConnect","descripcion":"API de control de ingreso por UID, móvil e invitación QR.","version":"1.0"}`.

## Maestros

Cada fila admite `GET /api/{recurso}/` (200), `POST` a la colección (201), `GET /api/{recurso}/{id}/` (200), `PUT` con los datos completos o `PATCH` parcial (200), y `DELETE` al detalle (204 con cuerpo vacío). Los cuerpos de ejemplo para creación se indican a continuación. Las respuestas individuales de creación o modificación incluyen `id` y los campos del maestro. Los nombres se recortan y admiten entre 3 y 120 caracteres.

| Recurso | Ejemplo de creación | Ejemplo de respuesta 201 | Alcance |
|---|---|---|---|
| `personas` | `{"nombre":"Elisa Vera","terreno":1,"rol_terreno":"miembro"}` | `{"id":101,"nombre":"Elisa Vera","activo":true}` | Admin crea con vínculo. Cambia o elimina personas de su ámbito administrativo completo. `rol_terreno` permite `miembro`, `trabajador` u `operador` al crear. |
| `terrenos` | `{"nombre":"Nuevo Condominio","administrador":1}` | `{"id":101,"nombre":"Nuevo Condominio","administrador":1,"duracion_invitaciones":30}` | Alta y cambio de responsable por superusuario. Los administradores gestionan sus terrenos. |
| `viviendas` | `{"nombre":"Casa 07","terreno":1}` | `{"id":102,"nombre":"Casa 07","terreno":1}` | Administra el responsable del terreno. Ocupantes ven sus propias viviendas. |
| `accesos` | `{"nombre":"Puerta lateral","terreno":1,"activo":true}` | `{"id":102,"nombre":"Puerta lateral","terreno":1,"activo":true}` | Gestiona el administrador. Las personas vinculadas pueden consultar los puntos de su terreno. |

Para personas, `terreno` y `rol_terreno` se envían únicamente al crear. En vivienda y acceso, conserva el terreno original al actualizar. `PATCH /api/terrenos/1/duracion/` recibe `{"duracion_minutos":45}` y devuelve el terreno actualizado (200). Registra el valor anterior y el nuevo, junto con el actor y la fecha.

La afiliación a varios terrenos se gestiona con `POST /api/vinculos/`, superusuario, cuerpo `{"persona":5,"terreno":2,"rol":"trabajador"}`, respuesta `201 {"id":99,"persona":5,"terreno":2,"rol":"trabajador"}`. `GET /api/vinculos/` es un listado por terrenos administrados.

`POST /api/asignaciones/` recibe `{"persona":8,"vivienda":1,"rol":"arrendatario"}` y devuelve `201 {"id":97,"persona":8,"vivienda":1,"rol":"arrendatario"}`. La persona debe estar activa y vinculada al terreno como miembro. El propietario administrador asigna o elimina participaciones como `propietario` o `arrendatario` en su vivienda. El rol `propietario_admin` lo asigna el administrador de terreno. `GET /api/asignaciones/` lista las asignaciones visibles. `DELETE /api/asignaciones/{id}/` devuelve 204.

`POST /api/autorizaciones/` recibe `{"persona":5,"acceso":1,"activo":true,"puede_invitar":false}` y añade un `id` al objeto de respuesta (201). El administrador solo selecciona personas activas vinculadas a su terreno; también puede seleccionar al responsable del terreno. `GET /api/autorizaciones/` lista las autorizaciones administradas. `PATCH /api/autorizaciones/{id}/` recibe `{"activo":false}` o `{"puede_invitar":true}` y devuelve el objeto actualizado (200).

Las cuentas de Django y el aprovisionamiento de lectores y tarjetas de demostración se cargan por `seed_demo`. Para registrar una cuenta nueva, vincularla con `Persona.usuario` o leer los modelos operativamente, el responsable técnico utiliza los modelos de Django desde `manage.py shell`. Las rutas de gestión requieren JWT y no exponen contraseñas, hashes de lector ni UID de terceros.

## Ingresos

| Ruta POST | Identidad | Cuerpo de ejemplo | Regla |
|---|---|---|---|
| `/api/accesos/uid/` | Lector | `{"uid":"DEMO-ACTIVA","acceso":1}` | El lector debe estar activo y vinculado al acceso. El UID se normaliza a mayúsculas y debe identificar una tarjeta activa. Se verifica la persona y su autorización. |
| `/api/accesos/movil/` | JWT | `{"acceso":1}` | Solo cuenta la persona del JWT. Se comprueba que ella y la puerta estén activas y que haya un permiso activo. La cercanía se simula. |
| `/api/accesos/invitacion/` | Público | `{"codigo_qr":"<código emitido>","acceso":1}` | La puerta debe coincidir y estar activa. El código debe estar vigente, sin revocar y sin uso previo. Límite de 30 por minuto por IP en el proceso del servidor. |

Ejemplo permitido móvil o UID, `201 {"intento_id":26,"resultado":"permitido","motivo":"Autorización vigente","acceso":{"id":1,"nombre":"Portón vehicular"}}`.

Ejemplo permitido QR, `201 {"intento_id":30,"resultado":"permitido","motivo":"Invitación vigente","acceso":{"id":1,"nombre":"Portón vehicular"},"persona":{"nombre":"Camila Soto","tipo":"invitado"},"invitacion_estado":"utilizada"}`.

Ejemplo denegado, `201 {"intento_id":31,"resultado":"denegado","motivo":"Invitación ya utilizada"}`. El intento se guarda y el rechazo no incluye datos personales. Un código desconocido guarda un intento sin identidad asociada. Un intento en puerta equivocada no consume el QR.

## Invitaciones y auditoría

| Ruta | Entrada o resultado | Alcance |
|---|---|---|
| `POST /api/invitaciones/` | `{"nombre_invitado":"Camila Soto","acceso":1}` → 201 con `id`, `nombre_invitado`, `solicitante`, `acceso`, `creada_en`, `duracion_minutos`, `vence_en`, `estado`, `codigo_qr` y `link_qr`. | Administrador del terreno o propietario administrador autorizado. |
| `GET /api/invitaciones/`, `GET /api/invitaciones/{id}/` | 200; colección paginada o el mismo objeto de la creación, con estado actual. | Solicitante o administrador del terreno. |
| `GET /api/invitaciones/{id}/qr/` | 200 `image/png`. El QR codifica exactamente `codigo_qr`. Se comparte la imagen con el invitado. | Solicitante o administrador del terreno. |
| `PATCH /api/invitaciones/{id}/duracion/` | `{"duracion_minutos":75}` → 200 con la invitación actualizada y el código original. | Administrador del terreno, solo invitaciones vigentes. |
| `POST /api/invitaciones/{id}/revocar/` | `{}` → `200 {"id":42,"estado":"revocada"}`. | Solicitante o administrador del terreno, solo invitaciones vigentes. |
| `GET /api/cambios-duracion/`, `GET /api/cambios-duracion/{id}/` | 200 con registros `{"id":1,"terreno":1,"invitacion":null,"actor":1,"anterior":30,"nueva":45,"fecha":"<ISO 8601>"}`. | Administrador del terreno. `invitacion: null` indica un cambio del predeterminado. |
| `GET /api/intentos/`, `GET /api/intentos/{id}/` | 200 con registros que contienen `id`, `fecha`, `acceso`, `medio`, `resultado`, `motivo`, `persona`, `invitacion`, `solicitante` y `nombre_invitado`. Los campos de identidad que no aplican son nulos. | Usuarios ven sus intentos personales. Los administradores ven los de sus terrenos. Se reservan los datos QR cuando la puerta intentada pertenece a otro terreno. |

La duración es de 30 minutos por defecto. Su rango válido es de 1 a 1440 minutos. Cambiar el predeterminado afecta las invitaciones nuevas. El ajuste individual calcula `vence_en = creada_en + duracion_minutos`, por lo que acortar el plazo puede vencer la invitación en el acto. El código permanece igual. La transacción de canje bloquea la invitación, valida y guarda su consumo junto al intento. Una restricción única parcial impone un máximo de un intento permitido por invitación.

## Paginación y orden

Las colecciones devuelven `{"count":25,"next":"<URL>","previous":null,"results":[...]}`. Parámetros `page` (empieza en 1), `page_size` (10 por defecto, máximo 50) y `ordering` (campos separados por coma, prefijo `-` para descendente). Se agrega `id` ascendente para desempatar si se omite. El alcance se aplica al conjunto antes de ordenar y paginar.

| Colección | Atributos disponibles | Orden por defecto |
|---|---|---|
| personas | id, nombre, activo | id |
| terrenos | id, nombre, duracion_invitaciones | id |
| viviendas | id, nombre, terreno | id |
| accesos | id, nombre, terreno, activo | id |
| vínculos | id, terreno, persona, rol | id |
| asignaciones | id, vivienda, persona, rol | id |
| autorizaciones | id, acceso, persona, activo, puede_invitar | id |
| invitaciones | id, creada_en, vence_en, acceso, duracion_minutos | -creada_en,id |
| intentos | id, fecha, acceso, medio, resultado | -fecha,id |
| cambios-duracion | id, fecha, terreno, invitacion, actor | -fecha,id |

Ejemplos `GET /api/intentos/?page=1&ordering=id`, `GET /api/intentos/?page=2&ordering=id` y `GET /api/intentos/?page=1&ordering=-id`. Se ofrecen alcance de permisos, paginación y ordenamiento. El proyecto prescinde de filtros por campos para mantener los contratos de consulta simples.

## Códigos de error

| Estado | Ejemplo |
|---|---|
| 400 | `{"duracion_minutos":["Asegúrese de que este valor es mayor o igual a 1."]}` o `{"campo":"Campo no admitido."}`. |
| 401 | `{"detail":"Las credenciales de autenticación no se proveyeron."}`, token inválido o credencial de lector inválida. |
| 403 | `{"detail":"No puedes emitir una invitación para ese acceso."}` o lector válido en una puerta que no le corresponde. |
| 404 | `{"detail":"Ruta no encontrada."}` al consultar una ruta inexistente con `DEBUG=False`. Objeto inexistente o fuera de la vista autorizada devuelve también 404 con detalle JSON. |
| 405 | Método no disponible. Por ejemplo, editar o borrar un intento. |
| 409 | Una eliminación rompería referencias, o la invitación ya no está vigente para una modificación. |
| 415 | El cuerpo usa un formato distinto de JSON. |
| 429 | Se superó el límite de solicitudes de autenticación o canje. |
