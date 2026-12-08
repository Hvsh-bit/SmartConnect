from rest_framework.filters import OrderingFilter
from rest_framework.pagination import PageNumberPagination


class Paginacion(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class OrdenEstable(OrderingFilter):
    def get_ordering(self, request, queryset, view):
        ordering = list(super().get_ordering(request, queryset, view) or ["id"])
        if not any(field.lstrip("-") == "id" for field in ordering):
            ordering.append("id")
        return ordering


class ConsultaOrdenada:
    filter_backends = [OrdenEstable]
    ordering = ["id"]
    lookup_value_regex = r"[0-9]{1,19}"
