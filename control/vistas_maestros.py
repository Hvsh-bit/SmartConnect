from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .consultas import ConsultaOrdenada
from .excepciones import Conflicto
from .models import Acceso, Autorizacion, CambioDuracion, Ocupacion, Persona, Terreno, VinculoTerreno, Vivienda
from .permisos import (
    actor_activo, exigir_administrador, exigir_asignacion, terrenos_administrados,
    terrenos_operados, terrenos_visibles,
)
from .serializers import (
    AccesoSerializer, AutorizacionSerializer, DuracionSerializer, OcupacionSerializer,
    PersonaSerializer, TerrenoSerializer, VinculoSerializer, ViviendaSerializer,
)


class GuardadosValidados:
    def guardar(self, serializer, **kwargs):
        try:
            with transaction.atomic():
                return serializer.save(**kwargs)
        except IntegrityError as error:
            raise ValidationError({"detail": "El registro ya existe o la relación dejó de estar disponible."}) from error

    def perform_create(self, serializer):
        self.guardar(serializer)

    def perform_update(self, serializer):
        self.guardar(serializer)


class Maestro(ConsultaOrdenada, GuardadosValidados, viewsets.ModelViewSet):
    ordering_fields = ["id", "nombre"]

    def perform_destroy(self, instance):
        try:
            with transaction.atomic():
                self.borrar(instance)
        except ProtectedError as error:
            raise Conflicto("El recurso tiene registros vinculados y no se puede eliminar.") from error

    def borrar(self, instance):
        instance.delete()


class TerrenoViewSet(Maestro):
    serializer_class = TerrenoSerializer
    ordering_fields = ["id", "nombre", "duracion_invitaciones"]

    def get_queryset(self):
        return terrenos_visibles(self.request.user)

    def create(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Solo el superusuario puede registrar terrenos.")
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def perform_update(self, serializer):
        terreno = Terreno.objects.select_for_update().get(pk=serializer.instance.pk)
        serializer.instance = terreno
        exigir_administrador(self.request.user, terreno)
        nuevo_admin = serializer.validated_data.get("administrador")
        if nuevo_admin and nuevo_admin.pk != terreno.administrador_id and not self.request.user.is_superuser:
            raise PermissionDenied("Solo el superusuario puede cambiar el administrador.")
        serializer.save()

    def borrar(self, instance):
        exigir_administrador(self.request.user, instance)
        super().borrar(instance)

    @action(detail=True, methods=["patch"], url_path="duracion")
    @transaction.atomic
    def duracion(self, request, pk=None):
        terreno = self.get_object()
        terreno = Terreno.objects.select_for_update().get(pk=terreno.pk)
        exigir_administrador(request.user, terreno)
        entrada = DuracionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        anterior = terreno.duracion_invitaciones
        nueva = entrada.validated_data["duracion_minutos"]
        if nueva != anterior:
            terreno.duracion_invitaciones = nueva
            terreno.save(update_fields=["duracion_invitaciones"])
            CambioDuracion.objects.create(terreno=terreno, actor=request.user, anterior=anterior, nueva=nueva)
        return Response(self.get_serializer(terreno).data)


class PersonaViewSet(Maestro):
    serializer_class = PersonaSerializer
    ordering_fields = ["id", "nombre", "activo"]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return Persona.objects.all()
        actor = actor_activo(user)
        gestion = terrenos_administrados(user) | terrenos_operados(user)
        alcance = Q(vinculos__terreno__in=gestion) | Q(administra__in=gestion)
        if actor:
            alcance |= Q(pk=actor.pk) | Q(
                ocupaciones__vivienda__in=Vivienda.objects.filter(
                    ocupaciones__persona=actor, ocupaciones__rol=Ocupacion.Rol.PROPIETARIO_ADMIN,
                )
            )
        return Persona.objects.filter(alcance).distinct()

    @transaction.atomic
    def perform_create(self, serializer):
        terreno = serializer.validated_data.pop("terreno")
        rol = serializer.validated_data.pop("rol_terreno")
        exigir_administrador(self.request.user, terreno)
        persona = self.guardar(serializer)
        VinculoTerreno.objects.create(persona=persona, terreno=terreno, rol=rol)

    def exigir_gestion_persona(self, persona):
        user = self.request.user
        if user.is_superuser:
            return
        administrados = terrenos_administrados(user)
        relaciones = Terreno.objects.filter(Q(vinculos__persona=persona) | Q(administrador=persona))
        if not relaciones.exists() or relaciones.exclude(pk__in=administrados).exists():
            raise PermissionDenied("La persona tiene un ámbito que excede tus terrenos administrados.")

    def perform_update(self, serializer):
        self.exigir_gestion_persona(serializer.instance)
        super().perform_update(serializer)

    def borrar(self, instance):
        self.exigir_gestion_persona(instance)
        instance.vinculos.all().delete()
        super().borrar(instance)


class MaestroDeTerreno(Maestro):
    def perform_create(self, serializer):
        exigir_administrador(self.request.user, serializer.validated_data["terreno"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        terreno = serializer.instance.terreno
        exigir_administrador(self.request.user, terreno)
        if serializer.validated_data.get("terreno", terreno).pk != terreno.pk:
            raise ValidationError({"terreno": "El terreno de un recurso existente no se puede cambiar."})
        super().perform_update(serializer)

    def borrar(self, instance):
        exigir_administrador(self.request.user, instance.terreno)
        super().borrar(instance)


class ViviendaViewSet(MaestroDeTerreno):
    serializer_class = ViviendaSerializer
    ordering_fields = ["id", "nombre", "terreno"]

    def get_queryset(self):
        user = self.request.user
        terrenos = terrenos_administrados(user) | terrenos_operados(user)
        alcance = Q(terreno__in=terrenos)
        if actor := actor_activo(user):
            alcance |= Q(ocupaciones__persona=actor)
        return Vivienda.objects.filter(alcance).select_related("terreno").distinct()


class AccesoViewSet(MaestroDeTerreno):
    serializer_class = AccesoSerializer
    ordering_fields = ["id", "nombre", "terreno", "activo"]

    def get_queryset(self):
        return Acceso.objects.filter(terreno__in=terrenos_visibles(self.request.user)).select_related("terreno")


class VinculoViewSet(ConsultaOrdenada, GuardadosValidados, mixins.ListModelMixin,
                     mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = VinculoSerializer
    ordering_fields = ["id", "terreno", "persona", "rol"]

    def get_queryset(self):
        return VinculoTerreno.objects.filter(terreno__in=terrenos_administrados(self.request.user))

    def create(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Solo el superusuario vincula personas existentes a otro terreno.")
        return super().create(request, *args, **kwargs)


class OcupacionViewSet(ConsultaOrdenada, GuardadosValidados, mixins.ListModelMixin,
                       mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = OcupacionSerializer
    ordering_fields = ["id", "vivienda", "persona", "rol"]

    def get_queryset(self):
        user = self.request.user
        alcance = Q(vivienda__terreno__in=terrenos_administrados(user))
        if actor := actor_activo(user):
            casas = Vivienda.objects.filter(ocupaciones__persona=actor, ocupaciones__rol=Ocupacion.Rol.PROPIETARIO_ADMIN)
            alcance |= Q(persona=actor) | Q(vivienda__in=casas)
        return Ocupacion.objects.filter(alcance).select_related("vivienda__terreno")

    def perform_create(self, serializer):
        vivienda = serializer.validated_data["vivienda"]
        persona = serializer.validated_data["persona"]
        exigir_asignacion(self.request.user, vivienda, serializer.validated_data["rol"])
        miembro = persona.vinculos.filter(terreno=vivienda.terreno, rol=VinculoTerreno.Rol.MIEMBRO).exists()
        if not persona.activo or not miembro:
            raise ValidationError({"persona": "Debe ser un miembro activo del terreno de la vivienda."})
        super().perform_create(serializer)

    def perform_destroy(self, instance):
        exigir_asignacion(self.request.user, instance.vivienda, instance.rol)
        instance.delete()


class AutorizacionViewSet(ConsultaOrdenada, GuardadosValidados, mixins.ListModelMixin,
                          mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = AutorizacionSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    ordering_fields = ["id", "acceso", "persona", "activo", "puede_invitar"]

    def get_queryset(self):
        return Autorizacion.objects.filter(acceso__terreno__in=terrenos_administrados(self.request.user))

    def perform_create(self, serializer):
        persona = serializer.validated_data["persona"]
        acceso = serializer.validated_data["acceso"]
        exigir_administrador(self.request.user, acceso.terreno)
        vinculada = persona.pk == acceso.terreno.administrador_id or persona.vinculos.filter(terreno=acceso.terreno).exists()
        if not persona.activo or not vinculada:
            raise ValidationError({"persona": "Debe ser una persona activa vinculada al terreno."})
        super().perform_create(serializer)

    def perform_update(self, serializer):
        exigir_administrador(self.request.user, serializer.instance.acceso.terreno)
        super().perform_update(serializer)
