from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from core.pagination import BoundedPageNumberPagination


def test_default_and_explicit_page_sizes_are_bounded():
    factory = APIRequestFactory()
    pagination = BoundedPageNumberPagination()
    assert pagination.get_page_size(Request(factory.get("/items/"))) == 25
    assert pagination.get_page_size(Request(factory.get("/items/?page_size=100"))) == 100
    assert pagination.get_page_size(Request(factory.get("/items/?page_size=100000"))) == 100
    assert pagination.get_page_size(Request(factory.get("/items/?page_size=invalid"))) == 25
