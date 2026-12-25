import { itemStatus, type EntityKey, type Line, type Row } from './data'
import { isTransportFailure, supplierQuotationMatches } from '../features/shared/mutationRecovery'
import { ApiHttpError, explainApiFailure, explainReadFailure, explainValidation } from '../features/shared/httpError'
import { resolveBackendResourcePath } from '../features/shared/backendResources'
import { AsyncReadFlight } from '../features/shared/refreshCoordinator'
import { shouldRequestSnapshotResource, type SnapshotResourceStatus, type SnapshotIdentity } from '../features/shared/snapshotReadPlan'

type ApiRecord = Record<string, unknown>
type ApiListResult = { rows: ApiRecord[]; error: string | null; status?: number }

export type ApiStatus = 'idle' | 'loading' | 'live' | 'offline'

export interface BackendDataResult {
  data: Partial<Record<EntityKey, Row[]>>
  warnings: string[]
  availability: Record<string,SnapshotResourceStatus>
}

const endpoints = {
  categories: 'categories',
  units: 'units',
  unitPrices: 'item-unit-prices',
  items: 'items',
  stores: 'stores',
  balances: 'inventory-balances',
  prices: 'supplier-item-prices',
  vendors: 'vendors',
  // Transaction history is loaded on demand, not during global startup.
  batches: 'inventory-batches',
  reorderRules: 'reorder-rules',
  storeRequisitions: 'store-requisitions',
  storeReqItems: 'store-requisition-items',
  stockIssues: 'stock-issues',
  stockIssueItems: 'stock-issue-items',
  storeReturns: 'store-returns',
  requisitions: 'requisitions',
  reqItems: 'requisition-items',
  approvals: 'approvals',
  orders: 'purchase-orders',
  orderItems: 'purchase-order-items',
  grns: 'grns',
  inspections: 'goods-inspections',
  supplierReturns: 'supplier-returns',
  departments: 'departments',
  employees: 'employees',
  branches: 'branches',
} as const

const entityEndpoints: Partial<Record<EntityKey, string>> = {
  categories: 'categories',
  uoms: 'units',
  itemUnits: 'item-unit-prices',
  items: 'items',
  locations: 'stores',
  suppliers: 'vendors',
  supplierItems: 'supplier-item-prices',
  requisitions: 'requisitions',
  reorderRules: 'reorder-rules',
  storeRequisitions: 'store-requisitions',
  departments: 'departments',
  employees: 'employees',
}

function apiRoot(): string {
  // Next.js proxies relative API requests to Django via BACKEND_ORIGIN.
  // Keep authentication on the same origin; do not ship a backend secret.
  return (process.env.NEXT_PUBLIC_API_BASE_URL || '/api/v1').replace(/\/+$/, '')
}

// ---- Auth (DRF token) ----------------------------------------------------

import type {IndustryModule} from './industryModules'

export interface AuthUser {
  tenant_id?: string
  industry_modules?: IndustryModule[]|null
  deployment_profile?: 'hospitality' | 'retail_preview' | 'combined'
  id: string
  user_id?: string
  employee_id?: string
  employee_code?: string
  name: string
  role: string
  username: string
  branch_id?: string
  branch_name?: string
  department_id?: string
  department_name?: string
  designation?: string
  photo_url?: string
  is_staff?: boolean
  is_superuser?: boolean
  permissions?: string[]
}

export interface HotelRecord {
  id: string
  name: string
  legal_name: string
  business_type: 'single' | 'group'
  registration_number: string
  tax_identification_number: string
  email: string
  phone: string
  alternate_phone: string
  website: string
  logo: string | null
  address: string
  city: string
  country: string
  currency: string
  timezone: string
  brand_primary_color: string
  brand_secondary_color: string
  brand_accent_color: string
  use_logo_theme: boolean
  is_active: boolean
  branch_count: number
  created_at: string
  updated_at: string
  created_by: string | null
}

export interface NotificationRecord {
  priority?: 'normal' | 'warning' | 'critical'
  category?: string
  id: string
  employee: string
  title: string
  message: string
  is_read: boolean
  created_at: string
  updated_at: string
}

export interface AccountRecord {
  id: string
  username: string
  email: string
  first_name: string
  last_name: string
  employee_code: string
  phone: string
  account_type: 'employee' | 'system'
  linked_employee: { id: string; name: string; department: string; property?: string; is_active?: boolean; photo_url?: string } | null
  password_configured?: boolean
  must_change_password?: boolean
  temporary_password_expires_at?: string | null
  is_superuser?: boolean
  is_active: boolean
  is_staff: boolean
  date_joined: string
  last_login: string | null
  role_name: string
}

export interface RoleRecord {
  id: string
  name: string
  permission_ids: number[]
  user_count: number
  system_role?: boolean
}

export interface PermissionRecord {
  id: number
  name: string
  codename: string
  app_label: string
  model: string
}

export type HotelInput = Omit<
  HotelRecord,
  'id' | 'logo' | 'branch_count' | 'created_at' | 'updated_at' | 'created_by'
>

export const TOKEN_KEY = 'hms_token'
const USER_KEY = 'hms_user'
const inFlightMutations = new Map<string, Promise<unknown>>()
const identityReads = new AsyncReadFlight<AuthUser>()
let sessionGeneration = 0
export function getSessionGeneration(){return sessionGeneration}
export function captureSessionGuard(){
  const token=getToken(),generation=sessionGeneration
  return ()=>Boolean(token)&&token===getToken()&&generation===sessionGeneration
}
const API_TIMEOUT_MS = 20_000

async function fetchWithTimeout(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const controller = new AbortController()
  const method=(init.method || 'GET').toUpperCase()
  const mutation=!['GET','HEAD','OPTIONS'].includes(method)
  const timeout = window.setTimeout(() => controller.abort(), API_TIMEOUT_MS)
  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new Error(mutation?'The server did not confirm this operation. Check the original document or reference before retrying.':'The server took too long to respond. Refresh when the connection is stable.')
    }
    if(error instanceof TypeError)throw new Error(mutation?'Connection interrupted. The operation outcome is unknown; verify the original record before retrying.':'Connection unavailable. Check the network and refresh.')
    throw error
  } finally {
    window.clearTimeout(timeout)
  }
}

function singleFlightMutation<T>(key: string, operation: () => Promise<T>): Promise<T> {
  // A remembered credential can be replaced by another tab without incrementing
  // this tab's generation. Never join that tab's old in-flight operation.
  key=JSON.stringify([sessionGeneration,getToken(),key])
  const existing = inFlightMutations.get(key)
  if (existing) return existing as Promise<T>

  let request: Promise<T>
  request = operation().finally(() => {
    if (inFlightMutations.get(key) === request) inFlightMutations.delete(key)
  })
  inFlightMutations.set(key, request)
  return request
}

function readAuthValue(key: string): string | null {
  try {
    return sessionStorage.getItem(key) || localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeAuthValue(key: string, value: string | null, remember = true): void {
  try {
    localStorage.removeItem(key)
    sessionStorage.removeItem(key)
    if (value) {
      const storage = remember ? localStorage : sessionStorage
      storage.setItem(key, value)
    }
  } catch {
    /* storage unavailable */
  }
}

export function getToken(): string | null {
  return readAuthValue(TOKEN_KEY)
}

function setToken(value: string | null, remember = true): void {
  sessionGeneration += 1
  identityReads.clear()
  writeAuthValue(TOKEN_KEY, value, remember)
}

export function getStoredUser(): AuthUser | null {
  try {
    const raw = readAuthValue(USER_KEY)
    return raw ? (JSON.parse(raw) as AuthUser) : null
  } catch {
    return null
  }
}

function setStoredUser(user: AuthUser | null, remember = true): void {
  writeAuthValue(USER_KEY, user ? JSON.stringify(user) : null, remember)
}

function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { Authorization: `Token ${token}` } : {}
}

export async function importSupplierCatalogue(file: File): Promise<{ created: number; updated: number; total: number }> {
  const body = new FormData()
  body.append('file', file)
  const response = await fetchWithTimeout(`${apiRoot()}/supplier-item-prices/import/`, {
    method: 'POST', headers: { Accept: 'application/json', ...authHeaders() }, body,
  })
  const result = await response.json().catch(() => ({})) as Record<string, any>
  if (!response.ok) {
    throw apiFailure(response, result, 'The supplier catalogue could not be imported. Check the file and try again.')
  }
  return result as { created: number; updated: number; total: number }
}

export async function importItems(file: File): Promise<{ created: number; updated: number; total: number }> {
  const body = new FormData()
  body.append('file', file)
  const response = await fetchWithTimeout(`${apiRoot()}/items/import/`, {
    method: 'POST', headers: { Accept: 'application/json', ...authHeaders() }, body,
  })
  const result = await response.json().catch(() => ({})) as Record<string, any>
  if (!response.ok) {
    throw apiFailure(response, result, 'The item file could not be imported. Check the file and try again.')
  }
  return result as { created: number; updated: number; total: number }
}

export async function fetchSupplierPriceHistory(id: string): Promise<Record<string, any>[]> {
  const response = await fetchWithTimeout(`${apiRoot()}/supplier-item-prices/${id}/history/`, {
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) throw apiFailure(response, null, 'Price history could not be loaded.', false)
  return await response.json() as Record<string, any>[]
}

export async function downloadControlledPurchaseOrder(id: string): Promise<{ classification: string; printNumber: string }> {
  const response = await fetchWithTimeout(`${apiRoot()}/purchase-orders/${id}/controlled-document/`, {
    method: 'POST',
    // The endpoint can return either the PDF or a JSON validation error.
    // */* lets DRF negotiate the request before the action returns its binary response.
    headers: { Accept: '*/*', ...authHeaders() },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as Record<string, unknown>
    throw apiFailure(response, body, 'The controlled LPO could not be generated. Check the order and try again.')
  }
  const blob = await response.blob()
  const disposition = response.headers.get('Content-Disposition') || ''
  const filenameMatch = disposition.match(/filename\*?=(?:UTF-8''|\")?([^";]+)/i)
  const filename = filenameMatch ? decodeURIComponent(filenameMatch[1].replace(/"/g, '')) : `LPO-${id}.pdf`
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(link.href)
  return {
    classification: response.headers.get('X-LPO-Print-Classification') || 'COPY',
    printNumber: response.headers.get('X-LPO-Print-Number') || '',
  }
}

export async function fetchPurchaseOrderPreview(id: string): Promise<string> {
  const response = await fetchWithTimeout(`${apiRoot()}/purchase-orders/${id}/preview-document/`, {
    headers: { Accept: 'application/pdf', ...authHeaders() },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as Record<string, unknown>
    throw apiFailure(response, body, 'The LPO preview could not be opened.', false)
  }
  return URL.createObjectURL(await response.blob())
}

async function registerServerSession(token: string, remember: boolean): Promise<void> {
  const response = await fetch('/api/session', {
    method: 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ token, remember }),
  })
  if (!response.ok) {
    throw new Error('The server could not establish a secure session. Sign in again when the connection is stable.')
  }
}

export async function passwordRecovery(action: 'request' | 'confirm', body: Record<string,string>): Promise<void> {
  const response = await fetch(`${apiRoot()}/auth/password-reset/${action}/`, {
    method: 'POST', headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.ok) {
    const result = await response.json().catch(() => ({}))
    if (response.status === 429) throw new Error('Too many attempts. Please try again later.')
    if (response.status >= 500 || action === 'request' && response.status !== 400) throw new Error('Unable to process your request at the moment. Please try again later.')
    if (action === 'request') throw new Error('Enter a valid email address and try again.')
    throw new Error(explainValidation(result, 'Password recovery could not be completed. Please try again.'))
  }
}

export class PasswordSetupRequired extends Error {
  constructor(){super('Choose your own password before signing in.');this.name='PasswordSetupRequired'}
}
export async function completePasswordSetup(username:string,password:string,newPassword:string,confirmation:string):Promise<void>{
  const response=await fetch(`${apiRoot()}/auth/login/`,{
    method:'POST',headers:{Accept:'application/json','Content-Type':'application/json'},
    body:JSON.stringify({username,password,new_password:newPassword,confirmation}),
    cache:'no-store',
  })
  const body=await response.json().catch(()=>({}))
  if(!response.ok)throw new Error(response.status >= 500 ? 'Password setup could not be confirmed. Sign in again to check before retrying.' : explainValidation(body, 'Password setup could not be completed.'))
  if(body.token)throw new Error('Unexpected login response. Please contact the administrator.')
}
export async function login(username: string, password: string, remember = true): Promise<AuthUser> {
  const response = await fetch(`${apiRoot()}/auth/login/`, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })

  if (!response.ok) {
    let detail = response.status >= 500 ? 'Sign-in is temporarily unavailable. Try again when the service recovers.' : response.status === 429 ? 'Too many attempts. Wait a moment before signing in again.' : 'Sign-in failed. Check your credentials and try again.'
    try {
      const body = await response.json()
      if (response.status===409 && body?.code==='password_setup_required') throw new PasswordSetupRequired()
      if (response.status < 500 && response.status !== 429) detail = explainValidation(body, detail)
    } catch (error) {
      if(error instanceof PasswordSetupRequired)throw error
      /* non-JSON error body */
    }
    throw new Error(detail)
  }

  const body = (await response.json()) as { token: string; user: AuthUser }
  await registerServerSession(body.token, remember)
  setToken(body.token, remember)
  setStoredUser(body.user, remember)
  return body.user
}

export type ManagerWorkspace = {
  sector: 'hospitality' | 'retail'
  branch_id: string
  branch_name: string
  active: boolean
}

export async function fetchManagerWorkspaces(): Promise<ManagerWorkspace[]> {
  const guard = captureSessionGuard()
  const response = await fetchWithTimeout(`${apiRoot()}/auth/workspaces/`, {
    headers: { Accept: 'application/json', ...authHeaders() }, cache: 'no-store',
  })
  if (!response.ok || !guard()) throw new Error('Workspace access could not be verified.')
  const body = await response.json() as { workspaces: ManagerWorkspace[] }
  if (!guard()) throw new Error('Session changed.')
  return Array.isArray(body.workspaces) ? body.workspaces : []
}

export async function switchManagerWorkspace(sector: ManagerWorkspace['sector']): Promise<AuthUser> {
  const guard = captureSessionGuard()
  return singleFlightMutation('manager-workspace-switch', async () => {
    const response = await fetchWithTimeout(`${apiRoot()}/auth/workspaces/`, {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ sector }), cache: 'no-store',
    })
    const body = await response.json().catch(() => ({}))
    if (!guard()) throw new Error('Session changed. Refresh before continuing.')
    if (!response.ok) throw apiFailure(response, body, 'Workspace switch failed. Please refresh and retry.')
    if (typeof body.token !== 'string' || !body.user?.id) throw new Error('Workspace switch could not be confirmed. Sign in again.')
    let remember = true
    try { remember = Boolean(localStorage.getItem(TOKEN_KEY)) } catch { /* storage unavailable */ }
    // The backend has already invalidated the prior token. Install the new
    // scoped credential before reloading; do not retain the old snapshot.
    setStoredUser(body.user, remember)
    setToken(body.token, remember)
    try {
      await registerServerSession(body.token, remember)
    } catch {
      // The new credential is valid; a subsequent authenticated identity read
      // can re-register the server session after a temporary gateway failure.
    }
    if (getToken() !== body.token) throw new Error('Session changed. Refresh before continuing.')
    return body.user as AuthUser
  })
}

export function fetchCurrentUser(): Promise<AuthUser> {
  const token=getToken(),generation=sessionGeneration
  if(!token)return Promise.reject(new ApiHttpError('Your session has expired. Sign in again to continue.',401))
  return identityReads.run(`${generation}:${token}`,()=>readCurrentIdentity(token,generation))
}

async function readCurrentIdentity(token:string,generation:number): Promise<AuthUser> {
  const response = await fetchWithTimeout(`${apiRoot()}/auth/me/`, {
    headers: { Accept: 'application/json', Authorization: `Token ${token}` },
    cache:'no-store',
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* non-JSON response */ }
    throw apiFailure(response, body, 'Your session could not be verified. Refresh before continuing.', false)
  }
  const user = await response.json() as AuthUser
  if(generation!==sessionGeneration||token!==getToken())throw new Error('Session changed during verification.')
  let remember = true
  try { remember = Boolean(localStorage.getItem(TOKEN_KEY)) } catch { /* storage unavailable */ }
  setStoredUser(user, remember)
  if(generation===sessionGeneration&&token===getToken()) {
    try { await registerServerSession(token, remember) } catch { /* existing client session remains valid */ }
  }
  if(generation!==sessionGeneration||token!==getToken())throw new Error('Session changed during verification.')
  return user
}

export async function logout(): Promise<void> {
  const headers = { Accept: 'application/json', ...authHeaders() }
  // End the browser session immediately even if the network request is slow.
  setToken(null)
  setStoredUser(null)
  try {
    await fetchWithTimeout(`${apiRoot()}/auth/logout/`, {
      method: 'POST',
      headers,
    })
  } catch {
    /* best-effort server-side invalidation */
  } finally {
    try {
      await fetchWithTimeout('/api/session', { method: 'DELETE', credentials: 'same-origin' })
    } catch { /* cookie expires and Django token is revoked */ }
  }
}

// --------------------------------------------------------------------------

function endpointUrl(path: string): string {
  if (/^https?:\/\//.test(path) || path.startsWith('/api/')) return path

  const [base, query] = path.split('?')
  const cleanPath = base.replace(/^\/+|\/+$/g, '')
  const url = `${apiRoot()}/${resolveBackendResourcePath(cleanPath)}/`
  return query ? `${url}?${query}` : url
}

function nextUrl(next: unknown): string | null {
  if (typeof next !== 'string' || !next) return null
  if (!apiRoot().startsWith('/') || !/^https?:\/\//.test(next)) return next
  const parsed = new URL(next)
  return `${parsed.pathname}${parsed.search}`
}

export function errorMessage(error: unknown): string {
  if (error instanceof TypeError && /failed to fetch|networkerror|network request failed/i.test(error.message)) {
    return 'Connection interrupted. If you were saving, verify the original record before retrying.'
  }
  return explainValidation(error instanceof Error ? error.message : error, 'Something went wrong. Refresh the record or contact your administrator.')
}

async function readList(path: string): Promise<ApiRecord[]> {
  const current=captureSessionGuard()
  const headers={Accept:'application/json',...authHeaders()}
  const rows: ApiRecord[] = []
  let url: string | null = endpointUrl(path)
  let pages = 0

  while (url && pages < 20) {
    pages += 1
    if(!current())throw new Error('Session changed during record retrieval.')
    const response = await fetchWithTimeout(url, { headers })
    if(!current())throw new Error('Session changed during record retrieval.')
    if (!response.ok) {
      // Correlate production failures with Django/Vercel logs without exposing
      // error tracebacks, credentials or database details to the browser.
      const requestId = response.headers.get('X-Request-ID')
      const detail = explainReadFailure(path, response.status)
      throw new ApiHttpError(requestId && /^[a-zA-Z0-9_-]{1,120}$/.test(requestId) && response.status >= 500
        ? `${detail} Support reference: ${requestId}.`
        : detail, response.status)
    }

    const body = await response.json()
    if(!current())throw new Error('Session changed during record retrieval.')
    if (Array.isArray(body)) return body as ApiRecord[]

    if (Array.isArray(body.results)) rows.push(...(body.results as ApiRecord[]))
    else if (body && typeof body === 'object') rows.push(body as ApiRecord)
    url = nextUrl((body as ApiRecord).next)
  }

  // Never silently report a partial inventory, supplier or finance dataset.
  if (url) throw new Error('The results exceed the safe pagination limit (20 pages). Narrow the search or contact your administrator.')
  return rows
}

export async function fetchNotifications(): Promise<NotificationRecord[]> {
  return (await readList('notifications?ordering=is_read,-created_at')) as unknown as NotificationRecord[]
}

async function postNotificationAction(path: string): Promise<Response> {
  const response = await fetchWithTimeout(endpointUrl(path), {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) {
    throw apiFailure(response, await response.json().catch(() => null), 'The notification could not be updated.')
  }
  return response
}

export async function markNotificationRead(id: string): Promise<NotificationRecord> {
  const response = await postNotificationAction(`notifications/${id}/mark-read`)
  return response.json() as Promise<NotificationRecord>
}

export async function markAllNotificationsRead(): Promise<number> {
  const response = await postNotificationAction('notifications/mark-all-read')
  const body = (await response.json()) as { updated?: number }
  return Number(body.updated || 0)
}

export interface ProvisioningOptions {
  property:string
  property_id:string
  outlets:{id:string;name:string}[]
  assigned_outlet_ids:string[]
  primary_outlet_id:string
  outlet_roles:string[]
  assignable_roles:string[]
}
export async function fetchProvisioningOptions(id:string):Promise<ProvisioningOptions>{
  const response=await fetch(endpointUrl('users/'+encodeURIComponent(id)+'/provisioning-options'),{headers:{Accept:'application/json',...authHeaders()},cache:'no-store'})
  if(!response.ok)throw apiFailure(response, await response.json().catch(()=>null), 'Unable to load outlet assignments.', false)
  return response.json() as Promise<ProvisioningOptions>
}
export async function fetchAccounts(): Promise<AccountRecord[]> {
  return (await readList('users?ordering=username')) as unknown as AccountRecord[]
}

export async function fetchRoles(): Promise<RoleRecord[]> {
  return (await readList('roles?ordering=name')) as unknown as RoleRecord[]
}

export async function fetchPermissions(): Promise<PermissionRecord[]> {
  return (await readList('permissions')) as unknown as PermissionRecord[]
}

async function saveAccessRecord<T>(path: string, id: string | null, values: Record<string, unknown>): Promise<T> {
  const method = id ? 'PATCH' : 'POST'
  const target = id ? `${path}/${id}` : path
  const body = JSON.stringify(values)
  return singleFlightMutation(`${method}:${endpointUrl(target)}:${body}`, async () => {
    const response = await fetchWithTimeout(endpointUrl(target), {
      method,
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', ...authHeaders() },
      body,
    })
    if (!response.ok) {
      let errorBody: unknown = null
      try { errorBody = await response.json() } catch { /* non-JSON response */ }
      throw apiFailure(response, errorBody, 'The access record could not be saved. Review its fields and try again.')
    }
    return response.json() as Promise<T>
  })
}

export function saveAccount(id: string | null, values: Record<string, unknown>): Promise<AccountRecord> {
  return saveAccessRecord<AccountRecord>('users', id, values)
}

export function saveRole(id: string | null, values: Record<string, unknown>): Promise<RoleRecord> {
  return saveAccessRecord<RoleRecord>('roles', id, values)
}

function apiFailure(response: Response, body: unknown, fallback: string, mutation = true): ApiHttpError {
  return new ApiHttpError(explainApiFailure(body, response.status, fallback, {
    mutation, requestId: response.headers.get('X-Request-ID'),
  }), response.status)
}

export async function fetchHotels(): Promise<HotelRecord[]> {
  return (await readList('hotels')) as unknown as HotelRecord[]
}

export async function saveHotel(id: string | null, values: HotelInput, logo?: File | null): Promise<HotelRecord> {
  const form = new FormData()
  Object.entries(values).forEach(([key, value]) => {
    form.append(key, typeof value === 'boolean' ? String(value) : value)
  })
  if (logo) form.append('logo', logo)

  const method = id ? 'PATCH' : 'POST'
  const target = id ? `hotels/${id}` : 'hotels'
  const logoKey = logo ? `${logo.name}:${logo.size}:${logo.lastModified}` : ''
  const mutationKey = `${method}:${endpointUrl(target)}:${JSON.stringify(values)}:${logoKey}`
  return singleFlightMutation(mutationKey, async () => {
    const response = await fetchWithTimeout(endpointUrl(target), {
      method,
      headers: { Accept: 'application/json', ...authHeaders() },
      body: form,
    })

    if (!response.ok) {
      let body: unknown = null
      try {
        body = await response.json()
      } catch {
        /* non-JSON error body */
      }
      throw apiFailure(response, body, 'The property details could not be saved. Review the form and try again.')
    }

    return response.json() as Promise<HotelRecord>
  })
}

async function safeRead(path: string): Promise<ApiListResult> {
  try {
    return { rows: await readList(path), error: null }
  } catch (error) {
    return { rows: [], error: errorMessage(error), status: error instanceof ApiHttpError ? error.status : undefined }
  }
}

function text(value: unknown, fallback = ''): string {
  if (value === null || value === undefined || value === '') return fallback
  return String(value)
}

function num(value: unknown, fallback = 0): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function bool(value: unknown): boolean {
  return value === true || value === 'true' || value === 1 || value === '1'
}

function idOf(record: ApiRecord | undefined): string {
  return text(record?.id)
}

function shortId(value: unknown): string {
  const raw = text(value)
  return raw ? raw.slice(0, 8).toUpperCase() : ''
}

function dateOnly(value: unknown): string {
  return text(value).slice(0, 10)
}

function toBackendBusinessType(value: unknown): string {
  const raw = text(value).toLowerCase()
  if (raw === 'consumable_expense' || raw.includes('consumable') || raw.includes('operating expense')) {
    return 'consumable_expense'
  }
  if (raw.includes('resale') || raw.includes('revenue')) return 'resale_revenue'
  if (raw.includes('asset')) return 'fixed_asset'
  if (raw.includes('service')) return 'service'
  return 'consumable_expense'
}

function fromBackendBusinessType(value: unknown): string {
  const raw = text(value, 'consumable_expense')
  if (raw === 'resale_revenue') return 'Resale / Revenue Item'
  if (raw === 'fixed_asset') return 'Fixed Asset'
  if (raw === 'service') return 'Service'
  return 'Consumable / Operating Expense'
}

function titleCaseStatus(value: unknown): string {
  const raw = text(value, 'active').replace(/_/g, ' ')
  return raw.replace(/\w\S*/g, (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
}

function requisitionStatus(value: unknown): string {
  const raw = text(value).toLowerCase()
  if (['submitted', 'hod_approved', 'procurement_approved', 'finance_approved', 'director_approved'].includes(raw)) {
    return 'Pending'
  }
  return titleCaseStatus(raw)
}

function purchaseOrderStatus(value: unknown): string {
  const raw = text(value).toLowerCase()
  if (raw === 'issued') return 'Awaiting GRN'
  if (raw === 'partially_received') return 'In transit'
  if (raw === 'received') return 'Completed'
  return titleCaseStatus(raw)
}

function activeStatus(value: unknown): string {
  return bool(value) ? 'Active' : 'Inactive'
}

function mapById(rows: ApiRecord[], nameKey = 'name'): Map<string, string> {
  const out = new Map<string, string>()
  rows.forEach((row) => out.set(idOf(row), text(row[nameKey], idOf(row))))
  return out
}

function groupBy(rows: ApiRecord[], field: string): Map<string, ApiRecord[]> {
  const out = new Map<string, ApiRecord[]>()
  rows.forEach((row) => {
    const key = text(row[field])
    if (!key) return
    const group=out.get(key)
    if(group)group.push(row)
    else out.set(key,[row])
  })
  return out
}

function firstBy(rows: ApiRecord[], field: string): Map<string, ApiRecord> {
  const out = new Map<string, ApiRecord>()
  rows.forEach((row) => {
    const key = text(row[field])
    if (key && !out.has(key)) out.set(key, row)
  })
  return out
}

function countBy(rows: ApiRecord[], field: string): Map<string, number> {
  const out = new Map<string, number>()
  rows.forEach((row) => {
    const key = text(row[field])
    if (key) out.set(key, (out.get(key) || 0) + 1)
  })
  return out
}

function expiryStatus(expiryDate: unknown, depleted: unknown): string {
  if (bool(depleted)) return 'Depleted'
  const raw = text(expiryDate)
  if (!raw) return 'Fresh'
  const expiry = new Date(raw).getTime()
  const ninetyDays = 90 * 24 * 60 * 60 * 1000
  if (Number.isFinite(expiry) && expiry - Date.now() <= ninetyDays) return 'Expiring'
  return 'Fresh'
}

function itemLines(rows: ApiRecord[], itemNames: Map<string, string>, itemUnits: Map<string, string>, priceByItem: Map<string, number>): Line[] {
  return rows.map((row) => {
    const itemId = text(row.item)
    const qty = num(row.quantity ?? row.quantity_received ?? row.quantity_requested)
    const unitCost = num(row.unit_cost, priceByItem.get(itemId) || 0)
    return {
      item: itemNames.get(itemId) || shortId(itemId),
      qty,
      uom: itemUnits.get(itemId) || '',
      unitCost,
    }
  })
}

export function findDataId(data: Record<EntityKey, Row[]>, entity: EntityKey, value: unknown): string {
  const display = text(value).trim()
  // A blank optional parent is meaningful: it denotes a root Major Group.
  // Never allow an absent field (such as category.abbr) to match a blank
  // lookup and silently resolve to the first unrelated Item Group.
  if (!display) return ''
  const row = (data[entity] || []).find((candidate) =>
    [candidate.id, candidate.name, candidate.abbr, candidate.code].some(
      (key) => key !== null && key !== undefined && text(key).trim() === display,
    )
  )
  return text(row?.id)
}

export function toBackendPayload(entity: EntityKey, values: Row, data: Record<EntityKey, Row[]>): Row {
  if (entity === 'categories') {
    const selectedParent = text(values.parent).trim()
    const parentId = selectedParent ? findDataId(data, 'categories', selectedParent) : ''
    if (selectedParent && !parentId) {
      throw new Error('Select an existing Major Group; the chosen parent is not in the catalogue.')
    }
    const parentRecord = (data.categories || []).find((category) => text(category.id) === parentId)
    if (parentRecord?.parentId) {
      throw new Error('Choose a Major Group, not an Item Group, as the parent.')
    }
    return {
      name: text(values.name),
      code: text(values.code),
      parent: parentId || null,
      description: text(values.description),
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'uoms') {
    // No status control exists on this editor. Let create use the backend
    // default and never reactivate an inactive unit through an ordinary edit.
    return {
      name: text(values.name),
      abbreviation: text(values.abbr),
    }
  }

  if (entity === 'itemUnits') {
    const itemId = findDataId(data, 'items', values.item)
    const unitId = findDataId(data, 'uoms', values.unit)
    if (!itemId) throw new Error('Choose the Article this conversion belongs to.')
    if (!unitId) throw new Error('Choose the purchase, issue, or alternate unit.')
    const roles: Record<string, string> = {
      'Purchase unit': 'purchase',
      'Issue unit': 'issue',
      'Alternate unit': 'alternate',
      'Base unit': 'base',
    }
    return {
      item: itemId,
      unit: unitId,
      role: roles[text(values.role)] || 'alternate',
      conversion_factor: num(values.conversionFactor),
      selling_price: num(values.sellingPrice),
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'locations') {
    const branchId = findDataId(data, 'branches', values.branch)
    if (!branchId) throw new Error('Choose a backend branch before saving this store location.')
    return {
      name: text(values.name),
      branch: branchId,
      address: text(values.address),
      is_default: text(values.isDefault, 'No') === 'Yes',
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'suppliers') {
    return {
      name: text(values.name),
      phone: text(values.phone),
      contact_person: text(values.contact),
      email: text(values.email),
      address: text(values.address),
      tin_number: text(values.tinNumber),
      registration_number: text(values.registrationNumber).trim() || null,
      payment_terms: text(values.paymentTerms),
      is_active: text(values.status, 'Active') === 'Active',
    }
  }

  if (entity === 'departments') {
    return {
      name: text(values.name),
      description: text(values.description),
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'employees') {
    if(values.personalOnly)return {first_name:text(values.firstName),last_name:text(values.lastName),user_phone:text(values.contact),gender:text(values.gender),contact:text(values.contact),address:text(values.address)}
    const departmentId = text(values.registrationDepartmentId) || findDataId(data, 'departments', values.department)
    const branchId = text(values.registrationPropertyId) || findDataId(data, 'branches', values.branch)
    if (!departmentId) throw new Error('Choose a backend department before registering this employee.')
    const payload: Row = {
      first_name: text(values.firstName),
      last_name: text(values.lastName),
      ...(values.email !== undefined ? {email: text(values.email)} : {}),
      user_phone: text(values.contact),
      department: departmentId,
      branch: branchId || null,
      designation: text(values.designation),
      ...(values.registrationDesignationId !== undefined ? {designation_record:text(values.registrationDesignationId)||null} : {}),
      ...(values.requestedAccessRole ? {access_request_role:text(values.requestedAccessRole),access_request_reason:text(values.requestedAccessReason)} : {}),
      ...(values.registrationKey ? {registration_key:text(values.registrationKey)} : {}),
      gender: text(values.gender),
      contact: text(values.contact),
      address: text(values.address),
      date_joined: text(values.dateJoined) || null,
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
    return payload
  }

  if (entity === 'supplierItems') {
    const supplierId = findDataId(data, 'suppliers', values.supplier)
    const itemId = findDataId(data, 'items', values.article)
    const unitId = findDataId(data, 'uoms', values.unit)
    if (!supplierId) throw new Error('Choose a supplier before attaching an article.')
    if (!itemId) throw new Error('Choose an article for this supplier.')
    return {
      supplier: supplierId,
      item: itemId,
      unit: unitId || null,
      supplier_sku: text(values.supplierSku),
      unit_price: num(values.price),
      currency: text(values.currency, 'UGX').toUpperCase(),
      effective_from: text(values.effectiveFrom) || new Date().toISOString().slice(0, 10),
      minimum_order_quantity: num(values.minimumOrder) || 1,
      lead_time_days: num(values.leadTime),
      last_quoted_at: text(values.lastQuoted) || null,
      quotation_reference: text(values.quotationReference),
      quotation_valid_until: text(values.quotationValidUntil) || null,
      is_preferred: false,
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'requisitions') {
    const payload: Row = {
      request_type: 'department',
      procurement_source: text(values.procurement_source, 'manual'),
      reason: text(values.reason, 'Purchase request'),
      expected_date: text(values.expected_date) || null,
      control_notes: text(values.control_notes),
    }
    const currency = text(values.currency)
    if (currency) payload.currency = currency.toUpperCase()
    return payload
  }

  if (entity === 'items') {
    const categoryId = findDataId(data, 'categories', values.category)
    if (!categoryId) throw new Error('Choose an Item Group before saving this item.')

    const unitId = findDataId(data, 'uoms', values.uom)
    return {
      category: categoryId,
      name: text(values.name),
      unit: text(values.uom),
      base_unit: unitId || null,
      reorder_level: num(values.reorder),
      vat_applicable: text(values.taxTreatment) === 'VAT applicable (18%)',
      batch_tracking: text(values.batchTracking, 'No') === 'Yes',
      expiry_tracking: text(values.expiryTracking, 'No') === 'Yes',
      requires_delivery_temperature: text(values.requiresDeliveryTemperature, 'No') === 'Yes',
      // This editor has no status control. Omit is_active so a PATCH
      // preserves the existing state while a POST uses the model default.
      business_type: toBackendBusinessType(values.businessType),
    }
  }

  if (entity === 'reorderRules') {
    const itemId = findDataId(data, 'items', values.item)
    if (!itemId) throw new Error('Choose an item before saving this reorder rule.')
    const storeId = findDataId(data, 'locations', values.store)
    const supplierId = findDataId(data, 'suppliers', values.supplier)
    return {
      item: itemId,
      store: storeId || null,
      minimum_level: num(values.minimum),
      reorder_quantity: num(values.reorderQty),
      preferred_supplier: supplierId || null,
      is_active: text(values.status, 'Active') !== 'Inactive',
    }
  }

  if (entity === 'storeRequisitions') {
    const departmentId = findDataId(data, 'departments', values.department)
    const storeId = findDataId(data, 'locations', values.store)
    const requesterId = findDataId(data, 'employees', values.requester)
    const payload: Row = {
      required_date: text(values.required_date) || null,
      purpose: text(values.purpose, 'Department stock request'),
    }
    // Only privileged users submit identity fields. For ordinary employees the
    // API derives requester, department, branch and issuing store from the
    // authenticated employee profile.
    if (departmentId) payload.department = departmentId
    if (requesterId) payload.requested_by = requesterId
    if (storeId) payload.store = storeId
    return payload
  }

  throw new Error(`Backend saving is not configured for ${entity}.`)
}

async function sendJson(path: string, method: string, body?: Row): Promise<unknown> {
  const serializedBody = body ? JSON.stringify(body) : ''
  const current=captureSessionGuard()
  const headers={Accept:'application/json','Content-Type':'application/json',...authHeaders()}
  const requireCurrent=()=>{if(!current())throw new Error('Session changed during the operation. Verify the original record before retrying.')}
  const request = async () => {
    requireCurrent()
    const response = await fetchWithTimeout(endpointUrl(path), {
      method,
      headers,
      body: serializedBody || undefined,
      cache: 'no-store',
    })
    requireCurrent()

    if (!response.ok) {
      let errorBody: unknown = null
      try {
        errorBody = await response.json()
      } catch {
        /* non-JSON response */
      }
      requireCurrent()
      throw apiFailure(response, errorBody, 'The operation could not be completed. Review the record and try again.', !['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase()))
    }

    if (response.status === 204) return null
    const result=await response.json()
    requireCurrent()
    return result
  }

  if (['POST', 'PATCH', 'PUT', 'DELETE'].includes(method.toUpperCase())) {
    return singleFlightMutation(`${method}:${endpointUrl(path)}:${serializedBody}`, request)
  }
  return request()
}

export type GlobalCommandHit = {
  kind: 'order' | 'grn' | 'transfer' | 'article'
  id: string
  reference: string
  title: string
  subtitle: string
  status: string
}

export async function searchGlobalCommands(query: string): Promise<GlobalCommandHit[]> {
  const response = await fetchWithTimeout(endpointUrl(
    'global-command-search?q=' + encodeURIComponent(query),
  ), { headers: { Accept: 'application/json', ...authHeaders() } })
  if (!response.ok) throw apiFailure(response, null, 'Search is unavailable. Refresh and try again.', false)
  const body = await response.json() as { results?: GlobalCommandHit[] }
  return Array.isArray(body.results) ? body.results : []
}

export async function fetchCommandDocument(hit: GlobalCommandHit): Promise<Row> {
  const path = {
    order: 'purchase-orders', grn: 'grns', transfer: 'stock-transfers', article: 'items',
  }[hit.kind]
  const response = await fetchWithTimeout(endpointUrl(path + '/' + encodeURIComponent(hit.id)), {
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) throw apiFailure(response, null, 'The document is unavailable. Refresh and try again.', false)
  return response.json() as Promise<Row>
}

export type DocumentAuditEvent = {
  action: string
  actor: string
  created_at: string
  sequence: number | null
  entry_hash: string
}

export async function fetchDocumentAuditTimeline(
  kind: 'order' | 'grn' | 'transfer' | 'requisition',
  documentId: string,
): Promise<DocumentAuditEvent[]> {
  const url = endpointUrl('document-audit/' + encodeURIComponent(kind) + '/' + encodeURIComponent(documentId))
  const response = await fetchWithTimeout(url, {
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) throw apiFailure(response, null, 'The audit history is unavailable. Refresh and try again.', false)
  const data = await response.json() as { events?: DocumentAuditEvent[] }
  return Array.isArray(data.events) ? data.events : []
}

export interface FiscalPeriodContext {
  id?: string
  name: string
  status: 'open' | 'closed' | 'unconfigured' | 'unavailable'
  branch_id?: string
  branch_name?: string
  start_date?: string
  end_date?: string
}

export async function fetchFiscalPeriodContext(branchId?: string): Promise<FiscalPeriodContext> {
  const suffix = branchId ? '?branch_id=' + encodeURIComponent(branchId) : ''
  const response = await fetchWithTimeout(endpointUrl('period-context' + suffix), {
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) throw apiFailure(response, null, 'The operating period is unavailable. Refresh and try again.', false)
  return response.json() as Promise<FiscalPeriodContext>
}

export async function readBackendRecords(path: string): Promise<Row[]> {
  return (await readList(path)) as Row[]
}

export async function readBackendPayload<T = Record<string, Row[]>>(path: string): Promise<T> {
  const current=captureSessionGuard()
  const requireCurrent=()=>{if(!current())throw new Error('Session changed during record retrieval.')}
  requireCurrent()
  const response = await fetchWithTimeout(endpointUrl(path), {
    headers: { Accept: 'application/json', ...authHeaders() }, cache:'no-store',
  })
  requireCurrent()
  if (!response.ok) {
    const requestId = response.headers.get('X-Request-ID')
    const detail = explainReadFailure(path, response.status)
    throw new ApiHttpError(requestId && /^[a-zA-Z0-9_-]{1,120}$/.test(requestId) && response.status >= 500
      ? detail + ' Support reference: ' + requestId + '.' : detail, response.status)
  }
  const result=await response.json() as T
  requireCurrent()
  return result
}

export type OperationalReportId =
  | 'consumptionVariance' | 'stockLossExceptions' | 'menuCostIntelligence' | 'supplierDeliveryPerformance' | 'supplierOrderPriceTrend'
  | 'departmentRequests' | 'storeIssues' | 'purchaseRequisitions' | 'purchaseOrders' | 'goodsReceipts'
  | 'valuation'
  | 'lowstock'
  | 'movement'
  | 'aging'
  | 'procurement'
  | 'consumption'
  | 'dailyActivities' | 'pendingActions' | 'exceptions' | 'userActivity'
  | 'stockMovementControl' | 'approvalTrail' | 'directWorkspace'
  | 'supplierPriceChanges' | 'managementSummary'
  | 'purchasePrices' | 'purchaseStatisticsItem' | 'reorderProposal' | 'purchaseStatisticsSupplier'
  | 'purchaseReceivingDeviation' | 'abcAnalysis' | 'priceVariance' | 'receiptsJournal' | 'supplierInvoices'
  | 'salesOverview' | 'salesStatistics' | 'salesTaxAnalysis' | 'salesActivity' | 'articlePotentialUsage'
  | 'menuEngineering' | 'requirementsUsage' | 'costOfSalesLocation' | 'warehouseStatistics'
  | 'costCenterComparison' | 'dailyFood' | 'groupAnalysis' | 'majorGroupLists' | 'fbResult'
  | 'monthlyReport' | 'lastEstimate' | 'fbBudget'
  | 'issueDeviation' | 'issueDeviationReason' | 'requestTransfer' | 'monthlyStoreBalance' | 'dailyOutOfStock' | 'stockForecast' | 'articleDocumentHistory' | 'bookingJournal' | 'stockCover' | 'stockTakeLinewise' | 'usageStatistics' | 'consumptionInventory'

export interface OperationalReportFilters {
  branch?: string
  store?: string
  category?: string
  item?: string
  dateFrom?: string
  dateTo?: string
  department?: string
  employee?: string
  supplier?: string
  documentType?: string
  actionType?: string
  status?: string
  valueMin?: string
}

const operationalReportPaths: Record<OperationalReportId, string> = {
  consumptionVariance: 'reports/analysis/consumptionVariance',
  stockLossExceptions: 'reports/analysis/stockLossExceptions',
  menuCostIntelligence: 'reports/analysis/menuCostIntelligence',
  supplierDeliveryPerformance: 'reports/analysis/supplierDeliveryPerformance',
  supplierOrderPriceTrend: 'reports/analysis/supplierOrderPriceTrend',
  departmentRequests: 'reports/department-requests',
  storeIssues: 'reports/store-issues',
  purchaseRequisitions: 'reports/purchase-requisitions',
  purchaseOrders: 'reports/purchase-orders',
  goodsReceipts: 'reports/goods-receipts',
  valuation: 'reports/stock-summary',
  lowstock: 'reports/low-stock',
  movement: 'reports/stock-card',
  aging: 'reports/expiry',
  procurement: 'reports/procurement-summary',
  consumption: 'reports/consumption',
  dailyActivities: 'reports/daily-crucial-activities',
  pendingActions: 'reports/pending-actions',
  exceptions: 'reports/exceptions',
  userActivity: 'reports/user-activity',
  stockMovementControl: 'reports/stock-movement-control',
  approvalTrail: 'reports/approval-trail',
  directWorkspace: 'reports/direct-workspace',
  supplierPriceChanges: 'reports/supplier-price-changes',
  managementSummary: 'reports/management-summary',
  purchasePrices: 'reports/analysis/purchasePrices',
  purchaseStatisticsItem: 'reports/analysis/purchaseStatisticsItem',
  reorderProposal: 'reports/analysis/reorderProposal',
  purchaseStatisticsSupplier: 'reports/analysis/purchaseStatisticsSupplier',
  purchaseReceivingDeviation: 'reports/analysis/purchaseReceivingDeviation',
  abcAnalysis: 'reports/analysis/abcAnalysis',
  priceVariance: 'reports/analysis/priceVariance',
  receiptsJournal: 'reports/analysis/receiptsJournal',
  supplierInvoices: 'reports/analysis/supplierInvoices',
  salesOverview: 'reports/analysis/salesOverview',
  salesStatistics: 'reports/analysis/salesStatistics',
  salesTaxAnalysis: 'reports/analysis/salesTaxAnalysis',
  salesActivity: 'reports/analysis/salesActivity',
  articlePotentialUsage: 'reports/analysis/articlePotentialUsage',
  menuEngineering: 'reports/analysis/menuEngineering',
  requirementsUsage: 'reports/analysis/requirementsUsage',
  costOfSalesLocation: 'reports/analysis/costOfSalesLocation',
  warehouseStatistics: 'reports/analysis/warehouseStatistics',
  costCenterComparison: 'reports/analysis/costCenterComparison',
  dailyFood: 'reports/analysis/dailyFood',
  groupAnalysis: 'reports/analysis/groupAnalysis',
  majorGroupLists: 'reports/analysis/majorGroupLists',
  fbResult: 'reports/analysis/fbResult',
  monthlyReport: 'reports/analysis/monthlyReport',
  lastEstimate: 'reports/analysis/lastEstimate',
  fbBudget: 'reports/analysis/fbBudget',
  issueDeviation: 'reports/analysis/issueDeviation',
  issueDeviationReason: 'reports/analysis/issueDeviationReason',
  requestTransfer: 'reports/analysis/requestTransfer',
  monthlyStoreBalance: 'reports/analysis/monthlyStoreBalance',
  dailyOutOfStock: 'reports/analysis/dailyOutOfStock',
  stockForecast: 'reports/analysis/stockForecast',
  articleDocumentHistory: 'reports/analysis/articleDocumentHistory',
  bookingJournal: 'reports/analysis/bookingJournal',
  stockCover: 'reports/analysis/stockCover',
  stockTakeLinewise: 'reports/analysis/stockTakeLinewise',
  usageStatistics: 'reports/analysis/usageStatistics',
  consumptionInventory: 'reports/analysis/consumptionInventory',
}

export function isOperationalReport(id: string): id is OperationalReportId {
  return id in operationalReportPaths
}

export async function fetchOperationalReport(
  id: OperationalReportId,
  filters: OperationalReportFilters,
): Promise<Record<string, unknown>> {
  const query = new URLSearchParams()
  if (filters.branch) query.set('branch', filters.branch)
  if (filters.store) query.set('store', filters.store)
  if (filters.category) query.set('category', filters.category)
  if (filters.item) query.set('item', filters.item)
  if (filters.dateFrom) query.set('date_from', filters.dateFrom)
  if (filters.dateTo) query.set('date_to', filters.dateTo)
  if (filters.department) query.set('department', filters.department)
  if (filters.employee) query.set('employee', filters.employee)
  if (filters.supplier) query.set('supplier', filters.supplier)
  if (filters.documentType) query.set('document_type', filters.documentType)
  if (filters.actionType) query.set('action_type', filters.actionType)
  if (filters.status) query.set('status', filters.status)
  if (filters.valueMin) query.set('value_min', filters.valueMin)
  const suffix = query.size ? `?${query.toString()}` : ''
  const path = `${operationalReportPaths[id]}${suffix}`
  const response = await fetch(endpointUrl(path), {
    headers: { Accept: 'application/json', ...authHeaders() },
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* non-JSON response */ }
    throw apiFailure(response, body, 'The report could not be loaded. Check the filters and try again.', false)
  }
  return response.json() as Promise<Record<string, unknown>>
}

export async function createBackendRecord(path: string, body: Row): Promise<Row> {
  return (await sendJson(path, 'POST', body)) as Row
}

export async function updateBackendRecord(path: string, id: string, body: Row): Promise<Row> {
  return (await sendJson(`${path}/${id}`, 'PATCH', body)) as Row
}

export async function runBackendAction(path: string, id: string, action: string, body: Row = {}): Promise<Row> {
  return (await sendJson(`${path}/${id}/${action}`, 'POST', body)) as Row
}

export async function fetchWorkspaceCore() {
  const result=await safeRead('branches?page_size=100')
  if(result.error&&result.status!==403){
    if(result.status===401)throw new ApiHttpError('Your session has expired. Sign in again to continue.',401)
    throw new Error('Property context unavailable. '+result.error)
  }
  const branches=result.rows.map(row=>({id:idOf(row),name:text(row.name),hotelId:text(row.hotel),code:text(row.branch_code),status:activeStatus(row.is_active)}))
  return {result,branches}
}

export async function fetchBackendData(core?:Awaited<ReturnType<typeof fetchWorkspaceCore>>,identity?:SnapshotIdentity): Promise<BackendDataResult> {
  const entries = await Promise.all(
    Object.entries(endpoints).map(async ([key, endpoint]) => {
      const result:ApiListResult=key==='branches'&&core?core.result:!shouldRequestSnapshotResource(key,identity)
        ?{rows:[],error:'List permission not assigned.',status:403}
        :await safeRead(endpoint+'?page_size=100')
      return [key,result] as const
    }),
  )

  if(entries.some(([,result])=>result.status===401))throw new ApiHttpError('401: Your session has expired.',401)
  // Restricted resources are expected to be absent for limited roles. Report
  // only actual read failures, and never present an incomplete authorized
  // dataset as a verified snapshot.
  const errors=entries.filter(([,result])=>result.error&&result.status!==403)
    .map(([key,result])=>`${key}: ${result.error}`)
  if(errors.length){
    const detail=errors.slice(0,3).join('\n')
    throw new Error('Operational data could not be fully retrieved.\n'+detail+(errors.length>3?'\n'+(errors.length-3)+' additional resource failures.':''))
  }
  if(entries.every(([,result])=>result.status===403))throw new Error('No operational records are accessible for this account. Ask your manager to review your assigned permissions.')

  const raw = Object.fromEntries(entries.map(([key, result]) => [key, result.rows])) as Record<keyof typeof endpoints, ApiRecord[]>
  const categoryNames = mapById(raw.categories)
  const categoryPaths = new Map(raw.categories.map((row) => [
    idOf(row),
    text(row.hierarchy_path) || text(row.name),
  ]))
  const unitNames = mapById(raw.units)
  const storeNames = mapById(raw.stores)
  const supplierNames = mapById(raw.vendors)
  const departmentNames = mapById(raw.departments)
  const branchNames = mapById(raw.branches)
  const employeeNames = new Map(raw.employees.map((row) => {
    const fullName = `${text(row.first_name)} ${text(row.last_name)}`.trim()
    return [idOf(row), fullName || text(row.designation, shortId(row.id))]
  }))
  const employeeBranches = new Map(raw.employees.map((row) => [idOf(row), text(row.branch)]))
  const employeesByDepartment=countBy(raw.employees,'department')
  const storeBranches = new Map(raw.stores.map((row) => [idOf(row), text(row.branch)]))

  const balanceByItem = firstBy(raw.balances, 'item')
  const balancesByStore = countBy(raw.balances, 'store')
  const itemsByUnit = countBy(raw.items, 'base_unit')
  const priceByItem = firstBy(raw.prices, 'item')
  const itemPrice = new Map(Array.from(priceByItem.entries()).map(([itemId, row]) => [itemId, num(row.unit_price)]))

  const itemNames = mapById(raw.items)
  const itemById=new Map(raw.items.map(row=>[idOf(row),row]))
  const balanceByItemStore=new Map<string,ApiRecord>()
  for(const row of raw.balances){const key=JSON.stringify([text(row.item),text(row.store)]);if(!balanceByItemStore.has(key))balanceByItemStore.set(key,row)}
  const storeReqLinesById=groupBy(raw.storeReqItems,'requisition')
  const issueLinesById=groupBy(raw.stockIssueItems,'issue')
  const itemUnits = new Map(raw.items.map((row) => {
    const itemId = idOf(row)
    const unit = unitNames.get(text(row.base_unit)) || text(row.unit)
    return [itemId, unit]
  }))

  const data: Partial<Record<EntityKey, Row[]>> = {
    branches: raw.branches.map((row) => ({
      id: idOf(row),
      name: text(row.name),
      hotelId: text(row.hotel),
      code: text(row.branch_code),
      status: activeStatus(row.is_active),
    })),
    departments: raw.departments.map((row) => ({
      id: idOf(row),
      name: text(row.name, shortId(row.id)),
      description: text(row.description),
      employeeCount: employeesByDepartment.get(idOf(row)) || 0,
      status: activeStatus(row.is_active),
    })),
    employees: raw.employees.map((row) => ({
      id: idOf(row),
      userId: text(row.user),
      name: `${text(row.first_name)} ${text(row.last_name)}`.trim() || text(row.designation, shortId(row.id)),
      firstName: text(row.first_name),
      lastName: text(row.last_name),
      employeeCode: text(row.employee_code),
      email: text(row.email),
      department: text(row.department_name) || departmentNames.get(text(row.department)) || shortId(row.department),
      branch: text(row.branch_name) || branchNames.get(text(row.branch)) || '',
      branchId: text(row.branch),
      departmentId: text(row.department),
      designationRecordId:text(row.designation_record),
      designation: text(row.designation),
      gender: text(row.gender),
      contact: text(row.contact) || text(row.user_phone),
      address: text(row.address),
      dateJoined: text(row.date_joined),
      photo: text(row.photo),
      status: activeStatus(row.is_active),
      accessStatus: row.account_active ? "Enabled" : row.account_provisioned ? "Suspended" : "Not provisioned",
    })),
    categories: raw.categories.map((row) => ({
      id: idOf(row),
      name: text(row.name),
      code: text(row.code),
      parentId: text(row.parent),
      parent: text(row.parent_name) || categoryNames.get(text(row.parent)) || '—',
      level: num(row.hierarchy_level),
      groupType: text(row.group_type, text(row.parent) ? 'Item Group' : 'Major Group'),
      path: text(row.hierarchy_path) || text(row.name),
      description: text(row.description),
      childrenCount: num(row.children_count),
      directItemsCount: num(row.direct_item_count),
      itemsCount: num(row.item_count),
      status: activeStatus(row.is_active),
    })),
    uoms: raw.units.map((row) => ({
      id: idOf(row),
      name: text(row.name),
      abbr: text(row.abbreviation),
      itemsCount: itemsByUnit.get(idOf(row)) || 0,
      status: activeStatus(row.is_active),
    })),
    itemUnits: raw.unitPrices.map((row) => ({
      id: idOf(row),
      item: text(row.item_name) || itemNames.get(text(row.item)) || shortId(row.item),
      itemId: text(row.item),
      sku: text(row.item_sku),
      unit: text(row.unit_name) || unitNames.get(text(row.unit)) || shortId(row.unit),
      unitId: text(row.unit),
      role: text(row.role) === 'purchase' ? 'Purchase unit' : text(row.role) === 'issue' ? 'Issue unit' : text(row.role) === 'base' ? 'Base unit' : 'Alternate unit',
      conversionFactor: num(row.conversion_factor),
      baseUnit: text(row.base_unit_name),
      baseEquivalent: text(row.base_equivalent),
      sellingPrice: num(row.selling_price),
      status: activeStatus(row.is_active),
    })),
    locations: raw.stores.map((row) => ({
      id: idOf(row),
      name: text(row.name),
      address: text(row.address),
      branch: branchNames.get(text(row.branch)) || '',
      branchId: text(row.branch),
      type: bool(row.is_default) ? 'Default' : 'Store',
      isDefault: bool(row.is_default) ? 'Yes' : 'No',
      itemsCount: balancesByStore.get(idOf(row)) || 0,
      status: activeStatus(row.is_active),
    })),
    suppliers: raw.vendors.map((row) => ({
      id: idOf(row),
      name: text(row.name),
      contact: text(row.contact_person),
      phone: text(row.phone),
      email: text(row.email),
      address: text(row.address),
      tinNumber: text(row.tin_number),
      registrationNumber: text(row.registration_number),
      paymentTerms: text(row.payment_terms),
      status: activeStatus(row.is_active),
    })),
    supplierItems: raw.prices.map((row) => ({
      id: idOf(row),
      supplier: text(row.supplier_name) || supplierNames.get(text(row.supplier)) || shortId(row.supplier),
      article: text(row.item_name) || itemNames.get(text(row.item)) || shortId(row.item),
      articleSku: text(row.item_sku),
      articleId: text(row.item),
      category: text(row.category_name),
      categoryId: text(row.category_id),
      supplierId: text(row.supplier),
      supplierSku: text(row.supplier_sku),
      unit: text(row.unit_name) || unitNames.get(text(row.unit)) || '',
      unitId: text(row.unit),
      price: num(row.unit_price),
      basePrice: row.base_unit_price == null ? null : num(row.base_unit_price),
      currency: text(row.currency, 'UGX'),
      discountPercent: num(row.discount_percent),
      effectiveFrom: text(row.effective_from),
      minimumOrder: num(row.minimum_order_quantity),
      leadTime: num(row.lead_time_days),
      lastQuoted: text(row.last_quoted_at),
      quotationReference: text(row.quotation_reference),
      quotationValidUntil: text(row.quotation_valid_until),
      pricePosition: bool(row.is_lowest) ? 'Lowest' : 'Higher',
      historyCount: num(row.history_count),
      status: activeStatus(row.is_active),
    })),
  }

  data.items = raw.items.map((row) => {
    const itemId = idOf(row)
    const balance = balanceByItem.get(itemId)
    const onHand = num(balance?.quantity_in_stock)
    const reorder = num(balance?.reorder_level, num(row.reorder_level))
    const mapped: Row = {
      id: itemId,
      name: text(row.name),
      sku: text(row.sku),
      categoryId: text(row.category),
      category: categoryNames.get(text(row.category)) || shortId(row.category),
      categoryPath: categoryPaths.get(text(row.category)) || categoryNames.get(text(row.category)) || shortId(row.category),
      businessType: fromBackendBusinessType(row.business_type),
      uom: unitNames.get(text(row.base_unit)) || text(row.unit),
      baseUnitId: text(row.base_unit),
      baseUnitLocked: bool(row.base_unit_locked),
      vatApplicable: bool(row.vat_applicable),
      vatLabel: bool(row.vat_applicable) ? 'VAT 18%' : 'No VAT',
      batchTracking: bool(row.batch_tracking),
      expiryTracking: bool(row.expiry_tracking),
      requiresDeliveryTemperature: bool(row.requires_delivery_temperature),
      maximumLevel: row.maximum_level == null ? null : num(row.maximum_level),
      store: storeNames.get(text(balance?.store)) || '',
      onHand,
      reorder,
      unitCost: itemPrice.get(itemId) || 0,
      status: '',
    }
    mapped.status = itemStatus(mapped)
    return mapped
  })

  data.balances = raw.balances.map((row) => {
    const itemId = text(row.item)
    const onHand = num(row.quantity_in_stock)
    return {
      id: idOf(row),
      item: itemNames.get(itemId) || shortId(itemId),
      category: categoryNames.get(text(itemById.get(itemId)?.category)) || '',
      store: storeNames.get(text(row.store)) || shortId(row.store),
      onHand,
      reserved: num(row.quantity_reserved),
      calculatedReserved: num(row.calculated_reserved_quantity),
      reservationVariance: num(row.reservation_variance),
      reservedAllocations: Array.isArray(row.reserved_allocations) ? row.reserved_allocations.map((allocation: Row) => ({
        request: text(allocation.request_number),
        department: text(allocation.department),
        requester: text(allocation.requester),
        approved: num(allocation.approved_quantity),
        issued: num(allocation.issued_quantity),
        outstanding: num(allocation.outstanding_quantity),
        status: titleCaseStatus(allocation.status),
      })) : [],
      available: num(row.available_quantity, onHand - num(row.quantity_reserved)),
      value: onHand * (itemPrice.get(itemId) || 0),
      branchId: storeBranches.get(text(row.store)) || '',
    }
  })

  data.batches = raw.batches.map((row) => ({
    id: idOf(row),
    batch: `BAT-${shortId(row.id)}`,
    item: itemNames.get(text(row.item)) || shortId(row.item),
    qty: num(row.remaining_quantity, num(row.quantity)),
    expiry: dateOnly(row.expiry_date),
    store: storeNames.get(text(row.store)) || shortId(row.store),
    status: expiryStatus(row.expiry_date, row.is_depleted),
    branchId: storeBranches.get(text(row.store)) || '',
  }))

  data.reorderRules = raw.reorderRules.map((row) => {
    const itemId = text(row.item)
    const storeId = text(row.store)
    const balance = storeId?balanceByItemStore.get(JSON.stringify([itemId,storeId])):balanceByItem.get(itemId)
    const onHand = num(balance?.quantity_in_stock)
    const minimum = num(row.minimum_level)
    return {
      id: idOf(row),
      item: itemNames.get(itemId) || shortId(itemId),
      store: storeNames.get(storeId) || '',
      minimum,
      onHand,
      reorderQty: num(row.reorder_quantity),
      supplier: supplierNames.get(text(row.preferred_supplier)) || '',
      status: bool(row.is_active) ? (onHand <= minimum ? 'Low' : 'Active') : 'Inactive',
      branchId: storeBranches.get(storeId) || '',
    }
  })

  data.storeRequisitions = raw.storeRequisitions.map((row) => {
    const requestItems = (storeReqLinesById.get(idOf(row)) || [])
      .map((line) => ({
        item: itemNames.get(text(line.item)) || shortId(line.item),
        unit: itemUnits.get(text(line.unit)) || shortId(line.unit),
        requested: num(line.quantity_requested),
        approved: num(line.quantity_approved),
        issued: num(line.quantity_issued),
        outstanding: num(line.outstanding_quantity),
        remarks: text(line.remarks),
        storekeeperComment: text(line.storekeeper_comment),
      }))
    const itemSummary = requestItems.length
      ? requestItems.slice(0, 2).map((line) => `${line.item} × ${line.requested}`).join(', ') + (requestItems.length > 2 ? ` +${requestItems.length - 2}` : '')
      : 'No items added'
    return {
      id: text(row.requisition_no, idOf(row)),
      apiId: idOf(row),
      department: departmentNames.get(text(row.department)) || shortId(row.department),
      store: text(row.store_name) || storeNames.get(text(row.store)) || shortId(row.store),
      storeLocation: text(row.store_address),
      requester: employeeNames.get(text(row.requested_by)) || shortId(row.requested_by),
      date: dateOnly(row.created_at),
      required_date: dateOnly(row.required_date),
      purpose: text(row.purpose),
      departmentApprovedBy: employeeNames.get(text(row.department_approved_by)) || '',
      departmentApprovedAt: text(row.department_approved_at),
      departmentApprovalComments: text(row.department_approval_comments),
      itemSummary,
      items: requestItems,
      count: requestItems.length,
      status: titleCaseStatus(row.status),
      statusCode: text(row.status),
      branchId: storeBranches.get(text(row.store)) || '',
    }
  })

  data.stockIssues = raw.stockIssues.map((row) => ({
    id: text(row.issue_no, idOf(row)),
    apiId: idOf(row),
    request: shortId(row.requisition),
    store: storeNames.get(text(row.store)) || shortId(row.store),
    issuedBy: employeeNames.get(text(row.issued_by)) || shortId(row.issued_by),
    count: (issueLinesById.get(idOf(row)) || []).length,
    status: bool(row.inventory_changes_applied) ? 'Applied' : 'Pending',
    branchId: storeBranches.get(text(row.store)) || '',
  }))

  data.storeReturns = raw.storeReturns.map((row) => ({
    id: text(row.return_no, idOf(row)),
    apiId: idOf(row),
    department: departmentNames.get(text(row.department)) || shortId(row.department),
    store: storeNames.get(text(row.store)) || shortId(row.store),
    receivedBy: employeeNames.get(text(row.received_by)) || shortId(row.received_by),
    date: dateOnly(row.return_date),
    status: bool(row.inventory_changes_applied) ? 'Applied' : 'Pending',
    branchId: storeBranches.get(text(row.store)) || '',
  }))

  const reqItemsByRequisition = groupBy(raw.reqItems, 'requisition')
  data.requisitions = raw.requisitions.map((row) => {
    const rawLines = reqItemsByRequisition.get(idOf(row)) || []
    const lines = itemLines(rawLines, itemNames, itemUnits, itemPrice)
    const total = lines.reduce((sum, line) => sum + line.qty * line.unitCost, 0)
    const allocationLines = rawLines.filter((line) => num(line.approved_quantity ?? line.quantity) > 0)
    const allocationComplete = Boolean(allocationLines.length) && allocationLines.every(
      (line) => Boolean(text(line.procurement_supplier_price))
        && num(line.procurement_quantity) > 0
        && num(line.procurement_unit_cost) > 0,
    )
    const allocationPending = Boolean(allocationLines.length) && allocationLines.some(
      (line) => !text(line.procurement_supplier_price)
        || num(line.procurement_quantity) <= 0
        || num(line.procurement_unit_cost) <= 0,
    )
    const approvalSteps = Array.isArray(row.approval_steps)
      ? row.approval_steps.map((step) => {
          const record = step as ApiRecord
          return {
            stage: num(record.stage),
            stageName: text(record.stage_name, `Stage ${text(record.stage)}`),
            approverName: text(record.approver_name, 'Unassigned approver'),
            status: text(record.status, 'pending'),
            comments: text(record.comments),
            decidedAt: text(record.decided_at),
            isActionable: bool(record.is_actionable),
          }
        })
      : []
    const awaitingApproval = approvalSteps.find((step) => step.isActionable)
    return {
      id: text(row.requisition_number, idOf(row)),
      apiId: idOf(row),
      date: dateOnly(row.created_at || row.expected_date),
      request_type: text(row.request_type, 'department'),
      procurement_source: text(row.procurement_source, 'manual'),
      sourceStoreRequestId: text(row.source_store_requisition),
      sourceLabel: text(row.procurement_source) === 'store_purchase' ? 'Store Purchase Request' : ['store_requisition','store_shortage'].includes(text(row.procurement_source)) ? 'Store Requisition' : titleCaseStatus(row.procurement_source || 'manual'),
      branch: branchNames.get(text(row.branch)) || '',
      dept: departmentNames.get(text(row.department)) || titleCaseStatus(row.request_type),
      department: departmentNames.get(text(row.department)) || '',
      requester: employeeNames.get(text(row.requester)) || shortId(row.requester),
      preferred_supplier: supplierNames.get(text(row.preferred_supplier)) || '',
      expected_date: dateOnly(row.expected_date),
      reason: text(row.reason),
      control_notes: text(row.control_notes),
      currency: text(row.currency, 'UGX'),
      status: requisitionStatus(row.status),
      statusCode: text(row.status),
      approvalSteps,
      awaitingApproval,
      approvalActionable: raw.approvals.some(
        (approval) =>
          text(approval.requisition) === idOf(row)
          && text(approval.status) === 'pending'
          && bool(approval.is_actionable),
      ),
      allocationPending,
      allocationComplete,
      allocationLineCount: allocationLines.length,
      lines,
      count: lines.length,
      total,
      branchId: text(row.branch) || employeeBranches.get(text(row.requester)) || '',
    }
  })

  const orderItemsByOrder = groupBy(raw.orderItems, 'purchase_order')
  data.orders = raw.orders.map((row) => {
    const lines = itemLines(orderItemsByOrder.get(idOf(row)) || [], itemNames, itemUnits, itemPrice)
    const total = num(row.total_amount, lines.reduce((sum, line) => sum + line.qty * line.unitCost, 0))
    const approvalSteps = Array.isArray(row.approval_steps)
      ? row.approval_steps.map((step) => {
          const record = step as ApiRecord
          return {
            id: text(record.id),
            stage: num(record.stage),
            stageName: text(record.stage_name, `Stage ${text(record.stage)}`),
            stage_name: text(record.stage_name, `Stage ${text(record.stage)}`),
            approverName: text(record.approver_name, 'Unassigned approver'),
            approver_name: text(record.approver_name, 'Unassigned approver'),
            status: text(record.status, 'pending'),
            comments: text(record.comments),
            decidedAt: text(record.decided_at),
            decided_at: text(record.decided_at),
          }
        })
      : []
    return {
      id: text(row.po_number, idOf(row)),
      apiId: idOf(row),
      requisitionId: text(row.requisition),
      recordedTotal: row.total_amount == null || row.total_amount === '' ? null : row.total_amount,
      orderCurrency: text(row.currency),
      orderCreatedDate: dateOnly(row.created_at),
      supplierId: text(row.supplier),
      supplier: supplierNames.get(text(row.supplier)) || shortId(row.supplier),
      date: dateOnly(row.created_at || row.expected_date),
      expectedDate: dateOnly(row.expected_date),
      status: purchaseOrderStatus(row.status),
      statusCode: text(row.status),
      approvalSteps,
      approval_steps: approvalSteps,
      sentAt: text(row.sent_at),
      supplierEmail: text(row.supplier_email),
      lines,
      count: lines.length,
      total,
      branchId: storeBranches.get(text(row.store)) || employeeBranches.get(text(row.ordered_by)) || '',
    }
  })

  const orderById = new Map(raw.orders.map((row) => [idOf(row), row]))
  data.grns = raw.grns.map((row) => {
    const order = orderById.get(text(row.purchase_order))
    return {
      id: text(row.grn_number, idOf(row)),
      apiId: idOf(row),
      purchaseOrderId: text(row.purchase_order),
      po: text(row.lpo_number) || (order ? text(order.lpo_number || order.po_number, idOf(order)) : shortId(row.purchase_order)),
      supplier: text(row.supplier_name) || (order ? supplierNames.get(text(order.supplier)) || shortId(order.supplier) : ''),
      receivedBy: text(row.received_by_name),
      date: dateOnly(row.received_date || row.created_at),
      status: titleCaseStatus(row.status || 'received'),
      statusCode: text(row.status || 'received'),
      branchId: text(row.branch_id) || (order ? storeBranches.get(text(order.store)) || '' : ''),
    }
  })

  data.inspections = raw.inspections.map((row) => ({
    id: idOf(row),
    grn: shortId(row.goods_receipt),
    inspector: employeeNames.get(text(row.inspected_by)) || shortId(row.inspected_by),
    date: dateOnly(row.inspection_date),
    deliveryNote: text(row.delivery_note_no),
    status: titleCaseStatus(row.status),
    branchId: (() => {
      const receipt = raw.grns.find((grn) => idOf(grn) === text(row.goods_receipt))
      const order = receipt ? orderById.get(text(receipt.purchase_order)) : undefined
      return order ? storeBranches.get(text(order.store)) || '' : ''
    })(),
  }))

  data.supplierReturns = raw.supplierReturns.map((row) => ({
    id: text(row.return_no, idOf(row)),
    apiId: idOf(row),
    supplier: supplierNames.get(text(row.supplier)) || shortId(row.supplier),
    store: storeNames.get(text(row.store)) || shortId(row.store),
    returnedBy: employeeNames.get(text(row.returned_by)) || shortId(row.returned_by),
    date: dateOnly(row.return_date),
    status: titleCaseStatus(row.status),
    branchId: storeBranches.get(text(row.store)) || '',
  }))

  return {
    data,
    warnings: [],
    availability:Object.fromEntries(entries.map(([key,result])=>[key,result.status===403?'restricted':'confirmed'] as const)),
  }
}

export async function saveBackendRecord(entity: EntityKey, id: string | null, values: Row, data: Record<EntityKey, Row[]>): Promise<Row> {
  const endpoint = entityEndpoints[entity]
  if (!endpoint) throw new Error(`Backend saving is not configured for ${entity}.`)

  const payload = toBackendPayload(entity, values, data)
  if (entity === 'employees' && values.photoFile instanceof File) {
    const form = new FormData()
    Object.entries(payload).forEach(([key, value]) => {
      if (value === undefined) return
      if (value === null) { if(key==='designation_record'||key==='date_joined'||key==='branch')form.append(key,'');return }
      form.append(key, typeof value === 'boolean' ? String(value) : String(value))
    })
    form.append('photo', values.photoFile)
    const method = id ? 'PATCH' : 'POST'
    const target = id ? `${endpoint}/${id}` : endpoint
    const photoKey = `${values.photoFile.name}:${values.photoFile.size}:${values.photoFile.lastModified}`
    return singleFlightMutation(`${method}:${endpointUrl(target)}:${photoKey}:${JSON.stringify(payload)}`, async () => {
      const response = await fetchWithTimeout(endpointUrl(target), {
        method,
        headers: { Accept: 'application/json', ...authHeaders() },
        body: form,
      })
      if (!response.ok) {
        let body: unknown = null
        try { body = await response.json() } catch { /* non-JSON response */ }
        throw apiFailure(response, body, 'The employee record could not be saved. Review the form and try again.')
      }
      return await response.json() as Row
    })
  }
  const target = id ? `${endpoint}/${id}` : endpoint
  const method = id ? 'PATCH' : 'POST'
  try {
    return (await sendJson(target, method, payload)) as Row
  } catch (error) {
    if (entity !== 'supplierItems' || id || !isTransportFailure(error)) throw error

    // A browser/network interruption can lose the response after Django has
    // committed the quotation. Reconcile first, then retry once only when the
    // authoritative API confirms the exact record was not created.
    try {
      const supplier = encodeURIComponent(String(payload.supplier || ''))
      const item = encodeURIComponent(String(payload.item || ''))
      const candidates = await readList(`supplier-item-prices?supplier=${supplier}&item=${item}`)
      const saved = candidates.find((candidate) => supplierQuotationMatches(payload, candidate))
      if (saved) return saved as Row
      return (await sendJson(target, method, payload)) as Row
    } catch (recoveryError) {
      if (isTransportFailure(recoveryError)) {
        throw new Error(
          'The hotel server could not be reached while saving the supplier quotation. Check your connection and try again.',
        )
      }
      throw recoveryError
    }
  }
}

export async function deleteBackendRecord(entity: EntityKey, id: string): Promise<void> {
  const endpoint = entityEndpoints[entity]
  if (!endpoint) throw new Error(`Backend deletion is not configured for ${entity}.`)

  await sendJson(`${endpoint}/${id}`, 'DELETE')
}

export async function deleteBackendPath(path: string, id: string): Promise<void> {
  await sendJson(`${path}/${id}`, 'DELETE')
}

export async function uploadBankStatement<T>(file: File, values: Record<string,string>): Promise<T> {
  const form=new FormData();form.append('file',file)
  Object.entries(values).forEach(([k,v])=>form.append(k,v))
  const response=await fetch(endpointUrl('financial-reports/bank-statements'),{method:'POST',headers:{Accept:'application/json',...authHeaders()},body:form})
  if(!response.ok){let body:unknown=null;try{body=await response.json()}catch{/* non-JSON */}throw apiFailure(response, body, 'The file could not be uploaded. Check the file and try again.')}
  return response.json() as Promise<T>
}

export async function uploadChartWorkbook<T>(file: File): Promise<T> {
  const form=new FormData();form.append('file',file)
  const response=await fetch(endpointUrl('financial-reports/chart-centre/upload'),{method:'POST',headers:{Accept:'application/json',...authHeaders()},body:form})
  if(!response.ok){let body:unknown=null;try{body=await response.json()}catch{/* non-JSON */}throw apiFailure(response, body, 'The file could not be uploaded. Check the file and try again.')}
  return response.json() as Promise<T>
}

export async function uploadProcurementAttachment(
  documentType: string,
  documentId: string,
  category: string,
  file: File,
): Promise<Row> {
  const form = new FormData()
  form.append('document_type', documentType)
  form.append('document_id', documentId)
  form.append('category', category)
  form.append('file', file)
  const response = await fetch(endpointUrl('procurement-attachments'), {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders() },
    body: form,
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* non-JSON response */ }
    throw apiFailure(response, body, 'The file could not be uploaded. Check the file and try again.')
  }
  return response.json() as Promise<Row>
}

export async function downloadHotelProfitability(start: string,end: string): Promise<void> {
  const query=new URLSearchParams({start,end})
  const response=await fetch(endpointUrl('financial-reports/hotel-profitability/export?'+query.toString()),{
    headers:{Accept:'*/*',...authHeaders()},cache:'no-store',
  })
  if(!response.ok){
    let body:unknown=null
    try{body=await response.json()}catch{/* non-JSON */}
    const fallback = response.status === 404
      ? 'Excel export is unavailable. Ask your administrator to check the service. You can use CSV or Print after loading the report.'
      : response.status === 403 ? 'Excel export is not authorized for this account or property.'
      : response.status === 401 ? 'Your session has expired. Sign in again before exporting.'
      : 'The profitability report could not be exported.'
    throw response.status === 404 ? new ApiHttpError(fallback, response.status) : apiFailure(response, body, fallback, false)
  }
  if(!response.headers.get('Content-Type')?.includes('spreadsheetml.sheet'))throw new Error('Unexpected Excel export response.')
  const url=URL.createObjectURL(await response.blob())
  const link=document.createElement('a')
  link.href=url;link.download='hotel-profitability-'+end+'.xlsx'
  document.body.appendChild(link);link.click();link.remove()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}

export async function downloadBackendFile(path: string, fallbackName: string): Promise<void> {
  const response = await fetch(endpointUrl(path), {
    headers: { Accept: '*/*', ...authHeaders() },
    cache: 'no-store',
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* non-JSON response */ }
    throw apiFailure(response, body, 'The file could not be downloaded.', false)
  }
  const objectUrl = URL.createObjectURL(await response.blob())
  const disposition = response.headers.get('Content-Disposition') || ''
  const filename = disposition.match(/filename="([^"]+)"/)?.[1] || fallbackName
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000)
}

export async function downloadGLExport(id: string): Promise<void> {
  const response = await fetch(endpointUrl(`gl-exports/${encodeURIComponent(id)}/download`), {
    headers: { Accept: 'text/csv', ...authHeaders() },
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* not JSON */ }
    throw apiFailure(response, body, 'The ledger export could not be downloaded.', false)
  }
  const objectUrl = URL.createObjectURL(await response.blob())
  const disposition = response.headers.get('Content-Disposition') || ''
  const filename = disposition.match(/filename="([^"]+)"/)?.[1] || `gl-export-${id}.csv`
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000)
}

export async function downloadProcurementAttachment(id: string, originalName: string): Promise<void> {
  const response = await fetch(endpointUrl(`procurement-attachments/${id}/download`), {
    headers: { Accept: '*/*', ...authHeaders() },
  })
  if (!response.ok) {
    let body: unknown = null
    try { body = await response.json() } catch { /* non-JSON response */ }
    throw apiFailure(response, body, 'The file could not be downloaded.', false)
  }

  const blobUrl = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = originalName || 'supporting-document'
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1_000)
}

export async function decideRequisition(
  requisitionId: string,
  decision: 'approve' | 'reject' | 'return-for-correction',
  comments = '',
): Promise<void> {
  const approvals = await readList(`approvals?requisition=${encodeURIComponent(requisitionId)}&status=pending`)
  const approval = approvals.sort((a, b) => num(a.stage) - num(b.stage))[0]
  if (!approval) throw new Error('No pending approval workflow was found for this requisition.')

  await sendJson(`approvals/${idOf(approval)}/${decision}`, 'POST', { comments })
}


// Incident actions use the same authenticated mutation transport as other admin operations.
export function incidentAction(path:string,body:Row):Promise<unknown>{
 return sendJson(path,'POST',body)
}
