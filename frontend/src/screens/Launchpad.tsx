import { useApp } from '../state/AppContext'
import {useProductBrand} from '../state/ProductBrandContext'
import { Icon } from '../components/Icon'
import { Avatar } from '../components/Avatar'
import { canAccessModule } from '../lib/access'
import { retailWorkspaceTheme } from '../lib/industryModules'

export default function Launchpad() {
  const brand=useProductBrand()
  const app = useApp()
  const retail = retailWorkspaceTheme(app.user,app.route)
  const modules = [
    {
      module: 'operations' as const,
      title: retail ? 'Retail Operations' : 'Business Operations',
      description: retail ? 'Sales, product catalogue, inventory, procurement and financial reporting.' : 'Procurement, stores, inventory, suppliers, finance and operational reporting.',
      meta: retail ? ['Retail', 'Inventory', 'Finance'] : ['Procurement', 'Stores', 'Finance'],
      icon: 'inventory_2',
      action: app.enterApp,
    },
    {
      module: 'hr' as const,
      title: 'Human Resources',
      description: 'Employees, departments, staff administration and account access.',
      meta: ['Employees', 'Departments', 'Access'],
      icon: 'groups',
      action: app.enterHR,
    },
  ].filter((module) => canAccessModule(app.user, module.module))

  const firstName = app.user.name.split(/\s+/).filter(Boolean)[0] || 'there'
  const context = app.user.departmentName || app.currentBranch || app.user.branchName || brand.name

  return <div className="neo-launchpad">
    <header className="neo-launchpad-header">
      <div className="neo-launchpad-brand"><span><Icon name={brand.id==='i3'?'account_balance':'business_center'} size={21} color="#fff" fill /></span><div><strong>{brand.wordmark}</strong><small>{brand.id==='i3'?brand.description:'Business workspace'}</small></div></div>
      <div className="neo-launchpad-account">
        <span className="neo-launchpad-context"><Icon name="business" size={15} />{context}</span>
        <Avatar src={app.user.photoUrl} name={app.user.name} size={36} radius={10} />
        <span><strong>{app.user.name}</strong><small>{app.user.role}</small></span>
        <button type="button" className="neo-launchpad-icon" onClick={app.logout} aria-label="Sign out" title="Sign out"><Icon name="logout" size={18} /></button>
      </div>
    </header>

    <main className="neo-launchpad-main">
      <section className="neo-launchpad-hero">
        <div>
          <span className="neo-launchpad-eyebrow">{brand.name}</span>
          <h1>Welcome, {firstName}</h1>
          <p>Select a business area.</p>
        </div>
        <div className="neo-session-card">
          <span className="neo-session-icon"><Icon name="verified_user" size={20} /></span>
          <div><small>Signed in as</small><strong>{app.user.role}</strong><span><i />Secure session</span></div>
        </div>
      </section>

      <section className="neo-launchpad-section">
        <div className="neo-launchpad-section-head"><div><span>Available to you</span><h2>Business areas</h2></div><small>{modules.length} workspace{modules.length === 1 ? '' : 's'}</small></div>
        <div className="neo-module-grid">
          {modules.map((module) => <button type="button" key={module.module} className="neo-module-card" onClick={module.action}>
            <span className="neo-module-card-icon"><Icon name={module.icon} size={24} /></span>
            <span className="neo-module-card-copy"><strong>{module.title}</strong><small>{module.description}</small><span>{module.meta.map((item) => <em key={item}>{item}</em>)}</span></span>
            <span className="neo-module-card-open">Open workspace <Icon name="arrow_forward" size={17} /></span>
          </button>)}
        </div>
      </section>

      <section className="neo-launchpad-footnote"><Icon name="info" size={16} /><span>Available modules depend on your assigned role.</span></section>
    </main>
    <footer className="hotel-system-footer">{brand.footer}</footer>
  </div>
}
