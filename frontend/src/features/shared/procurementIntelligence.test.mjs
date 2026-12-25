import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {canAccessRoute} from '../../lib/access.ts'
import {labelForRoute,pathForRoute,routeFromPath} from '../../lib/navigation.ts'
import {requiresSharedSnapshot,workspaceAvailable} from './workspaceIsolation.ts'
import {currencyText,defaultIntelligenceFilters,metricText,priceReview,reportQuery,supplierPayload,validateIntelligenceFilters,workflowPayload} from './procurementIntelligence.ts'

const route='procurement-intelligence'
const date='2026-12-25'
const filters={dateFrom:'2026-11-26',dateTo:date,threshold:'10'}
const hotel={role:'Cost Controller',isSuperuser:false,permissions:[],branchId:'hotel',employeeId:'employee',deploymentProfile:'combined',industryModules:['core','hospitality']}
const market={...hotel,branchId:'market',industryModules:['core','retail_catalogue','retail_analytics']}
test('Intelligence centre is a branch-assigned read-only workspace for the intended roles only',()=>{
  for(const workspace of [hotel,market])for(const role of ['Cost Controller','Procurement Manager']){
    assert.equal(canAccessRoute({...workspace,role},route),true)
    assert.equal(canAccessRoute({...workspace,role,branchId:''},route),false)
    assert.equal(canAccessRoute({...workspace,role,employeeId:''},route),false)
    assert.equal(canAccessRoute({...workspace,role,isSuperuser:true},route),false)
    assert.equal(canAccessRoute({...workspace,role,industryModules:[]},route),false)
  }
  for(const role of ['Procurement Officer','General Manager','Financial Manager','System Administrator','Store Keeper','Cashier','Receiving Clerk','HR Manager']){
    assert.equal(canAccessRoute({...hotel,role},route),false)
    assert.equal(canAccessRoute({...market,role},route),false)
  }
  assert.equal(pathForRoute(route),'/reports/procurement-intelligence')
  assert.equal(routeFromPath('/reports/procurement-intelligence'),route)
  assert.equal(labelForRoute(route),'Procurement Intelligence Centre')
  assert.equal(requiresSharedSnapshot(route),false)
  assert.equal(workspaceAvailable(route,'core'),true)
  assert.equal(workspaceAvailable(route,'none'),false)
})
test('Filter dates use inclusive 30 days by default, valid calendar dates and bounded threshold',()=>{
  assert.deepEqual(defaultIntelligenceFilters(date),filters)
  assert.equal(validateIntelligenceFilters(filters,date),null)
  assert.equal(validateIntelligenceFilters({...filters,dateFrom:'2025-12-25'},date),null)
  assert.match(validateIntelligenceFilters({...filters,dateFrom:'2025-12-24'},date),/366 days/)
  assert.match(validateIntelligenceFilters({...filters,dateFrom:'2026-02-30'},date),/valid/)
  assert.match(validateIntelligenceFilters({...filters,dateTo:'2026-12-26'},date),/no later/)
  assert.match(validateIntelligenceFilters({...filters,dateFrom:'2026-12-25',dateTo:'2026-12-24'},date),/ordered/)
  for(const threshold of ['','NaN','-1','100.1','1e1','5.001'])assert.match(validateIntelligenceFilters({...filters,threshold},date),/0 to 100/)
  for(const threshold of ['0','10.25','100'])assert.equal(validateIntelligenceFilters({...filters,threshold},date),null)
  assert.equal(reportQuery(filters,true),'date_from=2026-11-26&date_to=2026-12-25&threshold_pct=10')
  assert.equal(reportQuery(filters,false),'date_from=2026-11-26&date_to=2026-12-25')
})
test('Unknown evidence never looks like zero, and currency / base unit digits stay distinct',()=>{
  assert.equal(metricText(null,'%'),'Not recorded')
  assert.equal(metricText(0,'%'),'0%')
  assert.equal(currencyText('12345678901234.1234','UGX'),'UGX 12,345,678,901,234.1234')
  assert.equal(currencyText('100.00','USD'),'USD 100.00')
  assert.equal(currencyText('0.00','UGX'),'UGX 0.00')
  assert.equal(currencyText(null,'UGX'),'Not recorded')
  assert.equal(currencyText('100.00','UNSPECIFIED'),'Not recorded')
  assert.equal(priceReview({change_pct:null,flagged:null},10).label,'No comparable evidence')
  assert.equal(priceReview({change_pct:'10',flagged:true},10).tone,'warn')
  assert.equal(priceReview({change_pct:'10',flagged:false},10).tone,'neutral')
  assert.equal(priceReview({change_pct:'-20'},10).label,'Price fell')
  assert.equal(priceReview({change_pct:'0'},0).label,'No increase')
})
test('A malformed or stale response cannot be interpreted as an empty successful report',()=>{
  const supplier={start_date:filters.dateFrom,end_date:date,threshold_pct:'10',summary:{},suppliers:[],price_changes:[],quote_variances:[],notes:[]}
  assert.deepEqual(supplierPayload(supplier,filters),supplier)
  for(const bad of [{...supplier,end_date:'2026-12-24'},{...supplier,quote_variances:null},{...supplier,threshold_pct:'20'},null]){
    assert.throws(()=>supplierPayload(bad,filters),/could not be confirmed/)
  }
  const workflow={start_date:filters.dateFrom,end_date:date,as_of:date,bottlenecks:[],spend:{by_department:[],by_supplier:[],by_period:[],by_currency:[],missing_line_costs:0},notes:[]}
  assert.deepEqual(workflowPayload(workflow,filters),workflow)
  assert.throws(()=>workflowPayload({...workflow,spend:{...workflow.spend,by_currency:null}},filters),/could not be confirmed/)
})
test('Actual UI menu, authenticated semantic guard and data reads are connected, no mutations',()=>{
  const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
  const sidebar=read('../../components/Sidebar.tsx'),shell=read('../../screens/AppShell.tsx'),screen=read('../../screens/ProcurementIntelligenceCentre.tsx'),report=read('../../screens/Reports.tsx'),session=read('../../lib/serverSession.ts')
  const costNav=sidebar.slice(sidebar.indexOf("  'cost controller': ["),sidebar.indexOf("  'procurement manager': ["))
  const buyerNav=sidebar.slice(sidebar.indexOf("  'procurement manager': ["),sidebar.indexOf("  'procurement officer': ["))
  assert.match(costNav,/route: 'procurement-intelligence'/)
  assert.match(buyerNav,/route: 'procurement-intelligence'/)
  assert.match(shell,/route === 'procurement-intelligence'\) content = <ProcurementIntelligenceCentre/)
  assert.match(report,/canAccessRoute\(app.user,'procurement-intelligence'\)/)
  assert.match(session,/branchId: identity.branch_id/)
  assert.match(session,/employeeId: identity.employee_id/)
  assert.match(screen,/readBackendPayload<unknown>\('reports\/procurement-intelligence\/suppliers\//)
  assert.match(screen,/readBackendPayload<unknown>\('reports\/procurement-intelligence\/workflow\//)
  assert.match(screen,/captureSessionGuard\(\)/)
  assert.match(screen,/active&&stillSession\(\)/)
  assert.match(screen,/workspaceScope\(getSessionGeneration\(\),app.user,app.currentBranch,route\)/)
  assert.match(screen,/canViewReport\(app.user,report\)/)
  assert.doesNotMatch(screen,/createBackendRecord|runBackendAction|updateBackendRecord|deleteBackendRecord/)
})
