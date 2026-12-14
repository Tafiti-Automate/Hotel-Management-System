import {useEffect,useState} from 'react'
import {readBackendRecords,errorMessage} from '../../lib/api'
export function useHistoryStores(branchId:string,revision:number){
 const [stores,setStores]=useState<Map<string,string>>(new Map())
 const [storeError,setStoreError]=useState('')
 useEffect(()=>{
  let active=true
  setStores(new Map());setStoreError('')
  if(!branchId)return
  const params=new URLSearchParams({branch:branchId,page_size:'100',ordering:'name'})
  void readBackendRecords('stores?'+params.toString()).then(rows=>{
   if(active)setStores(new Map(rows.map(row=>[String(row.id),String(row.name||row.id)])))
  }).catch(e=>{if(active)setStoreError(errorMessage(e))})
  return ()=>{active=false}
 },[branchId,revision])
 return {stores,storeError}
}
