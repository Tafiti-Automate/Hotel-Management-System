from rest_framework.pagination import PageNumberPagination


class BoundedPageNumberPagination(PageNumberPagination):
    """Retain the normal 25-row default; allow an explicit bounded read size.

    Querysets, filtering, role scoping and permission checks are unchanged.
    """
    page_size_query_param = "page_size"
    max_page_size = 100
