import {systemDialogOpen} from '../lib/systemDialogs'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  cfg,
  type EntityKey, type Row,
} from '../lib/data'
import {
  decideRequisition,
  deleteBackendRecord,
  errorMessage,
  fetchBackendData,
  fetchWorkspaceCore,
  fetchCurrentUser,
  getStoredUser,
  getToken,
  getSessionGeneration,
  captureSessionGuard,
  TOKEN_KEY,
  login as apiLogin,
  logout as apiLogout,
  saveBackendRecord,
  type ApiStatus,
  type AuthUser,
} from '../lib/api'
import type { AccentName, Density, Mode } from '../lib/theme'
import { canAccessModule, canAccessRoute, canSwitchModules, canViewReport, operationsLandingFor } from '../lib/access'
import { labelForRoute, pathForRoute, routeFromPath } from '../lib/navigation'
import { isUnauthorizedError } from '../features/shared/httpError'
import { RefreshCoordinator } from '../features/shared/refreshCoordinator'
import { clearRegisterViews } from '../features/shared/registerContinuity'
import { runGuardedNavigation } from '../features/shared/navigationGuard'
import { requiresSharedSnapshot,type SnapshotMode } from '../features/shared/workspaceIsolation'
import type {SnapshotResourceStatus} from '../features/shared/snapshotReadPlan'
import type {FrontOfficeFocus} from '../features/shared/frontOfficeExperience'
import { sameAuthority } from '../features/shared/sessionAuthority'

export type Screen = 'login' | 'launchpad' | 'app'
export type Tab = 'overview' | 'procurement' | 'inventory'
export type ActiveModule = 'operations' | 'hr'

export interface User { tenantId?: string; industryModules?: AuthUser['industry_modules']; deploymentProfile?: 'hospitality' | 'retail_preview' | 'combined'; name: string; role: string; designation: string; photoUrl: string; id: string; employeeId: string; employeeCode: string; branchId: string; branchName: string; departmentId: string; departmentName: string; isStaff: boolean; isSuperuser: boolean; permissions: string[] }

export type FormPreset = 'majorGroup' | 'itemGroup' | 'item'
interface FormTarget { entity: EntityKey; id: string | null; preset?: FormPreset; initialValues?: Row }
interface ConfirmTarget { entity: EntityKey; id: string; name: string }
interface DetailTarget { entity: EntityKey; id: string; from: string }
type WorkflowAlertTone = 'failure' | 'warning'
interface WorkflowAlert { title: string; message: string; tone: WorkflowAlertTone }
interface ItemCategoryFilter { id: string; name: string }

interface AppState {
  screen: Screen
  route: string
  navActive: string
  tab: Tab
  mode: Mode
  accentName: AccentName
  density: Density
  branchOpen: boolean
  settingsOpen: boolean
  currentBranch: string
  crumb: string
  searchTerm: string
  frontOfficeFocus: (FrontOfficeFocus & {route:string;scope:string}) | null
  itemCategoryFilter: ItemCategoryFilter | null
  form: FormTarget | null
  formSaving: boolean
  confirm: ConfirmTarget | null
  confirmBusy: boolean
  detail: DetailTarget | null
  reportId: string | null
  toast: string | null
  workflowAlert: WorkflowAlert | null
  apiStatus: ApiStatus
  apiSnapshotMode: SnapshotMode
  apiResourceStatus: Record<string,SnapshotResourceStatus>
  apiCoreSyncedAt: number | null
  apiRefreshing: boolean
  apiSyncedAt: number | null
  activeModule: ActiveModule
  apiMessage: string | null
  authMessage: string | null
  procurementDraftId: string | null
  inventoryDraftId: string | null
}

export interface AppContextValue extends AppState {
  user: User
  data: Record<EntityKey, Row[]>
  refreshData: () => Promise<void>
  consumeProcurementDraft: () => void
  consumeInventoryDraft: () => void
  // auth
  login: (username: string, password: string, remember?: boolean) => Promise<void>
  // navigation
  enterLaunch: () => void
  enterApp: () => void
  enterHR: () => void
  logout: () => void
  gotoModules: () => void
  navTo: (route: string, label: string, focus?: FrontOfficeFocus) => void
  consumeFrontOfficeFocus: () => void
  setTab: (tab: Tab) => void
  // appearance
  toggleMode: () => void
  setMode: (mode: Mode) => void
  setAccent: (accent: AccentName) => void
  setDensity: (density: Density) => void
  toggleBranch: () => void
  selectBranch: (branch: string) => void
  toggleSettings: () => void
  closePop: () => void
  // list / search
  setSearchTerm: (term: string) => void
  viewCategoryItems: (category: Row) => void
  clearItemCategoryFilter: () => void
  // forms + crud
  openCreate: (entity?: EntityKey, label?: string, preset?: FormPreset, initialValues?: Row) => void
  openEdit: (id: string, entity?: EntityKey, initialValues?: Row) => void
  closeForm: () => void
  saveForm: (values: Row) => Promise<void>
  requestDelete: (id: string) => void
  closeConfirm: () => void
  doDelete: () => void
  // detail / approvals
  openDetail: (entity: EntityKey, id: string, from: string) => void
  backFromDetail: () => void
  approveReq: (comments?: string) => void
  rejectReq: (comments: string) => void
  returnReq: (comments: string) => void
  // reports
  openReport: (id: string) => void
  backFromReport: () => void
  // toast
  showToast: (msg: string) => void
  closeToast: () => void
  showWorkflowAlert: (title: string, message: string, tone?: WorkflowAlertTone) => void
  closeWorkflowAlert: () => void
}

const AppContext = createContext<AppContextValue | null>(null)
const GUEST: User = { deploymentProfile:'hospitality', name: 'Guest', role: '—', designation: '', photoUrl: '', id: '', employeeId: '', employeeCode: '', branchId: '', branchName: '', departmentId: '', departmentName: '', isStaff: false, isSuperuser: false, permissions: [] }
const IDLE_TIMEOUT_MS = 30 * 60 * 1000
const SESSION_CHECK_INTERVAL_MS = 5 * 60 * 1000
const ACTIVITY_WRITE_INTERVAL_MS = 1000
const LAST_ACTIVITY_KEY = 'hms_last_activity'
const APPEARANCE_KEY = 'hms_appearance'

function toUser(user: AuthUser | null): User {
  return user
    ? { tenantId: user.tenant_id || '', industryModules: user.industry_modules, deploymentProfile: user.deployment_profile === 'combined' ? 'combined' : user.deployment_profile === 'retail_preview' ? 'retail_preview' : 'hospitality', name: user.name, role: user.role, designation: user.designation || '', photoUrl: user.photo_url || '', id: user.user_id || user.id, employeeId: user.employee_id || '', employeeCode: user.employee_code || '', branchId: user.branch_id || '', branchName: user.branch_name || '', departmentId: user.department_id || '', departmentName: user.department_name || '', isStaff: Boolean(user.is_staff), isSuperuser: Boolean(user.is_superuser), permissions: user.permissions || [] }
    : GUEST
}


function readAppearance(): { mode: Mode; accentName: AccentName; density: Density } {
  try {
    const saved = JSON.parse(localStorage.getItem(APPEARANCE_KEY) || '{}')
    return {
      mode: saved.mode === 'dark' ? 'dark' : 'light',
      accentName: saved.accentName || 'Emerald',
      density: saved.density === 'Compact' ? 'Compact' : 'Airy',
    }
  } catch {
    // A light operational canvas is the safest default for long hotel shifts,
    // printed-reference work and dense inventory tables. Existing users keep
    // their saved preference and can still switch to dark appearance.
    return { mode: 'light', accentName: 'Emerald', density: 'Airy' }
  }
}

function readLastActivity(): number {
  try {
    const value = Number(localStorage.getItem(LAST_ACTIVITY_KEY))
    return Number.isFinite(value) && value > 0 ? value : 0
  } catch {
    return 0
  }
}

function writeLastActivity(timestamp: number): void {
  try {
    localStorage.setItem(LAST_ACTIVITY_KEY, String(timestamp))
  } catch {
    /* storage unavailable */
  }
}

function clearLastActivity(): void {
  try {
    localStorage.removeItem(LAST_ACTIVITY_KEY)
  } catch {
    /* storage unavailable */
  }
}

const entityKeys: EntityKey[] = [
  'branches',
  'items',
  'categories',
  'uoms',
  'itemUnits',
  'locations',
  'suppliers',
  'supplierItems',
  'departments',
  'employees',
  'balances',
  'ledgers',
  'batches',
  'reorderRules',
  'storeRequisitions',
  'stockIssues',
  'storeReturns',
  'requisitions',
  'orders',
  'grns',
  'inspections',
  'supplierReturns',
]

function emptyData(): Record<EntityKey, Row[]> {
  return entityKeys.reduce((data, key) => {
    data[key] = []
    return data
  }, {} as Record<EntityKey, Row[]>)
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext)
  if (!ctx) throw new Error('useApp must be used within AppProvider')
  return ctx
}

export function AppProvider({ children }: { children: ReactNode }) {
  const dataRef = useRef<Record<EntityKey, Row[]>>(emptyData())
  const [dataVersion, forceTick] = useState(0)
  const bumpData = useCallback(() => forceTick((n) => n + 1), [])
  const didInitialSync = useRef(false)
  const refreshCoordinator=useRef(new RefreshCoordinator())
  const loadedGeneration=useRef<number|null>(null)
  const logoutRequest = useRef<Promise<void> | null>(null)
  const saveFormRequest = useRef<Promise<void> | null>(null)
  const deleteRequest = useRef<Promise<void> | null>(null)

  const storedUser = getStoredUser()
  const initialUser = toUser(storedUser)
  const identityRef=useRef<User|null>(storedUser?initialUser:null)
  const [user, setUser] = useState<User>(initialUser)
  const hasSession = Boolean(getToken() && storedUser)
  const initialLanding = operationsLandingFor(initialUser)
  const requestedRoute = typeof window !== 'undefined' ? routeFromPath(window.location.pathname) : null
  const initialRoute = hasSession && requestedRoute && canAccessRoute(initialUser, requestedRoute)
    ? requestedRoute : initialLanding.route
  const showInitialLaunchpad = hasSession && canSwitchModules(initialUser) && !requestedRoute

  const appearance = readAppearance()
  const [state, setState] = useState<AppState>({
    screen: hasSession ? (showInitialLaunchpad ? 'launchpad' : 'app') : 'login',
    route: initialRoute,
    navActive: initialRoute,
    tab: 'overview',
    mode: appearance.mode,
    accentName: appearance.accentName,
    density: appearance.density,
    branchOpen: false,
    settingsOpen: false,
    currentBranch: '',
    crumb: initialRoute === initialLanding.route ? initialLanding.crumb : labelForRoute(initialRoute),
    searchTerm: '',
    itemCategoryFilter: null,
    frontOfficeFocus: null,
    form: null,
    formSaving: false,
    confirm: null,
    confirmBusy: false,
    detail: null,
    reportId: null,
    toast: null,
    workflowAlert: null,
    apiStatus: 'idle',
    apiSnapshotMode:'none',apiResourceStatus:{},
    apiCoreSyncedAt:null,
    apiRefreshing:false,
    apiSyncedAt:null,
    activeModule: initialRoute.startsWith('hr-') ? 'hr' : 'operations',
    apiMessage: null,
    authMessage: null,
    procurementDraftId: null,
    inventoryDraftId: null,
  })

  const patch = useCallback((p: Partial<AppState>) => setState((s) => ({ ...s, ...p })), [])
  const routeRef=useRef(state.route);routeRef.current=state.route
  const needsShared=requiresSharedSnapshot(state.route)
  const lastWorkspacePath=useRef('')
  const canNavigate=useCallback((resume?:()=>void,requestId?:object)=>!systemDialogOpen()&&window.dispatchEvent(new CustomEvent('hotel:before-navigation',{cancelable:true,detail:{resume,requestId}})),[])
  const guardNavigation=useCallback((action:()=>void)=>{
    runGuardedNavigation(canNavigate,action,captureSessionGuard())
  },[canNavigate])

  useEffect(() => {
    if (state.screen !== 'app') return
    const nextPath = pathForRoute(state.route)
    if (!nextPath || window.location.pathname === nextPath) {lastWorkspacePath.current=window.location.pathname+window.location.search;return}
    // A semantic deep link can refer to a specific document. Preserve it
    // until the user changes workspaces instead of replacing it on mount.
    if (routeFromPath(window.location.pathname) === state.route) {lastWorkspacePath.current=window.location.pathname+window.location.search;return}
    const method = routeFromPath(window.location.pathname) ? 'pushState' : 'replaceState'
    window.history[method]({}, '', nextPath)
    lastWorkspacePath.current=nextPath
  }, [state.route, state.screen])

  useEffect(() => {
    const handlePopState = () => {
      const nextRoute = routeFromPath(window.location.pathname)
      if (!nextRoute || !canAccessRoute(user, nextRoute)) return
      const destination=window.location.pathname+window.location.search
      const valid=captureSessionGuard()
      const resume=()=>{
        if(window.location.pathname+window.location.search!==destination)window.history.pushState({},'',destination)
        lastWorkspacePath.current=destination
        setState((current) => ({
          ...current, screen: 'app', route: nextRoute,
          activeModule: nextRoute.startsWith('hr-') ? 'hr' : current.activeModule,
          navActive: nextRoute, crumb: labelForRoute(nextRoute),
          searchTerm: '', itemCategoryFilter: null, detail: null,
          form: null, confirm: null, reportId: null,
        }))
      }
      if(!runGuardedNavigation(canNavigate,resume,valid)){
        if(lastWorkspacePath.current)window.history.pushState({},'',lastWorkspacePath.current)
      }
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [user,canNavigate])

  const showToast = useCallback((msg: string) => {
    patch({ toast: msg, workflowAlert: null })
    // The notification centre should reflect new approvals and stock events
    // without waiting for its periodic poll. Only dispatch after confirmed success.
    window.dispatchEvent(new Event('hotel-workflow-updated'))
  }, [patch])

  const showWorkflowAlert = useCallback((title: string, message: string, tone: WorkflowAlertTone = 'failure') => {
    patch({ workflowAlert: { title, message, tone }, toast: null })
  }, [patch])

  const endSession = useCallback((authMessage: string | null = null) => {
    clearLastActivity()
    refreshCoordinator.current.reset()
    clearRegisterViews()
    loadedGeneration.current=null
    identityRef.current=null
    saveFormRequest.current=null;deleteRequest.current=null
    const request = apiLogout()
    logoutRequest.current = request
    void request.finally(() => {
      if (logoutRequest.current === request) logoutRequest.current = null
    })
    setUser(GUEST)
    didInitialSync.current = false
    dataRef.current = emptyData()
    setState((current) => ({
      ...current,
      screen: 'login',
      route: 'dashboard',
      navActive: 'dashboard',
      currentBranch: '',
      branchOpen: false,
      settingsOpen: false,
      form: null,
      formSaving: false,
      confirm: null,
      confirmBusy: false,
      detail: null,
      reportId: null,
      toast: null,
      workflowAlert: null,
      apiStatus: 'idle',
      apiSnapshotMode:'none',apiResourceStatus:{},
      apiCoreSyncedAt:null,
      apiRefreshing:false,
      apiSyncedAt:null,
      apiMessage: null,
      authMessage,
      procurementDraftId: null,
      inventoryDraftId: null,
    }))
  }, [])

  useEffect(() => {
    if (state.screen === 'login' || !getToken()) return

    const activeToken=getToken()
    const activeGeneration=getSessionGeneration()
    const stillActive=()=>activeToken===getToken()&&activeGeneration===getSessionGeneration()
    const reloadIfReplaced=()=>{if(!stillActive()){window.location.reload();return true}return false}
    let idleTimer: ReturnType<typeof setTimeout> | undefined
    let sessionCheckInFlight = false
    let lastActivityWrite = 0

    const expireSession = () => {
      if(!reloadIfReplaced())endSession(null)
    }

    const checkDeadline = () => {
      if(reloadIfReplaced())return
      const lastActivity = readLastActivity()
      if (!lastActivity || Date.now() - lastActivity >= IDLE_TIMEOUT_MS) {
        expireSession()
        return
      }
      clearTimeout(idleTimer)
      idleTimer = setTimeout(checkDeadline, IDLE_TIMEOUT_MS - (Date.now() - lastActivity))
    }

    const recordActivity = (event: Event) => {
      if (!event.isTrusted||reloadIfReplaced()) return
      const now = Date.now()
      const lastActivity = readLastActivity()
      if (lastActivity && now - lastActivity >= IDLE_TIMEOUT_MS) {
        expireSession()
        return
      }
      if (now - lastActivityWrite < ACTIVITY_WRITE_INTERVAL_MS) return
      lastActivityWrite = now
      writeLastActivity(now)
      clearTimeout(idleTimer)
      idleTimer = setTimeout(checkDeadline, IDLE_TIMEOUT_MS)
    }

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        checkDeadline()
        validateActiveSession()
      }
    }

    const handleStorage = (event: StorageEvent) => {
      // Never revoke a replacement credential installed by another tab.
      if(event.key===TOKEN_KEY||event.key===null){reloadIfReplaced();return}
      if(event.key===LAST_ACTIVITY_KEY&&event.newValue!==null)checkDeadline()
    }

    function validateActiveSession() {
      const lastActivity = readLastActivity()
      if (
        sessionCheckInFlight
        || reloadIfReplaced()
        || document.visibilityState !== 'visible'
        || !lastActivity
        || Date.now() - lastActivity >= IDLE_TIMEOUT_MS
      ) return

      sessionCheckInFlight = true
      const generation=getSessionGeneration(),token=getToken()
      void fetchCurrentUser()
        .then(identity=>{
          if(!stillActive())return
          const prior=identityRef.current
          if(prior&&!sameAuthority(prior,toUser(identity)))endSession('Your access or property assignment changed. Sign in again to continue.')
        })
        .catch((error) => {
          if (generation===getSessionGeneration()&&token===getToken()&&isUnauthorizedError(error)) {
            endSession('Your session is no longer valid. Sign in again, then retry your last action.')
          }
        })
        .finally(() => { sessionCheckInFlight = false })
    }

    if (!readLastActivity()) writeLastActivity(Date.now())
    checkDeadline()

    const activityEvents = ['pointerdown', 'pointermove', 'keydown', 'scroll', 'touchstart']
    activityEvents.forEach((eventName) => {
      window.addEventListener(eventName, recordActivity, { passive: true })
    })
    document.addEventListener('visibilitychange', handleVisibilityChange)
    window.addEventListener('storage', handleStorage)
    const sessionCheckTimer = window.setInterval(validateActiveSession, SESSION_CHECK_INTERVAL_MS)
    if(state.screen==='launchpad')validateActiveSession()

    return () => {
      clearTimeout(idleTimer)
      window.clearInterval(sessionCheckTimer)
      activityEvents.forEach((eventName) => {
        window.removeEventListener(eventName, recordActivity)
      })
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      window.removeEventListener('storage', handleStorage)
    }
  }, [endSession, state.screen])

  const applyBackendData = useCallback((incoming: Partial<Record<EntityKey, Row[]>>,identity:User) => {
    const next = emptyData()
    entityKeys.forEach((key) => {
      next[key] = incoming[key] || []
    })
    dataRef.current = next
    setState((current) => {
      const backendBranches = next.branches || []
      const branchExists = backendBranches.some((branch) => branch.name === current.currentBranch)
      const employeeBranch = backendBranches.find((branch) =>
        (identity.branchId && String(branch.id) === identity.branchId) ||
        (identity.branchName && branch.name === identity.branchName),
      )
      const branchScopedEntities: EntityKey[] = [
        'locations', 'employees', 'balances', 'ledgers', 'batches', 'reorderRules',
        'storeRequisitions', 'stockIssues', 'storeReturns', 'requisitions', 'orders',
        'grns', 'inspections', 'supplierReturns',
      ]
      const busiestBranch = backendBranches
        .map((branch) => ({
          branch,
          records: branchScopedEntities.reduce(
            (total, entity) => total + (next[entity] || []).filter((row) => String(row.branchId || '') === String(branch.id)).length,
            0,
          ),
        }))
        .sort((left, right) => right.records - left.records)[0]?.branch
      return {
        ...current,
        currentBranch: branchExists
          ? current.currentBranch
          : String(employeeBranch?.name || busiestBranch?.name || backendBranches[0]?.name || ''),
      }
    })
    bumpData()
  }, [bumpData])

  const refreshData = useCallback((silent = false):Promise<void> => {
    const token=getToken(),generation=getSessionGeneration()
    if(!token)return Promise.resolve()
    const current=()=>token===getToken()&&generation===getSessionGeneration()
    return refreshCoordinator.current.request(async()=>{
      if(!current())return
      let hasSnapshot=loadedGeneration.current===generation
      let core:Awaited<ReturnType<typeof fetchWorkspaceCore>>|null=null
      let verified:User|null=null
      patch(hasSnapshot?{apiRefreshing:true}:{apiStatus:'loading',apiRefreshing:true,apiMessage:null})
      try{
        const authenticatedIdentity=await fetchCurrentUser()
        const authenticatedUser=toUser(authenticatedIdentity)
        if(!current())return
        const prior=identityRef.current
        if(prior&&!sameAuthority(prior,authenticatedUser)){
          clearRegisterViews();loadedGeneration.current=null;hasSnapshot=false
          dataRef.current=emptyData();bumpData()
          patch({apiStatus:'loading',apiSnapshotMode:'none',apiResourceStatus:{},apiCoreSyncedAt:null,apiSyncedAt:null,currentBranch:'',form:null,confirm:null,detail:null})
        }
        identityRef.current=authenticatedUser
        setUser(old=>JSON.stringify(old)===JSON.stringify(authenticatedUser)?old:authenticatedUser)
        core=await fetchWorkspaceCore()
        if(!current())return
        verified=authenticatedUser
        const before=JSON.stringify(dataRef.current.branches.map(r=>String(r.id)).sort())
        const after=JSON.stringify(core.branches.map(r=>String(r.id)).sort())
        if(hasSnapshot&&before!==after){
          loadedGeneration.current=null;hasSnapshot=false;clearRegisterViews()
        }
        if(!hasSnapshot){
          applyBackendData({branches:core.branches},authenticatedUser)
          patch({apiSnapshotMode:'core',apiResourceStatus:{},apiSyncedAt:null,apiCoreSyncedAt:Date.now()})
        }else patch({apiCoreSyncedAt:Date.now()})
        // Only independently audited routes skip the broad legacy snapshot.
        // Their data and errors remain owned by their own authorized API calls.
        if(!requiresSharedSnapshot(routeRef.current)){
          loadedGeneration.current=null
          applyBackendData({branches:core.branches},authenticatedUser)
          patch({apiStatus:'idle',apiSnapshotMode:'core',apiResourceStatus:{},apiMessage:null,apiSyncedAt:null,apiRefreshing:false})
          return
        }
        const result=await fetchBackendData(core,authenticatedIdentity)
        if(!current())return
        applyBackendData(result.data,authenticatedUser)
        loadedGeneration.current=generation
        const rowsLoaded=Object.values(result.data).reduce((sum,rows)=>sum+(rows?.length||0),0)
        patch({apiStatus:'live',apiSnapshotMode:'full',apiResourceStatus:result.availability,apiMessage:`Backend connected; ${rowsLoaded} accessible records loaded`,apiSyncedAt:Date.now(),apiRefreshing:false})
      }catch(error){
        if(!current())return
        const message=errorMessage(error)
        if(isUnauthorizedError(error)||/\b401\b|session is no longer valid/i.test(message)){
          endSession('Your session is no longer valid. Sign in again, then retry your last action.')
          return
        }
        loadedGeneration.current=null
        if(core&&verified){
          // Keep only freshly confirmed identity/property context. Never keep
          // partial business records or fabricate a zero financial balance.
          applyBackendData({branches:core.branches},verified)
          patch({apiStatus:'offline',apiSnapshotMode:'core',apiResourceStatus:{},apiMessage:message,apiSyncedAt:null,apiRefreshing:false})
        }else{
          dataRef.current=emptyData();bumpData()
          patch({apiStatus:'offline',apiSnapshotMode:'none',apiResourceStatus:{},apiCoreSyncedAt:null,apiMessage:message,apiSyncedAt:null,apiRefreshing:false,currentBranch:''})
          if(!silent)showWorkflowAlert('Backend unavailable',message)
        }
      }
    })
  }, [applyBackendData,bumpData,endSession,patch,showWorkflowAlert])

  useEffect(()=>{
    if(state.screen!=='app')return
    if(!didInitialSync.current){
      didInitialSync.current=true
      void refreshData(true)
    }else if(needsShared&&loadedGeneration.current!==getSessionGeneration()){
      void refreshData(true)
    }
  },[refreshData,state.screen,needsShared])

  const saveForm = useCallback((values: Row): Promise<void> => {
    if (saveFormRequest.current) return saveFormRequest.current
    const target = state.form
    if (!target) return Promise.resolve()
    const row = target.id
      ? dataRef.current[target.entity].find((record) => record.id === target.id)
      : null
    const backendId = target.id ? String(row?.apiId || target.id) : null
    const recordName = cfg[target.entity].singular || 'Record'
    const current=captureSessionGuard()
    patch({ formSaving: true })
    let request: Promise<void>
    request = saveBackendRecord(target.entity, backendId, values, dataRef.current)
      .then(async (saved) => {
        if(!current())return
        await refreshData(true)
        if(!current())return
        const continueToProcurementLines = (
          !target.id
          && target.entity === 'requisitions'
          && canAccessRoute(user, 'workflow-procure')
        )
        const continueToInventoryLines = (
          !target.id
          && target.entity === 'storeRequisitions'
        )
        if (continueToProcurementLines) {
          patch({
            form: null,
            route: 'workflow-procure',
            navActive: 'workflow-procure',
            crumb: 'Add requisition articles',
            procurementDraftId: String(saved.id || ''),
          })
        } else if (continueToInventoryLines) {
          patch({
            form: null,
            route: 'workflow-stores',
            navActive: 'workflow-stores',
            crumb: 'Add requested articles',
            inventoryDraftId: String(saved.id || saved.apiId || ''),
          })
        } else {
          patch({ form: null })
        }
        showToast(!target.id&&target.entity==='employees'&&values.requestedAccessRole?'Employee registered; access request submitted for IT review':target.id ? `${recordName} updated successfully` : `${recordName} created successfully`)
      })
      .catch((error) => {
        if(!current())return
        if (isUnauthorizedError(error)) {
          endSession('Your session is no longer valid. Sign in again, then retry your last action.')
          return
        }
        showWorkflowAlert(
          target.id ? `${recordName} update failed` : `${recordName} creation failed`,
          errorMessage(error),
        )
      })
      .finally(() => {
        if (saveFormRequest.current === request) saveFormRequest.current = null
        if(current())patch({ formSaving: false })
      })
    saveFormRequest.current = request
    return request
  }, [endSession, patch, refreshData, showToast, showWorkflowAlert, state.form, user])

  const doDelete = useCallback(() => {
    const target = state.confirm
    if (!target || deleteRequest.current) return
    const row = dataRef.current[target.entity].find((record) => record.id === target.id)
    const backendId = String(row?.apiId || target.id)
    const recordName = cfg[target.entity].singular || 'Record'
    const current=captureSessionGuard()
    patch({ confirmBusy: true })
    const request = deleteBackendRecord(target.entity, backendId)
      .then(async () => {
        if(!current())return
        // The server has accepted deletion. Refresh failures are not deletion
        // failures; do not invite the operator to repeat an irreversible action.
        patch({ confirm: null })
        showToast(`${recordName} deleted successfully`)
        try {
          await refreshData(true)
        } catch {
          if(current())showWorkflowAlert('Refresh required', 'The record was deleted, but the list could not refresh. Reload the workspace before continuing.', 'warning')
        }
      })
      .catch((error) => {
        // Leave the confirmation available so the operator can review the
        // backend reason or cancel. No success is shown on a rejected DELETE.
        if(current())showWorkflowAlert(`${recordName} could not be deleted`, errorMessage(error))
      })
      .finally(() => {
        if(deleteRequest.current===request)deleteRequest.current = null
        if(current())patch({ confirmBusy: false })
      })
    deleteRequest.current = request
  }, [patch, refreshData, showToast, showWorkflowAlert, state.confirm])

  const approveReq = useCallback((comments = '') => {
    const target = state.detail
    if (!target) return
    const row = dataRef.current.requisitions.find((record) => record.id === target.id)
    const backendId = String(row?.apiId || target.id)
    const current=captureSessionGuard()
    void decideRequisition(backendId, 'approve', comments)
      .then(async () => {
        if(!current())return
        await refreshData(true)
        if(!current())return
        patch({ route: target.from || 'approvals', detail: null })
        showToast(`Requisition ${target.id} approved`)
      })
      .catch((error) => {if(current())showWorkflowAlert('Approval blocked', errorMessage(error))})
  }, [patch, refreshData, showToast, showWorkflowAlert, state.detail])

  const rejectReq = useCallback((comments: string) => {
    const target = state.detail
    if (!target) return
    const row = dataRef.current.requisitions.find((record) => record.id === target.id)
    const backendId = String(row?.apiId || target.id)
    const current=captureSessionGuard()
    void decideRequisition(backendId, 'reject', comments)
      .then(async () => {
        if(!current())return
        await refreshData(true)
        if(!current())return
        patch({ route: target.from || 'approvals', detail: null })
        showToast(`Requisition ${target.id} rejected`)
      })
      .catch((error) => {if(current())showWorkflowAlert('Rejection blocked', errorMessage(error))})
  }, [patch, refreshData, showToast, showWorkflowAlert, state.detail])

  const returnReq = useCallback((comments: string) => {
    const target = state.detail
    if (!target) return
    const row = dataRef.current.requisitions.find((record) => record.id === target.id)
    const backendId = String(row?.apiId || target.id)
    const current=captureSessionGuard()
    void decideRequisition(backendId, 'return-for-correction', comments)
      .then(async () => {
        if(!current())return
        await refreshData(true)
        if(!current())return
        patch({ route: target.from || 'approvals', detail: null })
        showToast(`Requisition ${target.id} returned for correction`)
      })
      .catch((error) => {if(current())showWorkflowAlert('Return blocked', errorMessage(error))})
  }, [patch, refreshData, showToast, showWorkflowAlert, state.detail])

  const requestDelete = useCallback((id: string) => {
    setState((s) => {
      const row = dataRef.current[s.route as EntityKey]?.find((x) => x.id === id)
      if (s.confirmBusy) return s
      return { ...s, confirm: { entity: s.route as EntityKey, id, name: (row && (row.name || row.id)) || id } }
    })
  }, [])

  const scopedData = useMemo(() => {
    if (!state.currentBranch) return dataRef.current
    const selected = dataRef.current.branches.find((branch) => branch.name === state.currentBranch)
    const branchId = String(selected?.id || '')
    if (!branchId) return dataRef.current
    const scoped = { ...dataRef.current }
    const branchEntities: EntityKey[] = [
      'locations', 'employees', 'balances', 'ledgers', 'batches', 'reorderRules',
      'storeRequisitions', 'stockIssues', 'storeReturns', 'requisitions', 'orders',
      'grns', 'inspections', 'supplierReturns',
    ]
    branchEntities.forEach((entity) => {
      scoped[entity] = dataRef.current[entity].filter((row) => String(row.branchId || '') === branchId)
    })
    return scoped
  }, [dataVersion, state.currentBranch])

  useEffect(() => {
    try { localStorage.setItem(APPEARANCE_KEY, JSON.stringify({ mode: state.mode, accentName: state.accentName, density: state.density })) } catch { /* ignore */ }
    document.documentElement.dataset.theme = state.mode
    document.documentElement.style.colorScheme = state.mode
  }, [state.mode, state.accentName, state.density])

  const value = useMemo<AppContextValue>(() => ({
    ...state,
    user,
    data: scopedData,
    refreshData: () => refreshData(),
    login: async (username: string, password: string, remember = true) => {
      if (logoutRequest.current) await logoutRequest.current
      const authed = await apiLogin(username, password, remember)
      const signedInUser = toUser(authed)
      refreshCoordinator.current.reset()
      clearRegisterViews()
      loadedGeneration.current=null
      identityRef.current=signedInUser
      dataRef.current=emptyData();bumpData()
      writeLastActivity(Date.now())
      setUser(signedInUser)
      didInitialSync.current = false
      const landing = operationsLandingFor(signedInUser)
      const requested = routeFromPath(window.location.pathname)
      const destination = requested && canAccessRoute(signedInUser, requested) ? requested : landing.route
      patch({
        screen: canSwitchModules(signedInUser) && !requested ? 'launchpad' : 'app',
        activeModule: destination.startsWith('hr-') ? 'hr' : 'operations',
        route: destination,
        navActive: destination,
        crumb: destination === landing.route ? landing.crumb : labelForRoute(destination),
        branchOpen: false,
        settingsOpen: false,
        toast: null,
        workflowAlert: null,
        authMessage: null,
        apiStatus:'idle',apiSnapshotMode:'none',apiResourceStatus:{},apiCoreSyncedAt:null,apiSyncedAt:null,apiRefreshing:false,apiMessage:null,currentBranch:'',
      })
    },
    enterLaunch: () => guardNavigation(() => {
      const landing = operationsLandingFor(user)
      patch(canSwitchModules(user)
        ? { screen: 'launchpad', branchOpen: false, settingsOpen: false,form:null,confirm:null,detail:null }
        : { screen: 'app', activeModule: landing.route.startsWith('hr-') ? 'hr' : 'operations', route: landing.route, navActive: landing.route, crumb: landing.crumb, branchOpen: false, settingsOpen: false,form:null,confirm:null,detail:null })
    }),
    enterApp: () => guardNavigation(() => {
      const landing = operationsLandingFor(user)
      patch({ screen: 'app', activeModule: landing.route.startsWith('hr-') ? 'hr' : 'operations', route: landing.route, navActive: landing.route, crumb: landing.crumb,form:null,confirm:null,detail:null })
    }),
    enterHR: () => guardNavigation(() => {
      if (!canAccessModule(user, 'hr')) {
        showWorkflowAlert('Access restricted', `Human Resources is not part of the ${user.role} role.`, 'warning')
        return
      }
      patch({ screen: 'app', activeModule: 'hr', route: 'hr-dashboard', navActive: 'hr-dashboard', crumb: 'People overview',form:null,confirm:null,detail:null })
    }),
    logout: () => guardNavigation(()=>{endSession()}),
    gotoModules: () => guardNavigation(() => {
      if (canSwitchModules(user)) {
        patch({ screen: 'launchpad',form:null,confirm:null,detail:null })
        return
      }
      const landing = operationsLandingFor(user)
      patch({ screen: 'app', activeModule: landing.route.startsWith('hr-') ? 'hr' : 'operations', route: landing.route, navActive: landing.route, crumb: landing.crumb,form:null,confirm:null,detail:null })
    }),
    consumeFrontOfficeFocus: () => patch({frontOfficeFocus:null}),
    navTo: (route, label, focus) => {
      if(route===state.route)return
      guardNavigation(()=>{
      if (!canAccessRoute(user, route)) {
        showWorkflowAlert('Access restricted', `${label || 'This area'} is not available to the ${user.role} role.`, 'warning')
        return
      }
      patch({ route, navActive: route, crumb: label || '', searchTerm: '', itemCategoryFilter: null, detail: null,form:null,confirm:null,frontOfficeFocus:focus?{...focus,route,scope:[getSessionGeneration(),user.id,user.branchId,state.currentBranch].join('|')}:null })
      })
    },
    setTab: (tab) => patch({ tab }),
    toggleMode: () => setState((s) => ({ ...s, mode: s.mode === 'dark' ? 'light' : 'dark' })),
    setMode: (mode) => patch({ mode }),
    setAccent: (accentName) => patch({ accentName }),
    setDensity: (density) => patch({ density }),
    toggleBranch: () => setState((s) => ({ ...s, branchOpen: !s.branchOpen, settingsOpen: false })),
    selectBranch: (currentBranch) => { if(currentBranch===state.currentBranch){patch({branchOpen:false});return} guardNavigation(()=>patch({currentBranch,branchOpen:false,form:null,confirm:null,detail:null,searchTerm:'',itemCategoryFilter:null})) },
    toggleSettings: () => setState((s) => ({ ...s, settingsOpen: !s.settingsOpen, branchOpen: false })),
    closePop: () => patch({ branchOpen: false, settingsOpen: false }),
    setSearchTerm: (searchTerm) => patch({ searchTerm }),
    viewCategoryItems: (category) => guardNavigation(()=>patch({
      route: 'items',
      navActive: 'items',
      crumb: 'Article catalogue',
      searchTerm: '',
      itemCategoryFilter: { id: String(category.id), name: String(category.name || 'Category') },
      detail: null,form:null,confirm:null,
    })),
    clearItemCategoryFilter: () => patch({ itemCategoryFilter: null }),
    consumeProcurementDraft: () => patch({ procurementDraftId: null }),
    consumeInventoryDraft: () => patch({ inventoryDraftId: null }),
    openCreate: (entity, label, preset, initialValues) => guardNavigation(()=>{
      const target = (typeof entity === 'string' ? entity : state.route) as EntityKey
      const next: Partial<AppState> = {
        form: { entity: target, id: null, preset, initialValues },
        branchOpen: false,
        settingsOpen: false,
      }
      if (typeof entity === 'string') {
        next.route = target
        next.navActive = target
        next.crumb = label || cfg[target]?.title || ''
        next.searchTerm = ''
        next.detail = null
      }
      patch(next)
    }),
    openEdit: (id, entity, initialValues) => guardNavigation(()=>patch({form:{entity:entity||state.route as EntityKey,id,initialValues}})),
    closeForm: () => patch({ form: null }),
    saveForm,
    requestDelete,
    closeConfirm: () => { if (!deleteRequest.current) patch({ confirm: null }) },
    doDelete,
    openDetail: (entity, id, from) => guardNavigation(()=>patch({route:'detail',detail:{entity,id,from},form:null,confirm:null})),
    backFromDetail: () => guardNavigation(()=>patch({route:(state.detail&&state.detail.from)||'requisitions',detail:null,form:null,confirm:null})),
    approveReq,
    rejectReq,
    returnReq,
    openReport: (reportId) => {
      if (!canViewReport(user, reportId)) {
        showWorkflowAlert('Report access restricted', `This report is not available to the ${user.role} role.`, 'warning')
        return
      }
      guardNavigation(()=>patch({route:'reportview',reportId,form:null,confirm:null}))
    },
    backFromReport: () => guardNavigation(()=>patch({route:'reports',reportId:null,form:null,confirm:null})),
    showToast,
    closeToast: () => patch({ toast: null }),
    showWorkflowAlert,
    closeWorkflowAlert: () => patch({ workflowAlert: null }),
  }), [state, user, scopedData, refreshData, patch, endSession, saveForm, requestDelete, doDelete, approveReq, rejectReq, returnReq, showToast, showWorkflowAlert,guardNavigation])

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}
