"""Real transaction races on databases with row-level locks.

SQLite does not implement SELECT FOR UPDATE. Do not interpret a skipped
test or a SQLite write-lock error as evidence of concurrency correctness.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, connections, close_old_connections
from rest_framework.test import APIClient

from apps.hospitality.models import POSOrderLine, Reservation
from apps.materials_control.models import Recipe
from .test_hospitality_api import operational_context


def parallel_posts(user_id, url, payloads):
    assert not connection.in_atomic_block, "Fixtures must be committed before worker requests."
    barrier = Barrier(len(payloads), timeout=15)

    def send(payload_index, payload):
        close_old_connections()
        try:
            user = get_user_model().objects.get(pk=user_id)
            client = APIClient()
            client.force_authenticate(user=user)
            barrier.wait()
            target = url if isinstance(url, str) else url[payload_index]
            response = client.post(target, payload, format="json")
            return response.status_code, response.data
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(payloads)) as executor:
        futures = [executor.submit(send, index, payload) for index, payload in enumerate(payloads)]
        return [future.result(timeout=45) for future in futures]


def require_row_locks():
    if not connection.features.has_select_for_update:
        pytest.skip("Requires a database with SELECT FOR UPDATE (use PostgreSQL).")


def pos_fixture(c, reference):
    recipe = Recipe.objects.create(
        name="Concurrency test juice", outlet=c["outlet_a"],
        yield_quantity=Decimal("1.0000"), target_food_cost_percent=Decimal("30.00"),
        selling_price=Decimal("12000.00"), status=Recipe.STATUS_PUBLISHED,
    )
    created = c["bartender"].post("/api/v1/hospitality-pos-checks/", {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk),
        "reference": reference,
    }, format="json")
    assert created.status_code == 201, created.data
    pk = created.data["id"]
    return pk, f"/api/v1/hospitality-pos-checks/{pk}/add-line/", {
        "recipe": str(recipe.pk), "quantity": "2.0000",
        "client_reference": "same-request", "order_note": "No ice",
    }


@pytest.mark.django_db(transaction=True)
def test_simultaneous_room_bookings_allow_only_one(operational_context):
    require_row_locks()
    c = operational_context
    payload = {
        "branch": str(c["a"].pk), "room": str(c["room_a"].pk),
        "customer": str(c["guest"].pk), "arrival_date": "2027-01-10",
        "departure_date": "2027-01-12",
    }
    results = parallel_posts(c["front_person"].user_id, "/api/v1/hospitality-reservations/", [
        dict(payload, reference="RACE-ROOM-A"),
        dict(payload, reference="RACE-ROOM-B"),
    ])
    assert sorted(status for status, _ in results) == [201, 400], results
    assert Reservation.objects.filter(room=c["room_a"], reference__in=["RACE-ROOM-A", "RACE-ROOM-B"]).count() == 1


@pytest.mark.django_db(transaction=True)
def test_simultaneous_identical_pos_requests_create_one_line(operational_context):
    require_row_locks()
    c = operational_context
    pk, url, line = pos_fixture(c, "RACE-POS-IDENTICAL")
    results = parallel_posts(c["bar_person"].user_id, url, [line, dict(line)])
    assert [status for status, _ in results] == [201, 201], results
    assert results[0][1]["id"] == results[1][1]["id"]
    rows = POSOrderLine.objects.filter(pos_check_id=pk)
    assert rows.count() == 1
    assert rows.get().line_total == Decimal("24000.00")


@pytest.mark.django_db(transaction=True)
def test_simultaneous_conflicting_pos_requests_do_not_overwrite(operational_context):
    require_row_locks()
    c = operational_context
    pk, url, line = pos_fixture(c, "RACE-POS-CONFLICT")
    results = parallel_posts(c["bar_person"].user_id, url, [
        line, dict(line, order_note="Extra ice"),
    ])
    assert sorted(status for status, _ in results) == [201, 400], results
    winner = next(body for status, body in results if status == 201)
    rows = POSOrderLine.objects.filter(pos_check_id=pk)
    assert rows.count() == 1
    assert rows.get().order_note == winner["order_note"]


@pytest.mark.django_db
def test_pos_retry_note_is_part_of_request_identity(operational_context):
    c = operational_context
    pk, url, line = pos_fixture(c, "POS-NOTE-RETRY")
    first = c["bartender"].post(url, line, format="json")
    assert first.status_code == 201, first.data
    same = c["bartender"].post(url, dict(line, order_note=" No ice "), format="json")
    assert same.status_code == 201, same.data
    assert same.data["id"] == first.data["id"]
    different = c["bartender"].post(url, dict(line, order_note="Extra ice"), format="json")
    assert different.status_code == 400, different.data
    rows = POSOrderLine.objects.filter(pos_check_id=pk)
    assert rows.count() == 1
    assert rows.get().order_note == "No ice"
