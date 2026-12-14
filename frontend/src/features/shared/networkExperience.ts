import {useSyncExternalStore} from 'react'
export function subscribeOnline(callback:()=>void){
 window.addEventListener('online',callback);window.addEventListener('offline',callback)
 return ()=>{window.removeEventListener('online',callback);window.removeEventListener('offline',callback)}
}
const onlineSnapshot=()=>navigator.onLine
const serverSnapshot=()=>true
export function useBrowserOnline(){return useSyncExternalStore(subscribeOnline,onlineSnapshot,serverSnapshot)}
export type ConnectionState='offline'|'server'|'recovered'|'normal'
export function connectionState(online:boolean,apiStatus:string,interruptedAt:number|null,syncedAt:number|null):ConnectionState{
 if(!online)return 'offline'
 if(apiStatus==='offline')return 'server'
 if(interruptedAt!==null&&(syncedAt===null||syncedAt<=interruptedAt))return 'recovered'
 return 'normal'
}
