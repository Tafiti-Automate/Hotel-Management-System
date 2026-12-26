"""Property-scoped catalogue administration, using the canonical recipe record."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.inventory.models import InventoryBalance, StoreLocation
from apps.materials_control.models import Recipe, OutletAssignment
from apps.inventory.retail_photos import make_thumbnail, MAX_INPUT_CHARS
from apps.materials_control.recipe_costing import expand_recipe_demand
from .models import POSMenuProfile, POSMenuChange

ZERO=Decimal("0.00")
MAX_PRICE=Decimal("9999999999999.99")

def scope(user,write=False):
    employee=getattr(user,"employee_profile",None)
    if not user.is_active or not employee or not employee.is_active or not employee.branch_id or not user.groups.filter(name="Cost Controller").exists() or not user.has_perm("materials_control.view_recipe") or (write and not user.has_perm("materials_control.change_recipe")):
        raise PermissionDenied("Assigned Cost Controller recipe permissions required.")
    return employee.branch_id

def scoped(branch):
    return Recipe.objects.filter(outlet__branch_id=branch,is_sub_recipe=False).select_related("outlet","pos_menu_profile").defer("pos_menu_profile__photo_thumbnail")

def snapshot(recipe):
    profile=getattr(recipe,"pos_menu_profile",None)
    return {"category":profile.category if profile else "", "description":profile.description if profile else "",
            "hidden":profile.hidden if profile else False,"selling_price":format(recipe.selling_price,".2f"),
            "subcategory":profile.subcategory if profile else "", "photo_revision":profile.photo_revision if profile else ""}

def row(recipe):
    return {"id":str(recipe.pk),"code":recipe.code,"name":recipe.name,"outlet":str(recipe.outlet_id),
            "outlet_name":recipe.outlet.name,"status":recipe.status,"currency":"UGX","target_food_cost_percent":str(recipe.target_food_cost_percent),
            **snapshot(recipe)}

def cost_preview(recipe):
    # Only positive current outlet weighted-average costs qualify. Supplier quotes
    # or missing balances are not assumed to be actual ingredient costs.
    try:
        demand=expand_recipe_demand(recipe,Decimal(1),require_published=recipe.status==Recipe.STATUS_PUBLISHED)
    except ModelValidationError:
        return {"cost":None,"suggested_price":None,"notice":"Recipe costing could not be validated."}
    balances={x.item_id:x.weighted_average_cost for x in InventoryBalance.objects.filter(store_id=recipe.outlet_id,item_id__in=demand)}
    if not demand or any(q<=0 or balances.get(k,ZERO)<=0 for k,q in demand.items()):
        return {"cost":None,"suggested_price":None,"notice":"Positive outlet WAC required for every ingredient; no estimated price generated."}
    cost=sum((quantity*balances[key] for key,quantity in demand.items()),ZERO)
    target=recipe.target_food_cost_percent
    suggested=(cost*100/target).quantize(Decimal(".01"),rounding=ROUND_HALF_UP) if 0<target<=100 else None
    if suggested is not None and not ZERO<suggested<=MAX_PRICE:
        suggested=None
    return {"cost":str(cost.quantize(Decimal(".01"),rounding=ROUND_HALF_UP)),
            "suggested_price":str(suggested) if suggested is not None else None,
            "notice":"Indicative ingredient-cost target only. Tax-inclusive selling price, overheads and approval evidence must be reviewed separately."}

class MenuInput(serializers.Serializer):
    category=serializers.CharField(max_length=80,allow_blank=True)
    description=serializers.CharField(max_length=250,allow_blank=True)
    hidden=serializers.BooleanField()
    selling_price=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=ZERO)
    expected=serializers.DictField()
    reason=serializers.CharField(min_length=12,max_length=250)
    subcategory=serializers.CharField(max_length=80,allow_blank=True,required=False)
    image=serializers.CharField(allow_null=True,max_length=MAX_INPUT_CHARS,required=False)

def output(data):
    response=Response(data);response["Cache-Control"]="no-store";return response

class MenuManagement(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        branch=scope(request.user)
        query=scoped(branch)
        filters=serializers.UUIDField(required=False)
        outlet=request.query_params.get("outlet")
        if outlet:query=query.filter(outlet_id=filters.run_validation(outlet))
        search=request.query_params.get("search","").strip()
        if len(search)>180:raise ValidationError("Search is too long.")
        if search:
            from django.db.models import Q
            query=query.filter(Q(name__icontains=search)|Q(code__icontains=search)|Q(pos_menu_profile__category__icontains=search)|Q(pos_menu_profile__subcategory__icontains=search))
        records=list(query.order_by("name","pk")[:501])
        if len(records)>500:raise ValidationError("More than 500 items match; choose an outlet or narrower search.")
        return output({"menu_items":[row(recipe) for recipe in records],
            "outlets":[{"id":str(o.pk),"name":o.name} for o in StoreLocation.objects.filter(branch_id=branch,is_active=True).order_by("name")]})

class MenuManagementDetail(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request,recipe_id):
        recipe=scoped(scope(request.user)).filter(pk=recipe_id).first()
        if not recipe:raise NotFound("Menu item not found in this property.")
        history=recipe.pos_menu_changes.select_related("actor").order_by("-created_at")[:100]
        return output({"item":[row(recipe)],"costing":[cost_preview(recipe)],
            "history":[{"id":str(x.pk),"created_at":x.created_at.isoformat(),"operator":x.actor.get_username(),"previous":x.previous,"current":x.current,"reason":x.reason} for x in history]})

    @transaction.atomic
    def post(self,request,recipe_id):
        branch=scope(request.user,write=True)
        data=MenuInput(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        # Lock the canonical recipe, not the nullable profile outer join.
        recipe=Recipe.objects.select_for_update().filter(pk=recipe_id,outlet__branch_id=branch,is_sub_recipe=False).first()
        if not recipe:raise NotFound("Menu item not found in this property.")
        if recipe.status==Recipe.STATUS_ARCHIVED:raise ValidationError("Archived recipes cannot be changed.")
        old=snapshot(recipe)
        # Existing clients can still edit their original four fields. A client
        # changing presentation metadata must prove it read the complete snapshot.
        legacy={k:old[k] for k in ("category","description","hidden","selling_price")}
        if values["expected"]!=old and (values["expected"]!=legacy or "subcategory" in values or "image" in values):
            raise ValidationError("Menu item changed since it was loaded. Refresh and review again.")
        price=values["selling_price"]
        if recipe.status==Recipe.STATUS_PUBLISHED and price!=recipe.selling_price and price<=ZERO:
            raise ValidationError("Use Hide to remove a published menu item from sale, not a zero price.")
        new={**old,"category":values["category"].strip(),"description":values["description"].strip(),"hidden":values["hidden"],"selling_price":format(price,".2f")}
        if "subcategory" in values:
            new["subcategory"]=values["subcategory"].strip()
        photo_changes={}
        if "image" in values:
            image=values["image"]
            # Uploaded photographs are converted to bounded JPEGs in-browser.
            # Server re-encodes and strips metadata with the shared retail validator.
            if image is not None and not image.startswith("data:image/jpeg;base64,"):
                raise ValidationError("Choose a JPEG, PNG or WebP image using the photo uploader.")
            thumbnail=make_thumbnail(image) if image is not None else ""
            new["photo_revision"]=sha256(thumbnail.encode("ascii")).hexdigest() if thumbnail else ""
            photo_changes={"photo_thumbnail":thumbnail}
        if old==new:return output({"item":[row(recipe)]})
        POSMenuProfile.objects.update_or_create(recipe=recipe,defaults={**{k:new[k] for k in ("category","description","hidden","subcategory","photo_revision")},**photo_changes})
        if price!=recipe.selling_price:
            # All current order lines retain their original immutable price snapshots.
            recipe.selling_price=price;recipe.save(update_fields=("selling_price","updated_at"))
        POSMenuChange.objects.create(recipe=recipe,actor=request.user,previous=old,current=new,reason=values["reason"])
        return output({"item":[row(scoped(branch).get(pk=recipe.pk))]})


class MenuPhoto(APIView):
    """Only own-property Cost Control or assigned POS staff can retrieve a registered photo."""
    permission_classes=[IsAuthenticated]

    def get(self,request,recipe_id):
        user=request.user
        employee=getattr(user,"employee_profile",None)
        if not user.is_active or not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("Assigned active property required.")
        if user.groups.filter(name="Cost Controller").exists():
            branch=scope(user)
            recipes=scoped(branch)
        elif user.has_perm("hospitality.view_poscheck") and user.groups.filter(
            name__in=("Waiter","Bartender","Bar Supervisor","Cashier","F&B Manager")
        ).exists():
            outlets=OutletAssignment.objects.filter(employee=employee,is_active=True,outlet__is_active=True,
                                                    outlet__branch_id=employee.branch_id).values_list("outlet_id",flat=True)
            recipes=scoped(employee.branch_id).filter(outlet_id__in=outlets,status=Recipe.STATUS_PUBLISHED,
                                                       selling_price__gt=0).exclude(pos_menu_profile__hidden=True)
        else:
            raise PermissionDenied("Menu photo access is restricted to menu and assigned POS staff.")
        recipe=recipes.filter(pk=recipe_id).values("pos_menu_profile__photo_thumbnail","pos_menu_profile__photo_revision").first()
        if not recipe:
            raise NotFound("Menu item not found.")
        return output({"photo_thumbnail":recipe["pos_menu_profile__photo_thumbnail"] or None,
                       "photo_revision":recipe["pos_menu_profile__photo_revision"] or ""})
