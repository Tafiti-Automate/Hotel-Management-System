type Authority={tenantId?:string;industryModules?:readonly string[]|null;deploymentProfile?:'hospitality'|'retail_preview'|'combined';id:string;role:string;branchId:string;departmentId:string;isSuperuser:boolean;isStaff:boolean;permissions:string[]}
export function sameAuthority(left:Authority,right:Authority){
 const key=(u:Authority)=>JSON.stringify([u.id,u.tenantId||'',u.industryModules==null?null:[...new Set(u.industryModules)].sort(),u.role,u.deploymentProfile||'hospitality',u.branchId,u.departmentId,u.isSuperuser,u.isStaff,[...new Set(u.permissions)].sort()])
 return key(left)===key(right)
}
