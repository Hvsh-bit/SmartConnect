from django.utils.cache import add_never_cache_headers


def api_sin_cache(get_response):
    def middleware(request):
        respuesta = get_response(request)
        if request.path_info.startswith("/api/"):
            add_never_cache_headers(respuesta)
        return respuesta

    return middleware
