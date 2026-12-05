import { useEffect, useRef, useState } from 'react'
import { useApp } from '../state/AppContext'
import { HelpLabel } from './HelpLabel'
import { Icon } from './Icon'
import { cfg, getOptions, type Row } from '../lib/data'
import { normalizeUgandaPhone, UGANDA_PHONE_HINT } from '../lib/ugandaPhone'
import { formWizardPages } from '../features/shared/formWizard'


function SmallFolderGraphic({ open = false, color = "var(--accent)" }: { open?: boolean; color?: string }) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" style={{ flex: 'none', display: 'block' }}>
    <path d="M3.5 6.4c0-1 .8-1.8 1.8-1.8h4l1.7 1.8h7.7c1 0 1.8.8 1.8 1.8v1H3.5V6.4Z" fill={color} opacity={open ? .72 : .58} />
    {open
      ? <path d="M3.9 9.2h16.6c.8 0 1.4.7 1.2 1.5L19.1 18c-.2.8-.9 1.3-1.7 1.3H5.8c-.8 0-1.4-.5-1.6-1.2l-1.5-7c-.2-.9.4-1.9 1.2-1.9Z" fill={color} />
      : <path d="M3.5 8.8h17v8.3c0 1-.8 1.8-1.8 1.8H5.3c-1 0-1.8-.8-1.8-1.8V8.8Z" fill={color} />}
  </svg>
}

function SmallItemGraphic({ color = "var(--accent)" }: { color?: string }) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" style={{ flex: 'none', display: 'block' }}>
    <path d="M5 7.2 12 3l7 4.2v9.6L12 21l-7-4.2V7.2Z" stroke={color} strokeWidth="1.7" strokeLinejoin="round" />
    <path d="m5.3 7.4 6.7 4 6.7-4M12 11.4V21" stroke={color} strokeWidth="1.7" strokeLinejoin="round" />
  </svg>
}

const helperCardStyle = { display: 'flex', alignItems: 'flex-start', gap: 10, padding: '10px 12px', borderRadius: 8, background: 'var(--accent-soft)', color: 'var(--text)', fontSize: 12, lineHeight: 1.5, border: '1px solid color-mix(in srgb, var(--accent) 32%, white)' } as const

function optionLabel(value: string): string {
  if (value === 'UGX') return 'UGX — USh (Ugandan shilling)'
  if (value === 'KES') return 'KES — KSh (Kenyan shilling)'
  if (value === 'USD') return 'USD — $ (US dollar)'
  if (value === 'TZS') return 'TZS — TSh (Tanzanian shilling)'
  if (value === 'RWF') return 'RWF — FRw (Rwandan franc)'
  if (value === 'hotel_purchase') return 'Hotel purchase'
  if (value === 'department') return 'Department'
  if (value === 'manual') return 'Other special purchase'
  if (value === 'capital_asset') return 'Equipment or furniture for long-term use'
  if (value === 'emergency') return 'Urgent or emergency purchase'
  if (value === 'project') return 'Purchase for a specific project'
  if (value === 'service') return 'Service or item that is not kept in store'
  return value
}

function categoryParentOptions(options: string[], categories: Row[], editingName: string): string[] {
  if (!editingName) return options
  const byName = new Map(categories.map((category) => [String(category.name), category]))

  return options.filter((option) => {
    let category = byName.get(option)
    const visited = new Set<string>()
    while (category && !visited.has(String(category.name))) {
      const name = String(category.name)
      if (name === editingName) return false
      visited.add(name)
      category = byName.get(String(category.parent))
    }
    return true
  })
}

function categoryOptionLabel(option: string, categories: Row[]): string {
  const category = categories.find((candidate) => String(candidate.name) === option)
  return String(category?.path || option)
}

export default function FormDrawer() {
  const app = useApp()
  const f = app.form
  const [values, setValues] = useState<Row>({})
  const [step, setStep] = useState(0)
  const [requestedSearchField, setRequestedSearchField] = useState('')
  const searchInputRefs = useRef<Record<string, HTMLInputElement | null>>({})
  const [employeePhoto, setEmployeePhoto] = useState<File | null>(null)
  const [employeePhotoPreview, setEmployeePhotoPreview] = useState('')
  const roleKey = app.user.role.trim().toLowerCase()
  const canRequestOnBehalf = app.user.isSuperuser || roleKey === 'system administrator'
  const canPurchaseOnBehalf = app.user.isSuperuser || ['system administrator', 'general manager'].includes(roleKey)
  const signedInEmployee = app.data.employees.find((employee) =>
    String(employee.id) === app.user.employeeId
    || String(employee.employeeCode) === app.user.employeeCode
    || String(employee.userId) === app.user.id,
  )
  const locksStoreIdentity = f?.entity === 'storeRequisitions' && !canRequestOnBehalf
  const locksPurchaseIdentity = f?.entity === 'requisitions' && !canPurchaseOnBehalf

  // Seed the form whenever a new target opens.
  useEffect(() => {
    if (!f) return
    const conf = cfg[f.entity]
    const existing = f.id ? app.data[f.entity].find((x) => x.id === f.id) : null
    const seed: Row = {}
    conf.fields?.forEach((fd) => {
      const fallback = fd.key === 'currency'
        ? 'UGX'
        : f.entity === 'locations' && fd.key === 'status'
          ? 'Active'
          : f.entity === 'locations' && fd.key === 'isDefault'
            ? 'No'
            : ''
      seed[fd.key] = existing && existing[fd.key] != null ? existing[fd.key] : fallback
    })
    if (!existing && f.initialValues) {
      Object.assign(seed, f.initialValues)
    }
    if (f.entity === 'employees' && !f.id && roleKey === 'hr manager') {
      seed.branch = app.data.branches.find((branch) =>
        String(branch.id) === String(app.user.branchId)
      )?.name || ''
    }
    // Default new stores to the Cost Controller's assigned property, not an
    // arbitrary branch. Other branches may be selected only within that hotel.
    if (f.entity === 'locations' && !f.id && roleKey === 'cost controller') {
      seed.branch = app.data.branches.find((branch) =>
        String(branch.id) === String(app.user.branchId)
      )?.name || ''
    }
    // Opening the "New Major Group" action must never inherit the last
    // Item Group's parent, even if the parent field is hidden.
    if (f.entity === 'categories' && !f.id && f.preset === 'majorGroup') {
      seed.parent = ''
    }
    if (f.entity === 'requisitions') {
      seed.request_type = existing?.request_type || 'department'
      seed.procurement_source = existing?.procurement_source || 'manual'
      if (!canPurchaseOnBehalf && signedInEmployee) {
        seed.department = signedInEmployee.department
        seed.requester = signedInEmployee.name
      }
    }
    if (f.entity === 'storeRequisitions' && !canRequestOnBehalf && signedInEmployee) {
      seed.department = signedInEmployee.department
      seed.requester = signedInEmployee.name
    }
    if (f.entity === 'items') {
      seed.batchTracking = existing?.batchTracking ? 'Yes' : 'No'
      seed.expiryTracking = existing?.expiryTracking ? 'Yes' : 'No'
      seed.taxTreatment = existing
        ? (existing.vatApplicable ? 'VAT applicable (18%)' : 'No VAT (0%)')
        : ''
      if (existing) {
        const itemGroup = app.data.categories.find((category) => String(category.name) === String(existing.category))
        const majorGroup = app.data.categories.find((category) => String(category.id) === String(itemGroup?.parentId))
        seed.majorGroup = majorGroup?.name || ''
      }
    }
    setValues(seed)
    setEmployeePhoto(null)
    setEmployeePhotoPreview(f.entity === 'employees' ? String(existing?.photo || '') : '')
    setStep(0)
    setRequestedSearchField('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [f?.entity, f?.id, f?.preset, f?.initialValues, canPurchaseOnBehalf, canRequestOnBehalf, signedInEmployee?.id])

  useEffect(() => {
    return () => {
      if (employeePhotoPreview.startsWith('blob:')) URL.revokeObjectURL(employeePhotoPreview)
    }
  }, [employeePhotoPreview])

  useEffect(() => {
    if (f?.entity !== 'supplierItems' || step !== 0 || !requestedSearchField) return
    const frame = window.requestAnimationFrame(() => {
      const input = searchInputRefs.current[requestedSearchField]
      if (!input) return
      input.focus()
      try { input.showPicker?.() } catch { /* Typing remains available when the browser blocks the picker. */ }
      setRequestedSearchField('')
    })
    return () => window.cancelAnimationFrame(frame)
  }, [f?.entity, requestedSearchField, step])

  if (!f) return null
  const conf = cfg[f.entity]
  const fields = conf.fields || []
  const isHotelPurchase = f.entity === 'requisitions' && values.request_type === 'hotel_purchase'
  const visibleFields = fields.filter((fd) => {
    if (isHotelPurchase && ['department', 'requester'].includes(fd.key)) return false
    if (locksStoreIdentity && ['department', 'requester', 'store'].includes(fd.key)) return false
    if (locksPurchaseIdentity && ['request_type', 'department', 'requester'].includes(fd.key)) return false
    if (f.entity === 'employees' && !f.id && fd.key === 'status') return false
    // IT controls account identifiers and resets. HR maintains staff profile data.
    if (f.entity === 'employees' && fd.key === 'employeeCode') return false
    if (f.entity === 'employees' && fd.key === 'password') return false
    if (f.entity === 'employees' && f.id && fd.key === 'email') return false
    if (f.entity === 'categories' && !f.id && f.preset === 'majorGroup' && fd.key === 'parent') return false
    return true
  })
  const wizardPages = formWizardPages(f.entity, visibleFields)
  const wizard = wizardPages.length > 1
  const pageCount = wizardPages.length
  const pageFields = wizardPages[Math.min(step, pageCount - 1)]
  const showSearchOptions = (fieldKey: string) => {
    const input = searchInputRefs.current[fieldKey]
    if (!input) return
    input.focus()
    try { input.showPicker?.() } catch { /* The focused search input is the fallback. */ }
  }
  const title = f.id
    ? `Edit ${conf.singular || ''}`
    : f.preset === 'majorGroup'
      ? 'New Major Group'
      : f.preset === 'itemGroup'
        ? 'New Item Group'
        : f.preset === 'item'
          ? 'New Item'
          : `New ${conf.singular || ''}`
  const editingRecord = f.id
    ? app.data[f.entity].find((record) => record.id === f.id)
    : null
  const baseUnitLocked = f.entity === 'items' && Boolean(editingRecord?.baseUnitLocked)
  const editingCategoryName = f.entity === 'categories' && f.id
    ? String(app.data.categories.find((category) => category.id === f.id)?.name || '')
    : ''

  const setVal = (key: string, raw: string, numeric: boolean) =>
    setValues((v) => {
      const next = { ...v, [key]: numeric ? Number(raw || 0) : raw }
      if (f.entity === 'requisitions' && key === 'request_type' && raw === 'hotel_purchase') {
        next.department = ''
        next.requester = ''
      }
      if (f.entity === 'itemUnits' && key === 'role') {
        next.unit = ''
        if (raw === 'Base unit') next.conversionFactor = 1
      }
      if (f.entity === 'items' && key === 'majorGroup') next.category = ''
      return next
    })

  const submit = async () => {
    if (f.entity === 'itemUnits' && values.role !== 'Base unit' && Number(values.conversionFactor || 0) <= 1) {
      app.showWorkflowAlert(
        'Invalid unit conversion',
        'The selected unit must contain more than one base stock unit. Example: 1 carton = 12 pieces.',
        'warning',
      )
      return
    }
    if (f.entity === 'itemUnits' && values.role === 'Base unit' && Number(values.conversionFactor || 0) !== 1) {
      app.showWorkflowAlert('Invalid base-unit conversion', 'The Article base stock unit must always have a conversion factor of 1.', 'warning')
      return
    }
    // Normalize numeric fields before saving.
    const out: Row = {}
    visibleFields.forEach((fd) => {
      const v = values[fd.key]
      out[fd.key] = fd.type === 'number' ? Number(v || 0) : v
    })
    try {
      if (f.entity === 'employees') out.contact = normalizeUgandaPhone(values.contact)
      if (f.entity === 'suppliers') out.phone = normalizeUgandaPhone(values.phone, true)
      if (f.entity === 'branches') out.contact = normalizeUgandaPhone(values.contact)
    } catch {
      app.showWorkflowAlert('Invalid Uganda phone number', UGANDA_PHONE_HINT, 'warning')
      return
    }
    if (f.entity === 'employees') {
      if (employeePhoto) out.photoFile = employeePhoto
      if (!f.id) out.status = 'Active'
    }
    if (f.entity === 'requisitions') {
      out.request_type = 'department'
      out.procurement_source = values.procurement_source || 'manual'
    }
    if (f.entity === 'storeRequisitions' && !String(values.purpose || '').trim()) {
      app.showWorkflowAlert('Purpose required', 'Enter the reason for this store request before continuing.', 'warning')
      return
    }
    if (f.entity === 'categories') {
      const name = String(values.name || '').trim()
      if (!name) {
        app.showWorkflowAlert('Group name required', 'Enter a Major Group or Item Group name before saving.', 'warning')
        return
      }
      out.name = name
      const alreadyExists = app.data.categories.find(
        (category) => String(category.name).trim().toLocaleLowerCase() === name.toLocaleLowerCase()
          && String(category.id) !== String(f.id || ''),
      )
      if (alreadyExists) {
        app.showWorkflowAlert('Group name already in use', 'A group with this name already exists. Select it from the catalogue, or enter a distinct name.', 'warning')
        return
      }
    }
    if (f.entity === 'categories' && !f.id) {
      if (f.preset === 'majorGroup') {
        out.parent = null
      }
      if (f.preset === 'itemGroup') {
        if (!String(values.parent || '').trim()) {
          app.showWorkflowAlert('Major Group required', 'Select the Major Group that will contain this Item Group.', 'warning')
          return
        }
        const parent = app.data.categories.find((category) => String(category.name) === String(values.parent))
        if (!parent || parent.parentId) {
          app.showWorkflowAlert('Choose a Major Group', 'An Item Group must be created directly under a Major Group.', 'warning')
          return
        }
      }
    }
    if (f.entity === 'items') {
      if (!['VAT applicable (18%)', 'No VAT (0%)'].includes(String(values.taxTreatment || ''))) {
        app.showWorkflowAlert(
          'VAT selection required',
          'Choose VAT applicable or No VAT before saving this Article. Do not infer VAT from the Article name.',
          'warning',
        )
        return
      }
      if (!String(values.majorGroup || '').trim()) {
        app.showWorkflowAlert('Major Group required', 'Choose the Major Group before selecting an Item Group.', 'warning')
        return
      }
      if (!String(values.category || '').trim()) {
        app.showWorkflowAlert('Item Group required', 'Every item must belong to an Item Group under the selected Major Group.', 'warning')
        return
      }
      const chosenGroup = app.data.categories.find((category) => String(category.name) === String(values.category))
      if (!chosenGroup?.parentId) {
        app.showWorkflowAlert('Choose an Item Group', 'Items cannot be attached directly to a Major Group.', 'warning')
        return
      }
    }
    await app.saveForm(out)
  }

  return (
    <>
      <div className="form-overlay" onClick={app.formSaving ? undefined : app.closeForm} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(16,17,33,.4)' }} />
      <div className="form-drawer" style={{ position: 'fixed', top: 0, right: 0, bottom: 0, zIndex: 71, width: 520, maxWidth: '94vw', background: 'var(--surface)', boxShadow: '-8px 0 28px rgba(15,23,42,.16)', display: 'flex', flexDirection: 'column', animation: 'slideIn .22s ease' }}>
        <div className="form-page-header" style={{ padding: '18px 22px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="form-page-title">
            <div style={{ fontSize: 17, fontWeight: 650, color: 'var(--text)' }}>{title}</div>
            <div className="form-page-subtitle" style={{ marginTop: 4, color: 'var(--text-faint)', fontSize: 12 }}>
              {wizard
                ? `Step ${step + 1} of ${pageCount}`
                : f.id
                  ? `Update this ${String(conf.singular || 'record').toLowerCase()}`
                  : `Create a new ${String(conf.singular || 'record').toLowerCase()}`}
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
            {f.entity === 'supplierItems' && <button type="button" onClick={() => { setStep(0); setRequestedSearchField('article') }} className="hover-surface2" style={{ height: 36, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 7, padding: '0 12px', border: '1px solid var(--border)', borderRadius: 9, background: 'var(--surface)', color: 'var(--accent)', cursor: 'pointer', font: 'inherit', fontSize: 12, fontWeight: 750 }}><Icon name="search" size={17} />Search supplier/article</button>}
            <button type="button" aria-label="Back to the previous page" title="Back" onClick={app.closeForm} disabled={app.formSaving} className="hover-text form-back-button" style={{ width: 32, height: 32, border: 'none', background: 'var(--surface-2)', borderRadius: 9, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: app.formSaving ? 'wait' : 'pointer', color: 'var(--text-muted)' }}>
              <Icon name="arrow_back" size={19} />
            </button>
          </div>
        </div>

        {wizard && <div className="form-step-progress" style={{ display: 'grid', gridTemplateColumns: `repeat(${pageCount},1fr)`, gap: 5, padding: '12px 22px', borderBottom: '1px solid var(--border)' }}>{Array.from({ length: pageCount }).map((_, index) => <span key={index} style={{ height: 3, borderRadius: 2, background: index <= step ? 'var(--accent)' : 'var(--border)' }} />)}</div>}

        <div className="form-body" style={{ flex: 1, overflowY: 'auto', padding: 22, display: 'flex', flexDirection: 'column', gap: 16 }}>
          {f.entity === 'employees' && <section style={{ display: 'grid', gridTemplateColumns: '88px minmax(0,1fr)', gap: 18, padding: 18, border: '1px solid color-mix(in srgb, var(--accent) 16%, var(--border))', borderRadius: 14, background: 'linear-gradient(180deg, color-mix(in srgb, var(--accent) 4%, white), var(--surface))', boxShadow: '0 1px 2px rgba(15,23,42,.04)' }}>
            <span style={{ width: 88, height: 88, flex: 'none', borderRadius: '50%', overflow: 'hidden', display: 'grid', placeItems: 'center', background: employeePhotoPreview ? 'var(--surface)' : 'linear-gradient(135deg, color-mix(in srgb, var(--accent) 16%, white), color-mix(in srgb, var(--accent) 8%, white))', border: '1px solid color-mix(in srgb, var(--accent) 16%, var(--border))', color: 'var(--accent)', fontSize: 24, fontWeight: 850, boxShadow: 'inset 0 0 0 1px rgba(255,255,255,.55)' }}>
              {employeePhotoPreview ? <img src={employeePhotoPreview} alt="Employee preview" style={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : String(`${values.firstName || ''} ${values.lastName || ''}`.trim() || 'EP').split(/\s+/).map((part) => part[0]).join('').slice(0, 2).toUpperCase()}
            </span>
            <div style={{ minWidth: 0 }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
                <div>
                  <div style={{ color: 'var(--text)', fontSize: 14.5, fontWeight: 800, letterSpacing: '-0.01em' }}>Employee photo</div>
                  <div style={{ marginTop: 4, color: 'var(--text-faint)', fontSize: 12.5, lineHeight: 1.55, maxWidth: 460 }}>Upload a clear profile photo for the employee record. The same image is used automatically for the linked user account avatar.</div>
                </div>
                <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', height: 26, padding: '0 10px', borderRadius: 999, background: 'var(--surface-2)', border: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 11.5, fontWeight: 700 }}>PNG, JPG/JPEG or WEBP · up to 5 MB</span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10, marginTop: 14 }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', height: 38, padding: '0 14px', border: '1px solid color-mix(in srgb, var(--accent) 25%, var(--border))', borderRadius: 10, background: 'var(--surface)', color: 'var(--text)', cursor: 'pointer', fontSize: 13, fontWeight: 800, boxShadow: '0 1px 2px rgba(15,23,42,.05)' }}>
                  {employeePhotoPreview ? 'Replace photo' : 'Upload photo'}
                  <input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(event) => {
                    const file = event.target.files?.[0] || null
                    if (!file) return
                    if (file.size > 5 * 1024 * 1024) { app.showWorkflowAlert('Photo too large', 'Employee photos must be 5 MB or smaller.', 'warning'); event.currentTarget.value = ''; return }
                    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) { app.showWorkflowAlert('Unsupported photo', 'Upload a PNG, JPG/JPEG, or WEBP image.', 'warning'); event.currentTarget.value = ''; return }
                    if (employeePhotoPreview.startsWith('blob:')) URL.revokeObjectURL(employeePhotoPreview)
                    setEmployeePhoto(file)
                    setEmployeePhotoPreview(URL.createObjectURL(file))
                  }} />
                </label>
                {employeePhoto && <span style={{ minWidth: 0, color: 'var(--text-muted)', fontSize: 12.5 }}>Selected file: <strong style={{ color: 'var(--text)' }}>{employeePhoto.name}</strong></span>}
              </div>
            </div>
          </section>}
          {f.entity === 'employees' && roleKey === 'hr manager' && <div className="form-helper-card" role="note" style={{ padding: 12, borderRadius: 9, background: 'var(--surface-2)', color: 'var(--text-muted)' }}>Register employment details only. Employee IDs are generated automatically. System roles, account identifiers and password resets are controlled by the System Administrator. New staff cannot sign in until IT provisions access.</div>}
          {f.entity === 'categories' && !f.id && f.preset === 'majorGroup' && <div className="form-helper-card" style={helperCardStyle}><span style={{ display: 'grid', placeItems: 'center', width: 24, height: 24, borderRadius: 6, background: 'rgba(37,99,235,.10)' }}><SmallFolderGraphic color="var(--accent)" /></span><div><strong>Major Group:</strong> the top level of the catalogue, such as Beverages, Food Supplies or Stationery.</div></div>}
          {f.entity === 'categories' && !f.id && f.preset === 'itemGroup' && <div className="form-helper-card" style={helperCardStyle}><span style={{ display: 'grid', placeItems: 'center', width: 24, height: 24, borderRadius: 6, background: 'rgba(37,99,235,.10)' }}><SmallFolderGraphic open color="var(--accent)" /></span><div><strong>Item Group:</strong> select the Major Group first, then name the group beneath it. Example: Beverages → Soft Drinks.</div></div>}
          {f.entity === 'categories' && (f.id || !f.preset) && <div className="form-helper-card" style={{ display: 'flex', alignItems: 'flex-start', gap: 9, padding: 12, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-2)', color: 'var(--text-muted)', fontSize: 12, lineHeight: 1.5 }}><Icon name="account_tree" size={18} color="var(--accent)" style={{ marginTop: 1 }} /><div>Catalogue hierarchy: <strong>Major Group → Item Group → Item</strong>.</div></div>}
          {f.entity === 'items' && !f.id && f.preset === 'item' && <div className="form-helper-card" style={helperCardStyle}><span style={{ display: 'grid', placeItems: 'center', width: 24, height: 24, borderRadius: 6, background: 'rgba(37,99,235,.10)' }}><SmallItemGraphic color="var(--accent)" /></span><div><strong>Item:</strong> choose its Major Group, then choose the Item Group inside that Major Group.</div></div>}
          {f.entity === 'itemUnits' && values.item && values.unit && Number(values.conversionFactor || 0) > 0 && <div className="form-helper-card" style={{ padding: 12, borderRadius: 8, background: 'var(--good-soft)', color: 'var(--good)', fontSize: 12, fontWeight: 750 }}>1 {String(values.unit)} = {Number(values.conversionFactor)} {String(app.data.items.find((item) => item.name === values.item)?.uom || 'base units')}</div>}
          {pageFields.map((fd) => {
            const isSelect = fd.type === 'select'
            const numeric = fd.type === 'number'
            let options = fd.opts === 'categoryParents'
              ? categoryParentOptions(getOptions(fd.opts, app.data), app.data.categories, editingCategoryName)
              : getOptions(fd.opts || '', app.data)
            if (fd.opts === 'branches' && f.entity === 'employees' && roleKey === 'hr manager') {
              const assigned = app.data.branches.find((branch) =>
                String(branch.id) === String(app.user.branchId)
              )
              options = assigned
                ? app.data.branches
                    .filter((branch) => assigned.hotelId
                      ? branch.hotelId === assigned.hotelId
                      : branch.id === assigned.id)
                    .map((branch) => String(branch.name))
                : []
            }
            if (fd.opts === 'branches' && f.entity === 'locations' && roleKey === 'cost controller') {
              const assigned = app.data.branches.find((branch) =>
                String(branch.id) === String(app.user.branchId)
              )
              options = assigned
                ? app.data.branches
                  .filter((branch) => assigned.hotelId
                    ? branch.hotelId === assigned.hotelId
                    : branch.id === assigned.id)
                  .map((branch) => String(branch.name))
                : []
            }
            if (fd.opts === 'categories' && values[fd.key] && !options.includes(String(values[fd.key]))) {
              options = [String(values[fd.key]), ...options]
            }
            if (fd.opts === 'itemGroups') {
              options = app.data.categories
                .filter((category) => String(category.parent) === String(values.majorGroup))
                .map((category) => String(category.name))
              if (values[fd.key] && !options.includes(String(values[fd.key]))) options = [String(values[fd.key]), ...options]
            }
            if (fd.opts === 'uoms' && f.entity === 'itemUnits' && values.item) {
              const article = app.data.items.find((item) => item.name === values.item)
              options = values.role === 'Base unit'
                ? options.filter((option) => option === article?.uom)
                : options.filter((option) => option !== article?.uom)
            }
            if (fd.opts === 'uoms' && f.entity === 'supplierItems' && values.article) {
              const article = app.data.items.find((item) => item.name === values.article)
              const configured = app.data.itemUnits
                .filter((entry) => entry.itemId === article?.id && entry.status === 'Active' && ['Purchase unit', 'Alternate unit'].includes(String(entry.role)))
                .map((entry) => String(entry.unit))
              options = Array.from(new Set([String(article?.uom || ''), ...configured].filter(Boolean)))
            }
            const identityLocked = false
            const fieldLocked = baseUnitLocked && fd.key === 'uom'
            const dependencyLocked = f.entity === 'items' && fd.opts === 'itemGroups' && !values.majorGroup
            const systemGenerated = (f.entity === 'items' && fd.key === 'sku') || (f.entity === 'categories' && fd.key === 'code')
            const storeBranchLocked = f.entity === 'locations' && Boolean(f.id) && roleKey === 'cost controller' && fd.key === 'branch'
            const selectLocked = fieldLocked || dependencyLocked || storeBranchLocked
            const quotationSearchField = f.entity === 'supplierItems' && ['supplier', 'article'].includes(fd.key)
            const searchableSelect = !selectLocked && (quotationSearchField || options.length > 6)
            return (
              <div key={fd.key}>
                <label><HelpLabel label={f.entity === 'categories' && f.preset === 'itemGroup' && fd.key === 'parent' ? 'Major group' : fd.label} style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 7 }} /></label>
                {identityLocked ? (
                  <div style={{ minHeight: 42, display: 'flex', alignItems: 'center', gap: 9, border: '1px solid var(--border)', background: 'var(--surface-2)', borderRadius: 10, padding: '0 12px', color: 'var(--text)', fontSize: 13.5 }}>
                    <Icon name={fd.key === 'department' ? 'account_tree' : fd.key === 'request_type' ? 'request_quote' : fd.key === 'store' ? 'warehouse' : 'person'} size={18} color="var(--text-faint)" />
                    <span style={{ flex: 1 }}>{fd.key === 'request_type' ? 'Department request' : fd.key === 'store' ? values.store || 'Assigned automatically' : values[fd.key] || 'Assigned automatically'}</span>
                    <span style={{ color: 'var(--text-faint)', fontSize: 12 }}>{fd.key === 'store' ? 'Active issuing store' : 'From your account'}</span>
                  </div>
                ) : isSelect ? (
                  <div style={{ position: 'relative', display: quotationSearchField ? 'grid' : 'block', gridTemplateColumns: quotationSearchField ? 'minmax(0,1fr) auto' : undefined, gap: quotationSearchField ? 8 : undefined }}>
                    {searchableSelect ? (
                      <>
                        <input ref={(element) => { searchInputRefs.current[fd.key] = element }} list={`form-options-${fd.key}`} value={String(values[fd.key] ?? '')}
                          onChange={(e) => setVal(fd.key, e.target.value, false)}
                          aria-label={`Search ${fd.label}`} placeholder={`Search ${fd.label.toLowerCase()}…`}
                          autoComplete="off"
                          style={{ width: '100%', height: 42, border: '1px solid var(--border)', background: 'var(--surface-2)', borderRadius: 10, padding: '0 12px', fontSize: 13.5, color: 'var(--text)' }} />
                        <datalist id={`form-options-${fd.key}`}>{options.map(opt => <option key={opt} value={opt} />)}</datalist>
                        {quotationSearchField && <button type="button" onClick={() => showSearchOptions(fd.key)} aria-label={`Open ${fd.label} search`} style={{ height: 42, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6, padding: '0 13px', border: '1px solid var(--border)', borderRadius: 10, background: 'var(--surface)', color: 'var(--accent)', cursor: 'pointer', font: 'inherit', fontSize: 12, fontWeight: 750 }}><Icon name="search" size={16} />Search</button>}
                      </>
                    ) : (
                      <select disabled={selectLocked} value={values[fd.key] ?? ''} onChange={(e) => setVal(fd.key, e.target.value, false)} style={{ width: '100%', height: 42, border: '1px solid var(--border)', background: selectLocked ? 'var(--surface-3)' : 'var(--surface-2)', borderRadius: 10, padding: '0 12px', fontSize: 13.5, color: 'var(--text)' }}>
                        <option value="">{dependencyLocked ? 'Select a Major Group first' : 'Select an option'}</option>
                        {options.map(opt => <option key={opt} value={opt}>{['categories', 'itemGroups'].includes(fd.opts || '') ? categoryOptionLabel(opt, app.data.categories) : optionLabel(opt)}</option>)}
                      </select>
                    )}
                    {selectLocked && <Icon name="lock" size={16} color="var(--text-faint)" style={{ position: 'absolute', right: 11, top: 13, pointerEvents: 'none' }} />}
                  </div>
                ) : fd.type === 'textarea' ? (
                  <textarea
                    value={values[fd.key] ?? ''}
                    onChange={(e) => setVal(fd.key, e.target.value, false)}
                    placeholder={fd.placeholder || fd.label}
                    style={{ width: '100%', minHeight: 92, border: '1px solid var(--border)', background: 'var(--surface-2)', borderRadius: 10, padding: '11px 12px', fontSize: 13.5, color: 'var(--text)', outline: 'none', resize: 'vertical' }}
                  />
                ) : (
                  <input
                    value={values[fd.key] ?? ''}
                    readOnly={systemGenerated}
                    aria-readonly={systemGenerated}
                    onChange={systemGenerated ? undefined : (e) => setVal(fd.key, e.target.value, numeric)}
                    type={fd.type === 'number' ? 'number' : fd.type === 'date' ? 'date' : fd.type === 'password' ? 'password' : 'text'}
                    placeholder={fd.placeholder || fd.label}
                    style={{ width: '100%', height: 42, border: '1px solid var(--border)', background: systemGenerated ? 'var(--surface-3)' : 'var(--surface-2)', borderRadius: 10, padding: '0 12px', fontSize: 13.5, color: systemGenerated ? 'var(--text-muted)' : 'var(--text)', outline: 'none', cursor: systemGenerated ? 'not-allowed' : 'text' }}
                  />
                )}
                {fieldLocked && (
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6, marginTop: 7, color: 'var(--text-faint)', fontSize: 12, lineHeight: 1.45 }}>
                    <Icon name="info" size={15} color="var(--text-faint)" style={{ marginTop: 1 }} />
                    <div>
                      <span>
                        Locked because this article already has conversions, stock, or transactions. Keep {String(editingRecord?.uom || 'the current unit')} as the base unit and add larger units under Article Unit Conversions.
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          app.closeForm()
                          app.navTo('uoms', 'Units & conversions')
                        }}
                        style={{ display: 'block', marginTop: 5, padding: 0, border: 0, background: 'transparent', color: 'var(--accent)', font: 'inherit', fontSize: 12, fontWeight: 650, cursor: 'pointer' }}
                      >
                        Open units & conversions
                      </button>
                    </div>
                  </div>
                )}
                {fd.hint && <div style={{ marginTop: 6, color: 'var(--text-faint)', fontSize: 12, lineHeight: 1.45 }}>{fd.hint}</div>}
              </div>
            )
          })}
        </div>

        <div className="form-footer" style={{ padding: '14px 22px', borderTop: '1px solid var(--border)', display: 'flex', justifyContent: 'flex-end', gap: 9 }}>
          <button type="button" onClick={app.closeForm} disabled={app.formSaving} className="hover-surface2" style={{ height: 40, padding: '0 15px', border: '1px solid var(--border)', cursor: app.formSaving ? 'wait' : 'pointer', background: 'var(--surface)', color: 'var(--text-muted)', borderRadius: 6, font: 'inherit', fontSize: 12.5, fontWeight: 550 }}>Cancel</button>
          {wizard && step > 0 && <button onClick={() => setStep((value) => value - 1)} className="hover-surface2" style={{ height: 40, padding: '0 15px', border: '1px solid var(--border)', cursor: 'pointer', background: 'var(--surface)', color: 'var(--text)', borderRadius: 6, font: 'inherit', fontSize: 12.5, fontWeight: 550 }}>Back</button>}
          {wizard && step < pageCount - 1
            ? <button onClick={() => setStep((value) => value + 1)} className="hover-accent" style={{ height: 40, padding: '0 17px', border: 0, cursor: 'pointer', background: 'var(--accent)', color: '#fff', borderRadius: 6, font: 'inherit', fontSize: 12.5, fontWeight: 600 }}>Continue</button>
            : <button type="button" onClick={submit} disabled={app.formSaving} className="hover-accent" style={{ height: 40, padding: '0 17px', border: 0, cursor: app.formSaving ? 'wait' : 'pointer', opacity: app.formSaving ? .65 : 1, background: 'var(--accent)', color: '#fff', borderRadius: 6, font: 'inherit', fontSize: 12.5, fontWeight: 600 }}>{app.formSaving ? 'Saving…' : f.entity === 'storeRequisitions' && !f.id ? 'Save & add items' : 'Save'}</button>}
        </div>
      </div>
    </>
  )
}
