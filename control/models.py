from django.conf import settings
from django.core.validators import MaxValueValidator, MinLengthValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

DURACION_MIN = 1
DURACION_MAX = 1440
DURACION_INICIAL = 30


def duracion(**kwargs):
    return models.PositiveSmallIntegerField(
        validators=[MinValueValidator(DURACION_MIN), MaxValueValidator(DURACION_MAX)],
        **kwargs,
    )


class Persona(models.Model):
    nombre = models.CharField(max_length=120, validators=[MinLengthValidator(3)])
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name="persona",
    )
    activo = models.BooleanField(default=True)


class Terreno(models.Model):
    nombre = models.CharField(max_length=120, validators=[MinLengthValidator(3)])
    administrador = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="administra")
    duracion_invitaciones = duracion(default=DURACION_INICIAL)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(duracion_invitaciones__range=(1, 1440)), name="terreno_duracion_valida"),
        ]


class VinculoTerreno(models.Model):
    class Rol(models.TextChoices):
        MIEMBRO = "miembro", "Miembro"
        TRABAJADOR = "trabajador", "Trabajador"
        OPERADOR = "operador", "Operador"

    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="vinculos")
    terreno = models.ForeignKey(Terreno, on_delete=models.PROTECT, related_name="vinculos")
    rol = models.CharField(max_length=12, choices=Rol.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["persona", "terreno"], name="vinculo_persona_terreno_unico"),
            models.CheckConstraint(condition=Q(rol__in=["miembro", "trabajador", "operador"]), name="vinculo_rol_valido"),
        ]


class Vivienda(models.Model):
    terreno = models.ForeignKey(Terreno, on_delete=models.PROTECT, related_name="viviendas")
    nombre = models.CharField(max_length=120, validators=[MinLengthValidator(3)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["terreno", "nombre"], name="vivienda_nombre_por_terreno"),
        ]


class Ocupacion(models.Model):
    class Rol(models.TextChoices):
        PROPIETARIO_ADMIN = "propietario_admin", "Propietario administrador"
        PROPIETARIO = "propietario", "Propietario"
        ARRENDATARIO = "arrendatario", "Arrendatario"

    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="ocupaciones")
    vivienda = models.ForeignKey(Vivienda, on_delete=models.PROTECT, related_name="ocupaciones")
    rol = models.CharField(max_length=20, choices=Rol.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["persona", "vivienda"], name="ocupacion_persona_vivienda_unica"),
            models.CheckConstraint(
                condition=Q(rol__in=["propietario_admin", "propietario", "arrendatario"]),
                name="ocupacion_rol_valido",
            ),
        ]


class Acceso(models.Model):
    terreno = models.ForeignKey(Terreno, on_delete=models.PROTECT, related_name="accesos")
    nombre = models.CharField(max_length=120, validators=[MinLengthValidator(3)])
    activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["terreno", "nombre"], name="acceso_nombre_por_terreno"),
        ]


class Autorizacion(models.Model):
    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="autorizaciones")
    acceso = models.ForeignKey(Acceso, on_delete=models.PROTECT, related_name="autorizaciones")
    activo = models.BooleanField(default=True)
    puede_invitar = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["persona", "acceso"], name="autorizacion_persona_acceso_unica"),
        ]


class CredencialRFID(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = "activa", "Activa"
        BLOQUEADA = "bloqueada", "Bloqueada"

    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="credenciales")
    uid = models.CharField(max_length=64, unique=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.ACTIVA)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(estado__in=["activa", "bloqueada"]), name="rfid_estado_valido"),
        ]


class Lector(models.Model):
    acceso = models.ForeignKey(Acceso, on_delete=models.PROTECT, related_name="lectores")
    identificador = models.SlugField(max_length=64, unique=True)
    clave_hash = models.CharField(max_length=64)
    activo = models.BooleanField(default=True)


class Invitacion(models.Model):
    solicitante = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="invitaciones")
    acceso = models.ForeignKey(Acceso, on_delete=models.PROTECT, related_name="invitaciones")
    nombre_invitado = models.CharField(max_length=120, validators=[MinLengthValidator(3)])
    codigo_qr = models.CharField(max_length=64, unique=True, editable=False)
    creada_en = models.DateTimeField(default=timezone.now, editable=False)
    duracion_minutos = duracion()
    vence_en = models.DateTimeField()
    usada_en = models.DateTimeField(null=True, blank=True)
    revocada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(duracion_minutos__range=(1, 1440)), name="invitacion_duracion_valida"),
            models.CheckConstraint(
                condition=Q(usada_en__isnull=True) | Q(revocada_en__isnull=True), name="invitacion_cierre_exclusivo",
            ),
        ]

    def estado(self, ahora=None):
        if self.usada_en:
            return "utilizada"
        if self.revocada_en:
            return "revocada"
        if self.vence_en <= (ahora or timezone.now()):
            return "vencida"
        return "vigente"


class CambioDuracion(models.Model):
    terreno = models.ForeignKey(Terreno, on_delete=models.PROTECT, related_name="cambios_duracion")
    invitacion = models.ForeignKey(Invitacion, on_delete=models.PROTECT, null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    anterior = duracion()
    nueva = duracion()
    fecha = models.DateTimeField(auto_now_add=True)


class Intento(models.Model):
    class Medio(models.TextChoices):
        UID = "uid", "UID"
        MOVIL = "movil", "Móvil"
        QR = "qr", "QR"

    class Resultado(models.TextChoices):
        PERMITIDO = "permitido", "Permitido"
        DENEGADO = "denegado", "Denegado"

    fecha = models.DateTimeField(auto_now_add=True)
    acceso = models.ForeignKey(Acceso, on_delete=models.PROTECT, related_name="intentos")
    medio = models.CharField(max_length=5, choices=Medio.choices)
    resultado = models.CharField(max_length=9, choices=Resultado.choices)
    motivo = models.CharField(max_length=120)
    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, null=True, blank=True)
    invitacion = models.ForeignKey(Invitacion, on_delete=models.PROTECT, null=True, blank=True)
    solicitante = models.ForeignKey(
        Persona, on_delete=models.PROTECT, null=True, blank=True, related_name="intentos_invitados",
    )
    nombre_invitado = models.CharField(max_length=120, blank=True)

    class Meta:
        indexes = [models.Index(fields=["acceso", "-fecha", "id"], name="intento_acceso_fecha_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(medio__in=["uid", "movil", "qr"]), name="intento_medio_valido"),
            models.CheckConstraint(
                condition=Q(resultado__in=["permitido", "denegado"]), name="intento_resultado_valido",
            ),
            models.UniqueConstraint(
                fields=["invitacion"],
                condition=Q(medio="qr", resultado="permitido", invitacion__isnull=False),
                name="intento_qr_exito_unico",
            ),
        ]
