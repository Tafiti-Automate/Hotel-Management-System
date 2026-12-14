export const VIRTUAL_ROW_HEIGHT=44
/** Fixed-height window with six rows of overscan above and below. */
export function virtualRange(count:number,scrollTop:number,viewportHeight:number){
 const n=Math.max(0,Math.floor(count)),height=VIRTUAL_ROW_HEIGHT
 const offset=Math.min(Math.max(0,scrollTop),Math.max(0,n*height-1))
 const start=Math.max(0,Math.floor(offset/height)-6)
 const end=Math.min(n,Math.ceil((offset+Math.max(height,viewportHeight))/height)+6)
 return {start,end,top:start*height,bottom:(n-end)*height}
}
export function parseAuditPage<T>(value:unknown):{results:T[];count:number;hasNext:boolean;hasPrevious:boolean}{
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Audit server did not return a paginated response.')
 const page=value as Record<string,unknown>
 if(!Array.isArray(page.results)||typeof page.count!=='number'||!Number.isSafeInteger(page.count)||page.count<0||page.results.length>25||page.count<page.results.length||!(page.next===null||typeof page.next==='string')||!(page.previous===null||typeof page.previous==='string'))throw Error('Invalid audit page. Retry or contact support.')
 return {results:page.results as T[],count:page.count,hasNext:typeof page.next==='string',hasPrevious:typeof page.previous==='string'}
}
