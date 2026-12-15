from django.urls import path
from apps.hospitality.electronic_finance_api import ElectronicEvidenceRegister, ElectronicEvidenceReview, ProviderEvidenceRefresh
from apps.hospitality.authorization_api import SettlementAuthorizationRegister, SettlementAuthorizationAction
from apps.hospitality.cash_reversal_api import CashReversalRegister, CashReversalDecision
from apps.hospitality.item_return_api import ItemReturnRegister,ItemReturnDecision
from apps.hospitality.electronic_clearing import ClearingCentre,ClearingDetail
from apps.hospitality.deposit_api import DepositRegister, DepositOptions, DepositAllocation
from apps.hospitality.day_close_api import DayCloseRegister, DayCloseAction
from rest_framework.routers import DefaultRouter
from .hotel_profitability_api import HotelProfitability, HotelBudgets, HotelBudgetReview, HotelProfitabilityExport
from .room_statistics_api import RoomStatisticsRegister, RoomStatisticsReview
from .pos_sales_reports import DetailedPOSSales, POSReportDetail, POSCashiersReport
from .pos_report_centre import POSReportCatalogue, POSReportData
from .chart_import import ChartCentre, ChartUpload, ChartImportDetail, ChartImportAction, ChartExport
from .operational_mapping import MappingCentre, MappingDecision
from .receivables import CustomerReceivables
from .customer_receipts import CustomerCreditReceipts
from .supplier_balances import SupplierBalances
from .bank_statements import BankStatementCentre, BankStatementDetail, BankStatementAction
from .asset_disposal import AssetDisposals
from .payroll_ledger import PayrollAccrualCentre
from .department_performance import DepartmentPerformance
from .shared_cost_allocation import SharedCostProposals, SharedCostDecision
from .client_finance_reports import DailyTrialBalance, DepartmentJournal, DepartmentCodes, DepartmentAttribution, DepartmentMappings, DepartmentMappingDecision
from .period_close import PeriodCloseCentre, PeriodCloseDetail, PeriodCloseDecision
from .event_finance import EventFinanceCentre, EventFinanceDetail
from .financial_reports import FinancialStatements, FinancialAccounts, FinancialJournals, FinancialJournalAction, FinancialAssets, FinancialAssetReceipts, FinancialAssetAcquisitions, FinancialAssetDepreciation, FinancialPOSReports, FinancialReconciliations, FinancialReconciliationConfirm

from apps.finance.views import (
    BankAccountViewSet,
    BankTransactionViewSet,
    CashFlowViewSet,
    DailyCashSummaryViewSet,
    ExpenseCategoryViewSet,
    ExpenseViewSet,
    PaymentMethodViewSet,
    SupplierInvoiceViewSet,
    SupplierInvoiceItemViewSet,
    SupplierPaymentViewSet,
    SupplierCreditNoteViewSet,
    SupplierPaymentReconciliationViewSet,
)


router = DefaultRouter()
router.register("payment-methods", PaymentMethodViewSet, basename="payment-method")
router.register("cashflows", CashFlowViewSet, basename="cashflow")
router.register("daily-cash-summaries", DailyCashSummaryViewSet, basename="daily-cash-summary")
router.register("bank-accounts", BankAccountViewSet, basename="bank-account")
router.register("bank-transactions", BankTransactionViewSet, basename="bank-transaction")
router.register("expense-categories", ExpenseCategoryViewSet, basename="expense-category")
router.register("expenses", ExpenseViewSet, basename="expense")
router.register("supplier-invoices", SupplierInvoiceViewSet, basename="supplier-invoice")
router.register("supplier-invoice-items", SupplierInvoiceItemViewSet, basename="supplier-invoice-item")
router.register("supplier-payments", SupplierPaymentViewSet, basename="supplier-payment")
router.register("supplier-credit-notes", SupplierCreditNoteViewSet, basename="supplier-credit-note")
router.register("supplier-payment-reconciliations", SupplierPaymentReconciliationViewSet, basename="supplier-payment-reconciliation")

urlpatterns = router.urls + [
    path('financial-reports/hotel-profitability/', HotelProfitability.as_view()),
    path('financial-reports/hotel-profitability/export/', HotelProfitabilityExport.as_view()),
    path('financial-reports/room-statistics/', RoomStatisticsRegister.as_view()),
    path('financial-reports/room-statistics/<uuid:row_id>/review/', RoomStatisticsReview.as_view()),
    path('financial-reports/hotel-budgets/', HotelBudgets.as_view()),
    path('financial-reports/hotel-budgets/<uuid:budget_id>/review/', HotelBudgetReview.as_view()),
    path('financial-reports/day-close/', DayCloseRegister.as_view()),
    path('financial-reports/day-close/<uuid:outlet_id>/close/', DayCloseAction.as_view()),
    path('financial-reports/deposits/', DepositRegister.as_view()),
    path('financial-reports/deposits/<uuid:row_id>/options/', DepositOptions.as_view()),
    path('financial-reports/deposits/<uuid:row_id>/allocate/', DepositAllocation.as_view()),
    path('financial-reports/electronic-clearing/',ClearingCentre.as_view()),
    path('financial-reports/electronic-clearing/<uuid:payout_id>/',ClearingDetail.as_view()),
    path('financial-reports/item-returns/',ItemReturnRegister.as_view()),
    path('financial-reports/item-returns/<uuid:row_id>/review/',ItemReturnDecision.as_view()),
    path('financial-reports/cash-reversals/', CashReversalRegister.as_view()),
    path('financial-reports/cash-reversals/<uuid:row_id>/review/', CashReversalDecision.as_view()),
    path('financial-reports/pos-authorizations/', SettlementAuthorizationRegister.as_view()),
    path('financial-reports/pos-authorizations/<uuid:row_id>/<str:action>/', SettlementAuthorizationAction.as_view()),
    path('financial-reports/electronic-evidence/', ElectronicEvidenceRegister.as_view()),
    path('financial-reports/electronic-evidence/<uuid:evidence_id>/provider-status/',ProviderEvidenceRefresh.as_view()),
    path('financial-reports/electronic-evidence/<uuid:evidence_id>/review/', ElectronicEvidenceReview.as_view()),
    path('financial-reports/reconciliations/', FinancialReconciliations.as_view()),
    path('financial-reports/reconciliations/<uuid:entry_id>/confirm/', FinancialReconciliationConfirm.as_view()),
    path('financial-reports/assets/', FinancialAssets.as_view()),
    path('financial-reports/asset-disposals/', AssetDisposals.as_view()),
    path('financial-reports/payroll-accruals/', PayrollAccrualCentre.as_view()),
    path('financial-reports/department-performance/', DepartmentPerformance.as_view()),
    path('financial-reports/event-finance/', EventFinanceCentre.as_view()),
    path('financial-reports/event-finance/<uuid:booking_id>/', EventFinanceDetail.as_view()),
    path('financial-reports/period-close/', PeriodCloseCentre.as_view()),
    path('financial-reports/period-close/<uuid:period_id>/', PeriodCloseDetail.as_view()),
    path('financial-reports/period-close/<uuid:period_id>/decision/', PeriodCloseDecision.as_view()),
    path('financial-reports/asset-receipts/', FinancialAssetReceipts.as_view()),
    path('financial-reports/asset-acquisitions/', FinancialAssetAcquisitions.as_view()),
    path('financial-reports/assets/<uuid:asset_id>/depreciation/', FinancialAssetDepreciation.as_view()),
    path('financial-reports/customer-receivables/', CustomerReceivables.as_view()),
    path('financial-reports/customer-credit-receipts/', CustomerCreditReceipts.as_view()),
    path('financial-reports/supplier-balances/', SupplierBalances.as_view()),
    path('financial-reports/bank-statements/', BankStatementCentre.as_view()),
    path('financial-reports/bank-statements/<uuid:batch_id>/', BankStatementDetail.as_view()),
    path('financial-reports/bank-statements/<uuid:batch_id>/action/', BankStatementAction.as_view()),
    path('financial-reports/statements/', FinancialStatements.as_view()),
    path('financial-reports/daily-trial-balance/', DailyTrialBalance.as_view()),
    path('financial-reports/department-journal/', DepartmentJournal.as_view()),
    path('financial-reports/department-codes/', DepartmentCodes.as_view()),
    path('financial-reports/department-attribution/', DepartmentAttribution.as_view()),
    path('financial-reports/shared-costs/', SharedCostProposals.as_view()),
    path('financial-reports/shared-costs/<uuid:allocation_id>/decision/', SharedCostDecision.as_view()),
    path('financial-reports/department-mappings/', DepartmentMappings.as_view()),
    path('financial-reports/department-mappings/<uuid:mapping_id>/decision/', DepartmentMappingDecision.as_view()),
    path('financial-reports/pos-reports/', FinancialPOSReports.as_view()),
    path('financial-reports/pos-report-centre/', POSReportCatalogue.as_view()),
    path('financial-reports/pos-report-centre/<str:report_id>/', POSReportData.as_view()),
    path('financial-reports/pos-sales/', DetailedPOSSales.as_view()),
    path('financial-reports/pos-sales/<uuid:check_id>/details/', POSReportDetail.as_view()),
    path('financial-reports/pos-cashiers/', POSCashiersReport.as_view()),
    path('financial-reports/account-mappings/',MappingCentre.as_view()),
    path('financial-reports/account-mappings/<uuid:mapping_id>/<str:action>/',MappingDecision.as_view()),
    path('financial-reports/chart-centre/', ChartCentre.as_view()),
    path('financial-reports/chart-centre/upload/', ChartUpload.as_view()),
    path('financial-reports/chart-centre/export/', ChartExport.as_view()),
    path('financial-reports/chart-centre/imports/<uuid:batch_id>/', ChartImportDetail.as_view()),
    path('financial-reports/chart-centre/imports/<uuid:batch_id>/<str:action>/', ChartImportAction.as_view()),
    path('financial-reports/accounts/', FinancialAccounts.as_view()),
    path('financial-reports/journals/', FinancialJournals.as_view()),
    path('financial-reports/journals/<uuid:journal_id>/<str:action>/', FinancialJournalAction.as_view()),
]
