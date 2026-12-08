from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from .models import Ocupacion, Terreno, VinculoTerreno


def persona_usuario(user):
    return getattr(user, "persona", None)


def actor_activo(user):
    persona = persona_usuario(user)
    return persona if persona and persona.activo else None


def terrenos_administrados(user):
    if user.is_superuser:
        return Terreno.objects.all()
    actor = actor_activo(user)
    return Terreno.objects.filter(administrador=actor) if actor else Terreno.objects.none()


def terrenos_operados(user):
    actor = actor_activo(user)
    if not actor:
        return Terreno.objects.none()
    return Terreno.objects.filter(vinculos__persona=actor, vinculos__rol=VinculoTerreno.Rol.OPERADOR)


def terrenos_visibles(user):
    actor = actor_activo(user)
    if user.is_superuser:
        return Terreno.objects.all()
    if not actor:
        return Terreno.objects.none()
    return Terreno.objects.filter(
        Q(administrador=actor) | Q(vinculos__persona=actor)
    ).distinct()


def administra(user, terreno):
    if user.is_superuser:
        return True
    actor = actor_activo(user)
    return bool(actor and actor.pk == terreno.administrador_id)


def exigir_administrador(user, terreno):
    if not administra(user, terreno):
        raise PermissionDenied("Solo el administrador de ese terreno puede realizar esta operación.")


def administra_vivienda(user, vivienda):
    actor = actor_activo(user)
    return bool(actor and vivienda.ocupaciones.filter(
        persona=actor, rol=Ocupacion.Rol.PROPIETARIO_ADMIN,
    ).exists())


def exigir_asignacion(user, vivienda, rol):
    if administra(user, vivienda.terreno):
        return
    if rol != Ocupacion.Rol.PROPIETARIO_ADMIN and administra_vivienda(user, vivienda):
        return
    raise PermissionDenied("No puedes gestionar esa participación en esta vivienda.")
