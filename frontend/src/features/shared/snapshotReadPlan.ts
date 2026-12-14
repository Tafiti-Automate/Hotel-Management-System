export type SnapshotResourceStatus='confirmed'|'restricted'
export type SnapshotIdentity={is_superuser?:boolean;permissions?:string[]}
// Audited default HotelDjangoModelPermissions GET/list rules. A missing
// entry intentionally means ask the backend (custom or unaudited access).
const listPermissions:Readonly<Record<string,string>>=Object.freeze({
 units:'inventory.view_unitofmeasure',
 unitPrices:'inventory.view_itemunitprice',
 items:'inventory.view_item',
 stores:'inventory.view_storelocation',
 balances:'inventory.view_inventorybalance',
 prices:'inventory.view_supplieritemprice',
 vendors:'vendors.view_supplier',
 batches:'inventory.view_inventorybatch',
 reorderRules:'inventory.view_reorderrule',
 stockIssues:'inventory.view_stockissue',
 stockIssueItems:'inventory.view_stockissueitem',
 storeReturns:'inventory.view_storereturn',
 requisitions:'procurement.view_purchaserequisition',
 reqItems:'procurement.view_requisitionitem',
 approvals:'approvals.view_approvalworkflow',
 orders:'procurement.view_purchaseorder',
 orderItems:'procurement.view_purchaseorderitem',
 grns:'procurement.view_goodsreceiptnote',
 inspections:'procurement.view_goodsinspection',
 supplierReturns:'procurement.view_supplierreturn',
 employees:'employees.view_employee',
})
export function shouldRequestSnapshotResource(key:string,identity?:SnapshotIdentity){
 const permission=Object.prototype.hasOwnProperty.call(listPermissions,key)?listPermissions[key]:undefined
 return !permission||!identity||identity.is_superuser===true||!Array.isArray(identity.permissions)||identity.permissions.includes(permission)
}
export function resourcesConfirmed(status:Record<string,SnapshotResourceStatus>,keys:readonly string[]){
 return keys.every(key=>status[key]==='confirmed')
}
const requests=['storeRequisitions','stores']
const orders=['orders','stores','employees']
const receipts=['grns','orders','stores','employees']
const requisitions=['requisitions','stores','employees']
const metrics:Readonly<Record<string,readonly string[]>>={
 'Drafts':requests,'Pending HOD':requests,'In progress':requests,'Completed':requests,
 'Pending approval':requests,'Approved':requests,'Rejected':requests,'All requests':requests,
 'Ready to issue':requests,'Awaiting control':requests,'Requests':requests,'Total requests':requests,'Department requests':requests,
 'Stock lines':['balances','stores'],'Stock alerts':['balances','stores'],'Stock records':['balances','stores'],
 'Articles':['items'],'Suppliers':['vendors'],'Visible suppliers':['vendors'],'Departments':['departments'],'Employees':['employees'],
 'Open requisitions':requisitions,'Requisitions':requisitions,'Open LPOs':orders,'LPOs':orders,'Approval queue':orders,'Purchase orders':orders,
 'LPO value':[...orders,'orderItems','prices'],'Commitment value':[...orders,'orderItems','prices'],
 'Goods receipts':receipts,'GRNs':receipts,'Verified GRNs':receipts,'Receipt exceptions':receipts,
 'Inspections':['inspections',...receipts],'Inspection records':['inspections',...receipts],
 'Transactions':[...requests,...requisitions,...orders,...receipts],
}
export const metricDependencies=(label:string)=>metrics[label]||[]
export function queueDependencies(role:string):readonly string[]{
 if(['department_supervisor','outlet_supervisor','supervisor','department_employee','requester','department_head','store_keeper','cost_controller'].includes(role))return requests
 if(['procurement_manager','procurement_officer'].includes(role))return [...requisitions,...orders]
 if(['financial_manager','general_manager'].includes(role))return orders
 if(['accounts_payable_clerk','receiving_clerk'].includes(role))return [...receipts,...orders]
 if(['system_administrator','admin','administrator'].includes(role))return [...orders,...receipts,...requests]
 return [...requests,...orders]
}
