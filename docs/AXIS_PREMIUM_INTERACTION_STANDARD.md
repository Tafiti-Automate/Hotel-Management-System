# Tafiti AXIS enterprise interaction standard

The system retains its approved green, gold and neutral palette and existing React/Next,
TanStack Table, Lucide and Django architecture. Benchmark sources:
[Ant Design tables](https://ant.design/components/table/), [Ant Design forms](https://ant.design/components/form/),
[Ant Design drawers](https://ant.design/components/drawer/), [AlignUI switches](https://www.alignui.com/docs/v1.2/ui/switch),
[AlignUI modals](https://www.alignui.com/docs/v1.2/ui/modal) and [AlignUI drawers](https://www.alignui.com/docs/v1.2/ui/drawer).
The patterns are adapted within AXIS; there is no new design-library dependency.

## Shared controls

- Use `AxisSwitch` for reversible presentation/preferences only. A switch must not
  bypass a bank/payment, inventory, purchasing, or access approval.
- Use the same role-filtered navigation source for sidebar and keyboard command
  search. Preserve scope, focus, and the authorized route gate. Search results
  never perform purchases, payments or posting.
- Use `EnterpriseTable` for bounded registers. Keep identity, status and material
  financial or inventory columns visible. Only an explicitly marked secondary
  column can be hidden, and its value must still be available in the record
  inspector. Save only presentation settings per identity, branch, role, route
  and register, never record values or search terms. Transaction-selection
  registers retain deliberate selection and search behavior.
- Use a native centered dialog for focused tasks and a drawer for details or
  simple edit forms. Keep main context mounted, focus contained, title/action
  areas accessible and unsaved/uncertain submissions protected. Long line-entry
  workflows retain dedicated workspaces.
- Keep transitions between 150 and 180 ms for controls and overlays. No
  geometry-changing animations on operational tables, no animation for users
  requesting reduced motion, and no screen-only rules in print documents.
- Save/approval/payment/stock feedback must be based on confirmed server
  responses. If uncertain, show recovery or verify original reference before retry.
- Desktop registers can scroll internally with headers intact. Mobile can flow
  naturally with finger-sized controls, readable text and no body-wide overflow.

## Rollout

Existing global controls and 14 shared EnterpriseTable uses inherit this layer.
The article master is the initial example of optional-column disclosure: the
secondary batch/expiry facts remain visible in the inspector. Other screens can
adopt these components incrementally without altering their domain services.
Use authentic role tests for any new or converted workflow and test at desktop,
tablet and phone widths. Physical POS peripherals, actual deployment and client
acceptance remain separate validation steps.
