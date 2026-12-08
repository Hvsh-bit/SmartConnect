from rest_framework.renderers import JSONRenderer


class JSONUtf8Renderer(JSONRenderer):
    """Declara la codificación al abrir una respuesta JSON en el navegador."""

    charset = "utf-8"
