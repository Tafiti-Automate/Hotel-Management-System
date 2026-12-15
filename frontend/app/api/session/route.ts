import { NextRequest, NextResponse } from 'next/server'
import { tenantRoute,matchesTenant } from '../../../src/lib/tenantRouting'
import { verifyWorkerSession,type WorkerIdentity } from '../../../src/lib/tenantWorkerSession'

export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

const SESSION_COOKIE = 'hms_server_session'
const routedMode = () => process.env.AXIS_SHARED_FRONTEND === '1'
const workspace = (req:NextRequest) => tenantRoute(process.env.AXIS_TENANT_ROUTES || '',req.headers.get('host'),req.headers.get('origin'))
const backendOrigin = () => (
  process.env.BACKEND_ORIGIN ||
  (process.env.NODE_ENV !== 'production'
    ? (process.env.NEXT_PUBLIC_BACKEND_URL || 'http://127.0.0.1:8000')
    : '')
).replace(/\/+$/, '')

// Northflank terminates TLS at its gateway. NextRequest may therefore
// contain the container's HTTP origin instead of the browser's HTTPS origin.
// Trust only public hostnames supplied by the platform, never arbitrary
// X-Forwarded-Host or X-Forwarded-Proto values from a request.
function northflankOrigins(): string[] {
  return (process.env.NF_HOSTS || '')
    .split(',')
    .map(host => host.trim().toLowerCase())
    .filter(host => /^[a-z0-9.-]+$/.test(host))
    .map(host => 'https://' + host)
}

const cookieOptions = (req: NextRequest) => ({
  httpOnly: true as const,
  secure: routedMode() || req.nextUrl.protocol === 'https:' || northflankOrigins().length > 0,
  sameSite: 'lax' as const,
  path: '/',
})

function sameOrigin(req: NextRequest) {
  if(routedMode())return workspace(req)!==null
  const origin = req.headers.get('origin')
  const publicOrigins = northflankOrigins()
  if (publicOrigins.length > 0) {
    // Browser session mutations on Northflank must originate from this service.
    return origin !== null && publicOrigins.includes(origin)
  }
  return !origin || origin === req.nextUrl.origin
}

export async function POST(request: NextRequest) {
  if (!sameOrigin(request)) {
    return NextResponse.json({ detail: 'Invalid request origin.' }, { status: 403 })
  }
  const json: unknown = await request.json().catch(() => null)
  const body = json && typeof json === 'object' && !Array.isArray(json)
    ? json as Record<string, unknown> : {}
  const token = body.token
  if (typeof token !== 'string' || !/^[a-zA-Z0-9]{32,128}$/.test(token)) {
    return NextResponse.json({ detail: 'Invalid session token.' }, { status: 400 })
  }
  const tenant=routedMode()?workspace(request):null
  if(routedMode()&&!tenant)return NextResponse.json({detail:'Workspace not found.'},{status:404})
  const origin = tenant?.backend || backendOrigin()
  if (!origin) return NextResponse.json({ detail: 'Backend origin not configured.' }, { status: 503 })
  try {
    let identity:WorkerIdentity|null
    if(tenant){
      const response=await verifyWorkerSession(tenant,request.headers.get('host')!,token)
      if(response.status!==200)return NextResponse.json({detail:'Session was not accepted by Django.'},{status:401})
      identity=response.identity
    }else{
      const response=await fetch(origin + '/api/v1/auth/me/',{
        method:'GET',cache:'no-store',headers:{Authorization:'Token '+token,Accept:'application/json'},
        redirect:'error',signal:AbortSignal.timeout(8000),
      })
      if(!response.ok)return NextResponse.json({detail:'Session was not accepted by Django.'},{status:401})
      identity=await response.json() as WorkerIdentity
    }
    if (!identity?.id || (tenant&&!matchesTenant(identity,tenant))) return NextResponse.json({ detail: 'No authenticated user.' }, { status: 401 })
    const result = NextResponse.json({ authenticated: true })
    result.cookies.set(SESSION_COOKIE, token, {
      ...cookieOptions(request),
      ...(body.remember === false ? {} : { maxAge: 60 * 60 * 24 }),
    })
    result.headers.set('Cache-Control', 'no-store')
    return result
  } catch {
    return NextResponse.json({ detail: 'Unable to verify server session.' }, { status: 503 })
  }
}

export async function DELETE(request: NextRequest) {
  if (!sameOrigin(request)) return NextResponse.json({ detail: 'Invalid request origin.' }, { status: 403 })
  const result = NextResponse.json({ authenticated: false })
  result.cookies.set(SESSION_COOKIE, '', { ...cookieOptions(request), maxAge: 0 })
  result.headers.set('Cache-Control', 'no-store')
  return result
}
