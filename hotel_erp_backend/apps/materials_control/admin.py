from django.contrib import admin
from core.identity_admin import ReadOnlyIdentityAdminMixin

from apps.materials_control.models import (
    BudgetOverride,
    CostCenterBudget,
    FiscalPeriod,
    GLExport,
    GLAccountMapping,
    IntegrationConfig,
    OutletAssignment,
    POSImportBatch,
    POSPLUMapping,
    POSSaleLine,
    Recipe,
    RecipeIngredient,
    UsageGroup,
    WasteRecord,
)


admin.site.register(
    (
        WasteRecord,
        UsageGroup,
        Recipe,
        RecipeIngredient,
        POSPLUMapping,
        POSImportBatch,
        POSSaleLine,
        CostCenterBudget,
        BudgetOverride,
        FiscalPeriod,
        GLExport,
        GLAccountMapping,
        IntegrationConfig,
    )
)



@admin.register(OutletAssignment)
class ReadOnlyOutletAssignmentAdmin(ReadOnlyIdentityAdminMixin,admin.ModelAdmin):
    list_display=("employee","outlet","is_primary","is_active")
