"""Synthetic combined AXIS form contracts, using role-issued tokens and UI payloads.

Ordinary master records are tenant-wide by deliberate design; stores, staff
and rooms carry property ownership. Do not mistake shared catalogue visibility
for branch-specific inventory/financial access.
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.hospitality.models import Room
from apps.inventory.models import Item, ItemUnitPrice, StoreLocation, SupplierItemPrice, SupplierItemPriceHistory, UnitOfMeasure
from apps.vendors.models import Supplier

from .test_combined_workspace import MODULES, token_client
from .test_hospitality_api import operational_context


API = "/api/v1/"


@pytest.fixture
def combined_form_context(operational_context):
    c = operational_context
    market = Branch.objects.create(name="Form audit supermarket")
    with override_settings(
        AXIS_DEPLOYMENT_PROFILE="combined", AXIS_INDUSTRY_MODULES=MODULES,
        AXIS_COMBINED_BRANCH_SECTORS={str(c["a"].pk): "hospitality", str(c["b"].pk): "hospitality", str(market.pk): "retail"},
    ):
        yield c, market


def post(client, path, payload):
    response = client.post(API + path + "/", payload, format="json")
    assert response.status_code == 201, (path, response.status_code, response.data)
    return response.data


def patch(client, path, pk, payload):
    response = client.patch(API + path + "/" + str(pk) + "/", payload, format="json")
    assert response.status_code == 200, (path, response.status_code, response.data)
    return response.data


@pytest.mark.django_db
@pytest.mark.parametrize("sector", ["hotel", "supermarket"])
def test_cost_control_master_forms_create_and_save(combined_form_context, sector):
    c, market = combined_form_context
    branch = c["a"] if sector == "hotel" else market
    outside = market if sector == "hotel" else c["a"]
    _, controller = c["staff"]("Cost Controller", "forms-" + sector, branch)
    _, cashier = c["staff"]("Cashier", "forms-cashier-" + sector, branch)
    api, denied = token_client(controller), token_client(cashier)
    # FormDrawer -> toBackendPayload: category, unit, Article, conversion,
    # vendor, quotation, store and department use these exact API fields.
    root = post(api, "categories", {"name": "Audit goods", "code": "", "parent": None, "description": "", "is_active": True})
    category = post(api, "categories", {"name": "Audit dry goods", "code": "", "parent": str(root["id"]), "description": "", "is_active": True})
    patch(api, "categories", category["id"], {"name": "Audit dry goods revised", "code": "", "parent": str(root["id"]), "description": "Dry supplies", "is_active": True})
    base = post(api, "units", {"name": "Audit piece", "abbreviation": "apc"})
    carton = post(api, "units", {"name": "Audit carton", "abbreviation": "actn"})
    patch(api, "units", carton["id"], {"name": "Audit carton pack", "abbreviation": "actn"})
    payload = {
        "category": str(category["id"]), "name": "Audit cereal",
        "unit": "Audit piece", "base_unit": str(base["id"]), "reorder_level": 5,
        "vat_applicable": True, "batch_tracking": True, "expiry_tracking": True,
        "requires_delivery_temperature": False, "business_type": "resale_revenue" if sector == "supermarket" else "consumable_expense",
    }
    article = post(api, "items", payload)
    assert article["is_active"] is True
    patch(api, "items", article["id"], dict(payload, name="Audit cereal revised", reorder_level=8))
    conversion_payload = {
        "item": str(article["id"]), "unit": str(carton["id"]), "role": "purchase",
        "conversion_factor": 12, "selling_price": 0, "is_active": True,
    }
    conversion = post(api, "item-unit-prices", conversion_payload)
    patch(api, "item-unit-prices", conversion["id"], dict(conversion_payload, conversion_factor=24))
    assert ItemUnitPrice.objects.get(pk=conversion["id"]).conversion_factor == Decimal("24")
    item = Item.objects.get(pk=article["id"])
    assert item.reorder_level == Decimal("8") and item.base_unit_id == ItemUnitPrice.objects.get(pk=conversion["id"]).item.base_unit_id

    supplier_payload = {
        "name": "Audit supplier", "phone": "+256772123456", "contact_person": "Audit Contact",
        "email": "audit-supplier@example.invalid", "address": "Fictional address",
        "tin_number": "AUDIT-FORM-TIN", "registration_number": None,
        "payment_terms": "Net 30", "is_active": True,
    }
    supplier = post(api, "suppliers", supplier_payload)
    patch(api, "suppliers", supplier["id"], dict(supplier_payload, payment_terms="Net 15"))
    assert Supplier.objects.get(pk=supplier["id"]).payment_terms == "Net 15"

    today = timezone.localdate()
    quote_payload = {
        "supplier": str(supplier["id"]), "item": str(article["id"]), "unit": str(carton["id"]),
        "supplier_sku": "AUDIT-SKU", "unit_price": 1200, "currency": "UGX",
        "effective_from": str(today), "minimum_order_quantity": 1, "lead_time_days": 2,
        "last_quoted_at": str(today), "quotation_reference": "AUDIT-QUOTE",
        "quotation_valid_until": str(today + timedelta(days=30)), "is_preferred": False, "is_active": True,
    }
    quote = post(api, "supplier-item-prices", quote_payload)
    quote_id = quote["id"]
    updated = patch(api, "supplier-item-prices", quote_id, dict(quote_payload, unit_price=1800))
    assert updated["history_count"] == 1
    history = SupplierItemPriceHistory.objects.get(supplier_item_price_id=quote_id)
    assert history.unit_price == Decimal("1200") and history.source == "manual"
    assert history.changed_by_id == controller.user_id
    assert SupplierItemPrice.objects.get(pk=quote_id).unit_price == Decimal("1800")
    # Unconfigured units and reversed dates must be friendly 400 errors, not
    # Django uncaught ValidationError / HTTP 500.
    wrong = post(api, "units", {"name": "Unconfigured unit", "abbreviation": "bad"})
    invalid = api.patch(API + "supplier-item-prices/" + str(quote_id) + "/", dict(quote_payload, unit=str(wrong["id"])), format="json")
    assert invalid.status_code == 400 and "unit" in invalid.data
    invalid_date = api.patch(API + "supplier-item-prices/" + str(quote_id) + "/", dict(quote_payload, quotation_valid_until=str(today - timedelta(days=1))), format="json")
    assert invalid_date.status_code == 400 and "quotation_valid_until" in invalid_date.data
    assert SupplierItemPrice.objects.get(pk=quote_id).unit_price == Decimal("1800")
    assert SupplierItemPriceHistory.objects.filter(supplier_item_price_id=quote_id).count() == 1

    # Actual CSV upload action. Changing price creates one import snapshot.
    # Reimporting unchanged terms must not relabel an existing manual row.
    supplier_code = Supplier.objects.get(pk=supplier["id"]).supplier_code
    def upload(price):
        csv = (
            "supplier_code,item_sku,unit,unit_price,currency,effective_from,quotation_valid_until\n"
            + f"{supplier_code},{item.sku},actn,{price},UGX,{today},{today + timedelta(days=30)}\n"
        )
        return api.post(API + "supplier-item-prices/import/", {
            "file": SimpleUploadedFile("quotation.csv", csv.encode(), content_type="text/csv")
        }, format="multipart")
    imported = upload(2400)
    assert imported.status_code == 200, imported.data
    assert SupplierItemPrice.objects.get(pk=quote_id).unit_price == Decimal("2400")
    assert set(SupplierItemPriceHistory.objects.filter(supplier_item_price_id=quote_id).values_list("unit_price", "source")) == {
        (Decimal("1200"), "manual"), (Decimal("1800"), "import"),
    }
    # A later manual edit followed by an unchanged import must leave that
    # manual history source intact and must not introduce a duplicate.
    patch(api, "supplier-item-prices", quote_id, dict(quote_payload, unit_price=3000))
    unchanged = upload(3000)
    assert unchanged.status_code == 200, unchanged.data
    assert set(SupplierItemPriceHistory.objects.filter(supplier_item_price_id=quote_id).values_list("unit_price", "source")) == {
        (Decimal("1200"), "manual"), (Decimal("1800"), "import"), (Decimal("2400"), "manual"),
    }
    duplicate = api.post(API + "supplier-item-prices/", quote_payload, format="json")
    assert duplicate.status_code == 400, duplicate.data

    # Synthetic setup of inactive state; the ordinary editor has no status
    # input, so PATCH must not silently reactivate an inactive record.
    Item.objects.filter(pk=article["id"]).update(is_active=False)
    UnitOfMeasure.objects.filter(pk=wrong["id"]).update(is_active=False)
    assert patch(api, "items", article["id"], payload)["is_active"] is False
    assert patch(api, "units", wrong["id"], {"name": "Unconfigured unit revised", "abbreviation": "bad"})["is_active"] is False

    store_payload = {"name": "Audit store", "branch": str(branch.pk), "address": "Synthetic", "is_default": False, "is_active": True}
    store = post(api, "stores", store_payload)
    patch(api, "stores", store["id"], dict(store_payload, address="Edited synthetic address"))
    assert StoreLocation.objects.get(pk=store["id"]).branch_id == branch.pk
    response = api.post(API + "stores/", dict(store_payload, name="Outside branch", branch=str(outside.pk)), format="json")
    assert response.status_code == 403, response.data
    department_payload = {"name": "Audit ops", "description": "Synthetic department", "is_active": True}
    department = post(api, "departments", department_payload)
    patch(api, "departments", department["id"], dict(department_payload, description="Edited synthetic department"))
    assert Department.objects.get(pk=department["id"]).description == "Edited synthetic department"
    for path, body in (
        ("categories", {"name": "Cashier unauthorized group"}),
        ("units", {"name": "Cashier unauthorized unit", "abbreviation": "x"}),
        ("suppliers", dict(supplier_payload, tin_number="DENIED-TIN")),
        ("stores", dict(store_payload, name="Cashier unauthorized store")),
    ):
        response = denied.post(API + path + "/", body, format="json")
        assert response.status_code == 403, (path, response.status_code, response.data)


@pytest.mark.django_db
@pytest.mark.parametrize("sector", ["hotel", "supermarket"])
def test_hr_registration_and_personal_edit_use_real_workspace_branch(combined_form_context, sector):
    c, market = combined_form_context
    own = c["a"] if sector == "hotel" else market
    other = market if sector == "hotel" else c["a"]
    _, hr = c["staff"]("HR Manager", "forms-hr-" + sector, own)
    api = token_client(hr)
    options = api.get(API + "employees/registration-options/")
    assert options.status_code == 200, options.data
    assert {row["id"] for row in options.data["properties"]} == {str(own.pk)}
    payload = {
        "registration_key": str(uuid4()), "first_name": "Audit", "last_name": "Employee",
        "email": "audit-employee@example.invalid", "user_phone": "+256772123456",
        "department": str(c["department"].pk), "branch": str(own.pk), "designation": "Audit Clerk",
        "designation_record": None, "gender": "Female", "contact": "+256772123456",
        "address": "Fictional address", "date_joined": str(timezone.localdate()), "is_active": True,
    }
    created = post(api, "employees", payload)
    employee = Employee.objects.get(pk=created["id"])
    assert employee.branch_id == own.pk and employee.is_active and not employee.user.is_active
    assert not employee.user.has_usable_password()
    replay = api.post(API + "employees/", payload, format="json")
    assert replay.status_code == 200 and str(replay.data["id"]) == str(employee.pk)
    updated = patch(api, "employees", employee.pk, {
        "first_name": "Audit revised", "last_name": "Employee", "user_phone": "+256772123457",
        "gender": "Female", "contact": "+256772123457", "address": "Revised address",
    })
    assert updated["first_name"] == "Audit revised"
    assert Employee.objects.get(pk=employee.pk).address == "Revised address"
    denied = api.post(API + "employees/", dict(payload, registration_key=str(uuid4()), branch=str(other.pk)), format="json")
    assert denied.status_code == 403, denied.data
    assert Employee.objects.filter(user__first_name="Audit", user__last_name="Employee", branch=other).count() == 0


@pytest.mark.django_db
def test_room_master_forms_on_hotel_and_disabled_on_supermarket(combined_form_context):
    c, market = combined_form_context
    _, home = c["staff"]("Front Office Manager", "forms-room-manager", c["a"])
    _, retail = c["staff"]("Cost Controller", "forms-retail-room-denied", market)
    api = token_client(home)
    type_body = {"branch": str(c["a"].pk), "code": "AUD", "name": "Audit room type", "capacity": 2, "is_active": True}
    room_type = post(api, "hospitality-room-types", type_body)
    patch(api, "hospitality-room-types", room_type["id"], dict(type_body, name="Audit type revised"))
    room_body = {"branch": str(c["a"].pk), "room_type": str(room_type["id"]), "number": "AUD-301", "floor": "3", "is_active": True}
    room = post(api, "hospitality-rooms", room_body)
    patch(api, "hospitality-rooms", room["id"], dict(room_body, floor="4"))
    assert Room.objects.get(pk=room["id"]).floor == "4"
    outsider = api.post(API + "hospitality-room-types/", dict(type_body, branch=str(c["b"].pk), code="OTHER"), format="json")
    assert outsider.status_code == 403, outsider.data
    retail_response = token_client(retail).post(API + "hospitality-room-types/", dict(type_body, branch=str(market.pk)), format="json")
    assert retail_response.status_code == 404, retail_response.data
