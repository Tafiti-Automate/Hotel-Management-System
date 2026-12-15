import { NextRequest,NextResponse } from 'next/server'
import { businessPortalEnabled,businessDestination } from '../../../src/lib/businessPortal'

export const runtime='nodejs'
export const dynamic='force-dynamic'
const directory=()=>process.env.AXIS_BUSINESS_DIRECTORY||''
const configured=()=>process.env.AXIS_BUSINESS_PORTAL_HOST||''
const enabled=(req:NextRequest)=>businessPortalEnabled(configured(),req.headers.get('host'),directory())
const response=(body:object,status=200)=>NextResponse.json(body,{status,headers:{'Cache-Control':'no-store','Referrer-Policy':'no-referrer'}})

export async function GET(req:NextRequest){
 return response({enabled:enabled(req)})
}
export async function POST(req:NextRequest){
 if(!enabled(req))return response({detail:'Business entry is unavailable.'},404)
 if(req.headers.get('origin')!=='https://'+configured())return response({detail:'Invalid request origin.'},403)
 if(!req.headers.get('content-type')?.startsWith('application/json'))return response({detail:'Invalid request.'},400)
 // The body contains a public code only. Enforce a small upper bound.
 const reader=req.body?.getReader()
 if(!reader)return response({detail:'Invalid request.'},400)
 let size=0;const chunks:Uint8Array[]=[]
 try{
  while(true){
   const {done,value}=await reader.read()
   if(done)break
   size+=value.byteLength
   if(size>512){await reader.cancel();return response({detail:'Invalid request.'},400)}
   chunks.push(value)
  }
  const payload:unknown=JSON.parse(Buffer.concat(chunks).toString('utf8'))
  if(!payload||typeof payload!=='object'||Array.isArray(payload)||Object.keys(payload).length!==1||!Object.hasOwn(payload,'code'))return response({detail:'Enter a business code only.'},400)
  const url=businessDestination(directory(),(payload as {code:unknown}).code)
  if(!url)return response({detail:'Business code not found or workspace unavailable.'},404)
  return response({url})
 }catch{return response({detail:'Invalid request.'},400)}
}
