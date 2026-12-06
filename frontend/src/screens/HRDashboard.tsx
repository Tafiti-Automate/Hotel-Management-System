import OverviewAnalytics from '../components/OverviewAnalytics'
import { Icon } from '../components/Icon'
import { Avatar } from '../components/Avatar'
import { useApp } from '../state/AppContext'
import { canAccessRoute } from '../lib/access'

export default function HRDashboard() {
  const app=useApp()
  const allowed=(route:string)=>canAccessRoute(app.user,route)
  const canRegister=allowed('employees')&&app.user.permissions.includes('employees.add_employee')
  const canEdit=allowed('employees')&&app.user.permissions.includes('employees.change_employee')
  const canCreateDepartment=allowed('departments')&&app.user.permissions.includes('departments.add_department')
  const hr=['hr manager','payroll officer'].includes(app.user.role.trim().toLowerCase())
  const employees=app.data.employees, departments=app.data.departments
  const active=employees.filter(e=>e.status==='Active').length
  const recent=[...employees].sort((a,b)=>String(b.dateJoined||'').localeCompare(String(a.dateJoined||''))).slice(0,6)
  const live=app.apiStatus==='live'
  const tasks=[
    {title:'Register employee',description:'Personal details, employment and optional access request',icon:'person_add',allowed:canRegister,action:()=>app.openCreate('employees','Employee management')},
    {title:'Record daily attendance',description:'Select staff, work date, hours and overtime',icon:'fact_check',allowed:hr&&allowed('hr-attendance')&&app.user.permissions.includes('employees.add_attendancerecord'),action:()=>app.navTo('hr-attendance','Daily attendance')},
    {title:'Set salary & prepare payroll',description:'Basic salary, NSSF, bank details and monthly payroll',icon:'payments',allowed:hr&&allowed('hr-payroll'),action:()=>app.navTo('hr-payroll','Payroll management')},
    {title:'Record leave',description:'Leave dates, reason and independent review',icon:'event_available',allowed:hr&&allowed('hr-leave')&&app.user.permissions.includes('employees.add_leaverequest'),action:()=>app.navTo('hr-leave','Leave management')},
    {title:'Allowances & deductions',description:'Record earnings and payroll adjustments',icon:'tune',allowed:hr&&allowed('hr-affectors'),action:()=>app.navTo('hr-affectors','Allowances & deductions')},
    {title:'Record salary advance',description:'Amount, repayment terms and approval',icon:'account_balance_wallet',allowed:hr&&allowed('hr-advances'),action:()=>app.navTo('hr-advances','Salary advances')},
    {title:'Create shift template',description:'Working hours and unpaid breaks',icon:'schedule',allowed:hr&&allowed('hr-shifts')&&app.user.permissions.includes('employees.add_shifttemplate'),action:()=>app.navTo('hr-shifts','Shift templates')},
    {title:'Upload personnel documents',description:'Contracts and other employee records',icon:'folder_open',allowed:hr&&allowed('hr-documents')&&app.user.permissions.includes('employees.add_employeedocument'),action:()=>app.navTo('hr-documents','Employee documents')},
    {title:'Add department',description:'Organize the hotel workforce',icon:'account_tree',allowed:canCreateDepartment,action:()=>app.openCreate('departments','Departments')},
    {title:'Review access requests',description:'Track employee requests for system access',icon:'verified_user',allowed:allowed('employee-access-requests'),action:()=>app.navTo('employee-access-requests','Employee access requests')},
  ].filter(t=>t.allowed)
  return <div className="enterprise-workspace hr-dashboard hr-operations">
    <header className="hro-heading"><div><p className="hro-eyebrow">Human resources / Operations</p><h1>HR Operations Centre</h1><p>Register staff, record daily information and prepare payroll from one workspace.</p></div>{canRegister&&<button className="hro-primary" onClick={()=>app.openCreate('employees','Employee management')}><Icon name="person_add" size={20}/>Register employee</button>}</header>
    <div className="hro-metrics" aria-label="Workforce summary">{[{label:'Employees',value:employees.length,icon:'groups'},{label:'Active employees',value:active,icon:'verified_user'},{label:'Departments',value:departments.length,icon:'account_tree'},{label:'Inactive profiles',value:employees.length-active,icon:'person_off'}].map(m=><article key={m.label}><span><Icon name={m.icon} size={20}/>{m.label}</span><strong>{live?m.value:'—'}</strong></article>)}</div>
    {!live&&<p className="hro-note" role="status">Workforce figures are unavailable until the live connection is restored.</p>}
    <section className="hro-panel"><header><h2>Record information</h2><p>Choose the task you want to complete. Available actions depend on your role.</p></header><div className="hro-actions">{tasks.map(t=><button key={t.title} type="button" onClick={t.action}><span className="hro-icon"><Icon name={t.icon} size={22}/></span><span><strong>{t.title}</strong><small>{t.description}</small></span><Icon name="chevron_right" size={20}/></button>)}{!tasks.length&&<p className="hro-note">No data-entry actions are assigned to your role.</p>}</div></section>
    {hr&&allowed('hr-payroll')&&<section className="hro-panel"><header><h2>How monthly payroll works</h2><p>Follow the sequence below. Independent approval is required; this is a guide, not a completion indicator.</p></header><div className="hro-steps">{['Register employees','Set salary profiles','Record & approve attendance','Calculate & submit payroll','Finance approves & posts'].map((label,i)=><div key={label}><span>{i+1}</span><strong>{label}</strong></div>)}</div></section>}
    {allowed('employees')&&<section className="hro-panel"><header className="hro-register-heading"><div><h2>Recent employee records</h2><p>Employment details and access status</p></div><button className="hro-secondary" type="button" onClick={()=>app.navTo('employees','Employee management')}>View directory</button></header><div className="hro-recent">{recent.map(e=><button type="button" key={e.id} onClick={()=>{app.navTo('employees','Employee management');if(canEdit)app.openEdit(e.id,'employees')}}><Avatar src={String(e.photo||'')} name={String(e.name||'Employee')} size={40}/><span><strong>{e.name}</strong><small>{e.employeeCode||'Employee profile'}</small></span><span><strong>{e.designation||'No job title'}</strong><small>{e.department||'Unassigned'}</small></span><span className="hro-status">{e.status}</span></button>)}{!recent.length&&<p className="hro-note">{live?'No employees registered yet.':'Employee records are unavailable.'}</p>}</div></section>}
    <OverviewAnalytics title="Workforce analytics" scope={String(app.user.id)} ready={live} dateLabel="Employee joining date" groups={Array.from(new Set(employees.map(e=>String(e.department||'Unassigned')))).map(label=>({label,rows:employees.filter(e=>String(e.department||'Unassigned')===label).map(e=>({...e,analytics_date:e.dateJoined}))}))}/>
  </div>
}
