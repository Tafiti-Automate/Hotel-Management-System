export function parseLedgerPage<T>(value:unknown):{results:T[];count:number;hasNext:boolean;hasPrevious:boolean}{
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Stock ledger returned an invalid page.')
 const p=value as Record<string,unknown>
 if(!Array.isArray(p.results)||typeof p.count!=='number'||!Number.isSafeInteger(p.count)||p.count<p.results.length||!(p.next===null||typeof p.next==='string')||!(p.previous===null||typeof p.previous==='string'))throw Error('Stock ledger returned an invalid page. Refresh or contact support.')
 return {results:p.results as T[],count:p.count,hasNext:typeof p.next==='string',hasPrevious:typeof p.previous==='string'}
}
