from datetime import timedelta
from io import BytesIO

import qrcode
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .autenticacion import CredencialDeLector
from .consultas import ConsultaOrdenada
from .ingresos import canjear, emitir_invitacion, evaluar_persona, evaluar_uid, exigir_vigente
from .models import Acceso, CambioDuracion, Intento, Invitacion, Lector
from .permisos import actor_activo, exigir_administrador, persona_usuario, terrenos_administrados
from .serializers import (
    CambioDuracionSerializer, CanjeQRSerializer, CrearInvitacionSerializer, DuracionSerializer,
    Entrada, IngresoUIDSerializer, IntentoSerializer, InvitacionSerializer, SolicitudIngreso,
)


def respuesta_intento(intento, persona=None):
    datos = {"intento_id": intento.pk, "resultado": intento.resultado, "motivo": intento.motivo}
    if intento.resultado == Intento.Resultado.PERMITIDO:
        datos["acceso"] = {"id": intento.acceso_id, "nombre": intento.acceso.nombre}
        if persona:
            datos["persona"] = persona
        if intento.medio == Intento.Medio.QR:
            datos["invitacion_estado"] = "utilizada"
    return Response(datos, status=status.HTTP_201_CREATED)


class IngresoMovil(APIView):
    def post(self, request):
        entrada = SolicitudIngreso(data=request.data)
        entrada.is_valid(raise_exception=True)
        acceso = get_object_or_404(Acceso, pk=entrada.validated_data["acceso"])
        intento = evaluar_persona(acceso, Intento.Medio.MOVIL, persona_usuario(request.user))
        return respuesta_intento(intento)


class IngresoUID(APIView):
    authentication_classes = [CredencialDeLector]
    permission_classes = [AllowAny]

    def post(self, request):
        if not isinstance(request.auth, Lector):
            raise NotAuthenticated("Credencial de lector ausente o inválida.")
        entrada = IngresoUIDSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        acceso = get_object_or_404(Acceso, pk=datos["acceso"])
        return respuesta_intento(evaluar_uid(request.auth, acceso, datos["uid"]))


class CanjeQR(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "qr"

    def post(self, request):
        entrada = CanjeQRSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        intento = canjear(entrada.validated_data["acceso"], entrada.validated_data["codigo_qr"])
        invitado = {"nombre": intento.nombre_invitado, "tipo": "invitado"} if intento.nombre_invitado else None
        return respuesta_intento(intento, invitado)


class InvitacionViewSet(ConsultaOrdenada, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = InvitacionSerializer
    ordering = ["-creada_en", "id"]
    ordering_fields = ["id", "creada_en", "vence_en", "acceso", "duracion_minutos"]

    def get_queryset(self):
        user = self.request.user
        alcance = Q(acceso__terreno__in=terrenos_administrados(user))
        if actor := actor_activo(user):
            alcance |= Q(solicitante=actor)
        return Invitacion.objects.filter(alcance).select_related("acceso__terreno")

    def create(self, request):
        entrada = CrearInvitacionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        acceso = get_object_or_404(Acceso, pk=datos["acceso"])
        invitacion = emitir_invitacion(request.user, acceso, datos["nombre_invitado"])
        return Response(self.get_serializer(invitacion).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def qr(self, request, pk=None):
        invitacion = self.get_object()
        imagen = BytesIO()
        qrcode.make(invitacion.codigo_qr).save(imagen, format="PNG")
        return HttpResponse(imagen.getvalue(), content_type="image/png", headers={
            "Content-Disposition": f'inline; filename="invitacion-{invitacion.pk}.png"',
        })

    def bloquear(self):
        visible = self.get_object()
        return get_object_or_404(
            Invitacion.objects.select_for_update(of=("self",)).select_related("acceso__terreno"),
            pk=visible.pk,
        )

    @action(detail=True, methods=["patch"])
    @transaction.atomic
    def duracion(self, request, pk=None):
        invitacion = self.bloquear()
        terreno = invitacion.acceso.terreno
        exigir_administrador(request.user, terreno)
        entrada = DuracionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        exigir_vigente(invitacion)
        anterior = invitacion.duracion_minutos
        nueva = entrada.validated_data["duracion_minutos"]
        if nueva != anterior:
            invitacion.duracion_minutos = nueva
            invitacion.vence_en = invitacion.creada_en + timedelta(minutes=nueva)
            invitacion.save(update_fields=["duracion_minutos", "vence_en"])
            CambioDuracion.objects.create(
                terreno=terreno, invitacion=invitacion, actor=request.user, anterior=anterior, nueva=nueva,
            )
        return Response(self.get_serializer(invitacion).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def revocar(self, request, pk=None):
        invitacion = self.bloquear()
        entrada = Entrada(data=request.data)
        entrada.is_valid(raise_exception=True)
        exigir_vigente(invitacion)
        invitacion.revocada_en = timezone.now()
        invitacion.save(update_fields=["revocada_en"])
        return Response({"id": invitacion.pk, "estado": invitacion.estado()})


class IntentoViewSet(ConsultaOrdenada, viewsets.ReadOnlyModelViewSet):
    serializer_class = IntentoSerializer
    ordering_fields = ["id", "fecha", "acceso", "medio", "resultado"]
    ordering = ["-fecha", "id"]

    def get_queryset(self):
        user = self.request.user
        alcance = Q(acceso__terreno__in=terrenos_administrados(user))
        if actor := actor_activo(user):
            alcance |= Q(persona=actor)
        return Intento.objects.filter(alcance).select_related("acceso", "invitacion__acceso")


class CambiosViewSet(ConsultaOrdenada, viewsets.ReadOnlyModelViewSet):
    serializer_class = CambioDuracionSerializer
    ordering_fields = ["id", "fecha", "terreno", "invitacion", "actor"]
    ordering = ["-fecha", "id"]

    def get_queryset(self):
        return CambioDuracion.objects.filter(terreno__in=terrenos_administrados(self.request.user))
