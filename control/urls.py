from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .vistas_ingresos import CambiosViewSet, CanjeQR, IngresoMovil, IngresoUID, IntentoViewSet, InvitacionViewSet
from .vistas_maestros import (
    AccesoViewSet, AutorizacionViewSet, OcupacionViewSet, PersonaViewSet,
    TerrenoViewSet, VinculoViewSet, ViviendaViewSet,
)

router = SimpleRouter()
router.register("personas", PersonaViewSet, basename="persona")
router.register("terrenos", TerrenoViewSet, basename="terreno")
router.register("viviendas", ViviendaViewSet, basename="vivienda")
router.register("accesos", AccesoViewSet, basename="acceso")
router.register("vinculos", VinculoViewSet, basename="vinculo")
router.register("asignaciones", OcupacionViewSet, basename="asignacion")
router.register("autorizaciones", AutorizacionViewSet, basename="autorizacion")
router.register("invitaciones", InvitacionViewSet, basename="invitacion")
router.register("intentos", IntentoViewSet, basename="intento")
router.register("cambios-duracion", CambiosViewSet, basename="cambio-duracion")

urlpatterns = [
    path("accesos/uid/", IngresoUID.as_view(), name="ingreso-uid"),
    path("accesos/movil/", IngresoMovil.as_view(), name="ingreso-movil"),
    path("accesos/invitacion/", CanjeQR.as_view(), name="canje-qr"),
    path("", include(router.urls)),
]
