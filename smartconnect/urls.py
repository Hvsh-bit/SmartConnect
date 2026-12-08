from django.conf import settings
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic.base import RedirectView
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView


class Login(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "autenticacion"


class Renovar(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "autenticacion"


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def info(request):
    return Response({
        "autor": settings.PROJECT_AUTHORS,
        "asignatura": "Programación Back End",
        "proyecto": "SmartConnect",
        "descripcion": "API de control de ingreso por UID, móvil e invitación QR.",
        "version": "1.0",
    })


def handler400(request, exception):
    return JsonResponse({"detail": "Solicitud inválida."}, status=400)


def handler403(request, exception):
    return JsonResponse({"detail": "Operación no autorizada."}, status=403)


def handler404(request, exception):
    return JsonResponse({"detail": "Ruta no encontrada."}, status=404)


def handler500(request):
    return JsonResponse({"detail": "Error interno del servidor."}, status=500)


urlpatterns = [
    path("", RedirectView.as_view(pattern_name="api-info")),
    path("api/info/", info, name="api-info"),
    path("api/token/", Login.as_view()),
    path("api/token/refresh/", Renovar.as_view()),
    path("api/", include("control.urls")),
]
