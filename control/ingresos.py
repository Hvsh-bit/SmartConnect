import secrets
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from .excepciones import Conflicto
from .models import Acceso, Autorizacion, CredencialRFID, Intento, Invitacion, Ocupacion, Terreno
from .permisos import actor_activo, administra


def registrar(acceso, medio, motivo, permitido=False, persona=None, invitacion=None):
    return Intento.objects.create(
        acceso=acceso,
        medio=medio,
        motivo=motivo,
        resultado=Intento.Resultado.PERMITIDO if permitido else Intento.Resultado.DENEGADO,
        persona=persona,
        invitacion=invitacion,
        solicitante_id=invitacion.solicitante_id if invitacion else None,
        nombre_invitado=invitacion.nombre_invitado if invitacion else "",
    )


def evaluar_persona(acceso, medio, persona):
    if not persona:
        return registrar(acceso, medio, "Persona sin identificar")
    if not persona.activo:
        return registrar(acceso, medio, "Persona inactiva", persona=persona)
    if not acceso.activo:
        return registrar(acceso, medio, "Acceso inactivo", persona=persona)
    autorizado = Autorizacion.objects.filter(persona=persona, acceso=acceso, activo=True).exists()
    motivo = "Autorización vigente" if autorizado else "Sin permiso para este acceso"
    return registrar(acceso, medio, motivo, permitido=autorizado, persona=persona)


def evaluar_uid(lector, acceso, uid):
    if lector.acceso_id != acceso.pk:
        raise PermissionDenied("El lector no está habilitado para ese acceso.")
    credencial = CredencialRFID.objects.select_related("persona").filter(uid=uid).first()
    if not credencial:
        return registrar(acceso, Intento.Medio.UID, "Credencial desconocida")
    if credencial.estado != CredencialRFID.Estado.ACTIVA:
        return registrar(acceso, Intento.Medio.UID, "Credencial bloqueada", persona=credencial.persona)
    return evaluar_persona(acceso, Intento.Medio.UID, credencial.persona)


@transaction.atomic
def emitir_invitacion(user, acceso, nombre_invitado):
    actor = actor_activo(user)
    terreno = Terreno.objects.select_for_update().get(pk=acceso.terreno_id)
    if not actor or not acceso.activo:
        raise PermissionDenied("No puedes emitir una invitación para ese acceso.")
    if not administra(user, terreno):
        es_propietario_admin = Ocupacion.objects.filter(
            persona=actor, vivienda__terreno=terreno, rol=Ocupacion.Rol.PROPIETARIO_ADMIN,
        ).exists()
        puede_invitar = Autorizacion.objects.filter(
            persona=actor, acceso=acceso, activo=True, puede_invitar=True,
        ).exists()
        if not (es_propietario_admin and puede_invitar):
            raise PermissionDenied("No puedes emitir una invitación para ese acceso.")

    ahora = timezone.now()
    duracion = terreno.duracion_invitaciones
    return Invitacion.objects.create(
        solicitante=actor, acceso=acceso, nombre_invitado=nombre_invitado,
        codigo_qr=secrets.token_urlsafe(32), creada_en=ahora,
        duracion_minutos=duracion, vence_en=ahora + timedelta(minutes=duracion),
    )


@transaction.atomic
def canjear(acceso_id, codigo_qr):
    acceso = get_object_or_404(Acceso, pk=acceso_id)
    invitacion = Invitacion.objects.select_for_update().filter(codigo_qr=codigo_qr).first()
    medio = Intento.Medio.QR
    if not invitacion:
        return registrar(acceso, medio, "Código QR desconocido")

    motivos = {
        "utilizada": "Invitación ya utilizada",
        "revocada": "Invitación revocada",
        "vencida": "Invitación vencida",
    }
    ahora = timezone.now()
    if invitacion.acceso_id != acceso.pk:
        motivo = "Invitación para otro acceso"
    elif not acceso.activo:
        motivo = "Acceso inactivo"
    else:
        motivo = motivos.get(invitacion.estado(ahora))
    if motivo:
        return registrar(acceso, medio, motivo, invitacion=invitacion)

    invitacion.usada_en = ahora
    invitacion.save(update_fields=["usada_en"])
    return registrar(acceso, medio, "Invitación vigente", permitido=True, invitacion=invitacion)


def exigir_vigente(invitacion):
    if invitacion.estado() != "vigente":
        raise Conflicto("La invitación debe estar vigente.")
