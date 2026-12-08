from collections.abc import Mapping

from rest_framework import serializers

from .models import (
    Acceso, Autorizacion, CambioDuracion, DURACION_MAX, DURACION_MIN, Intento,
    Invitacion, Ocupacion, Persona, Terreno, VinculoTerreno, Vivienda,
)


class DatosEstrictos:
    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            permitidos = {nombre for nombre, campo in self.fields.items() if not campo.read_only}
            if extras := set(data) - permitidos:
                raise serializers.ValidationError({campo: "Campo no admitido." for campo in sorted(extras)})
        return super().to_internal_value(data)


class Entrada(DatosEstrictos, serializers.Serializer):
    pass


class Recurso(DatosEstrictos, serializers.ModelSerializer):
    pass


class TerrenoSerializer(Recurso):
    class Meta:
        model = Terreno
        fields = ["id", "nombre", "administrador", "duracion_invitaciones"]
        read_only_fields = ["duracion_invitaciones"]

    def validate_administrador(self, persona):
        if not persona.activo:
            raise serializers.ValidationError("El administrador debe estar activo.")
        return persona


class PersonaSerializer(Recurso):
    terreno = serializers.PrimaryKeyRelatedField(queryset=Terreno.objects.all(), write_only=True)
    rol_terreno = serializers.ChoiceField(
        choices=VinculoTerreno.Rol.choices, default=VinculoTerreno.Rol.MIEMBRO, write_only=True,
    )

    class Meta:
        model = Persona
        fields = ["id", "nombre", "activo", "terreno", "rol_terreno"]

    def get_fields(self):
        campos = super().get_fields()
        if self.instance is not None and isinstance(self.instance, Persona):
            campos["terreno"].read_only = True
            campos["rol_terreno"].read_only = True
        return campos


class ViviendaSerializer(Recurso):
    class Meta:
        model = Vivienda
        validators = []
        fields = ["id", "nombre", "terreno"]


class AccesoSerializer(Recurso):
    class Meta:
        model = Acceso
        validators = []
        fields = ["id", "nombre", "terreno", "activo"]


class VinculoSerializer(Recurso):
    class Meta:
        model = VinculoTerreno
        validators = []
        fields = ["id", "persona", "terreno", "rol"]


class OcupacionSerializer(Recurso):
    class Meta:
        model = Ocupacion
        validators = []
        fields = ["id", "persona", "vivienda", "rol"]


class AutorizacionSerializer(Recurso):
    class Meta:
        model = Autorizacion
        validators = []
        fields = ["id", "persona", "acceso", "activo", "puede_invitar"]

    def get_fields(self):
        campos = super().get_fields()
        if self.instance is not None and isinstance(self.instance, Autorizacion):
            campos["persona"].read_only = True
            campos["acceso"].read_only = True
        return campos


class DuracionSerializer(Entrada):
    duracion_minutos = serializers.IntegerField(min_value=DURACION_MIN, max_value=DURACION_MAX)


class CrearInvitacionSerializer(Entrada):
    nombre_invitado = serializers.CharField(min_length=3, max_length=120)
    acceso = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class InvitacionSerializer(serializers.ModelSerializer):
    estado = serializers.CharField(read_only=True)
    link_qr = serializers.HyperlinkedIdentityField(view_name="invitacion-qr", read_only=True)

    class Meta:
        model = Invitacion
        fields = [
            "id", "nombre_invitado", "solicitante", "acceso", "creada_en", "duracion_minutos",
            "vence_en", "estado", "codigo_qr", "link_qr",
        ]


class IntentoSerializer(serializers.ModelSerializer):
    invitacion = serializers.SerializerMethodField()
    solicitante = serializers.SerializerMethodField()
    nombre_invitado = serializers.SerializerMethodField()

    class Meta:
        model = Intento
        fields = [
            "id", "fecha", "acceso", "medio", "resultado", "motivo",
            "persona", "invitacion", "solicitante", "nombre_invitado",
        ]

    def invitacion_visible(self, intento):
        return intento.invitacion_id and intento.invitacion.acceso.terreno_id == intento.acceso.terreno_id

    def get_invitacion(self, intento):
        return intento.invitacion_id if self.invitacion_visible(intento) else None

    def get_solicitante(self, intento):
        return intento.solicitante_id if self.invitacion_visible(intento) else None

    def get_nombre_invitado(self, intento):
        return intento.nombre_invitado if self.invitacion_visible(intento) else None


class CambioDuracionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CambioDuracion
        fields = ["id", "terreno", "invitacion", "actor", "anterior", "nueva", "fecha"]


class SolicitudIngreso(Entrada):
    acceso = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class IngresoUIDSerializer(SolicitudIngreso):
    uid = serializers.RegexField(r"\A[A-Za-z0-9:_-]+\Z", max_length=64)

    def validate_uid(self, value):
        return value.upper()


class CanjeQRSerializer(SolicitudIngreso):
    codigo_qr = serializers.CharField(max_length=64)
