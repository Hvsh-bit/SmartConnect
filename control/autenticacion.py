from hashlib import sha256
from hmac import compare_digest

from django.contrib.auth.models import AnonymousUser
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .models import Lector


class CredencialDeLector(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Lector realm="SmartConnect"'

    def authenticate(self, request):
        encabezado = get_authorization_header(request).split()
        if len(encabezado) == 2 and encabezado[0].lower() == b"lector":
            identificador, separador, clave = encabezado[1].partition(b":")
            if separador and clave and 1 <= len(identificador) <= 64 and identificador.isascii():
                lector = Lector.objects.filter(identificador=identificador.decode("ascii"), activo=True).first()
                hash_esperado = lector.clave_hash if lector else "0" * 64
                coincide = compare_digest(sha256(clave).hexdigest(), hash_esperado)
                if lector and coincide:
                    return AnonymousUser(), lector
        raise AuthenticationFailed("Credencial de lector ausente o inválida.")
