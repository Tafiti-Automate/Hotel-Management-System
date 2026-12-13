# Receipt-backed fixed asset acquisitions

1. Post a GRN with accepted asset items (explicit Fixed Asset business type or recognized asset major group).
2. Finance > Financial Reports > Fixed Assets > Received Asset Evidence. Select the receipt, verify the supplier invoice, physical equipment, returns and existing GL, assign each unit an asset tag and location, choose accounts and depreciation policy.
3. Prepare a draft acquisition journal. The source receipt and ordinal are unique, and the system calculates cost from receipt data. The GM approves in Journal Register; the Financial Manager posts. Only then is the asset included in the posted register and depreciation report.
4. Depreciation starts the calendar month after the in-service date. The existing month-end approval/posting controls remain.
5. Existing receipt items can be used without receiving again. This workflow does not reconcile historical/manual asset entries automatically, dispose assets, handle fractional units, reverse draft acquisitions, or move operational inventory; Finance must verify the offset and avoid duplicate inventory/GL value. Receipts with supplier return activity require manual reconciliation. The existing opening register is unchanged.

Migrations are additive. Production needs the finance 0015 and materials_control 0011 migrations, deployment and role-based acceptance testing before declaring completion.
