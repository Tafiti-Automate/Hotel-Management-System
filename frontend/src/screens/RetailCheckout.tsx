import { OperationalHeader } from '../components/OperationalWorkspace'
import {useCallback,useEffect,useRef,useState} from 'react'
import {useApp} from '../state/AppContext'
import {Barcode, Search, Package, ShoppingCart, Maximize2, Wallet, ReceiptText, Plus, Minus, Trash2, Pause, RotateCcw, ChevronLeft, ChevronRight, Banknote, CreditCard, Smartphone, Split, ChevronDown, ShieldCheck, AlertCircle, CheckCircle2,LayoutGrid,List} from 'lucide-react'
import {captureSessionGuard,createBackendRecord,readBackendPayload,errorMessage} from '../lib/api'
import {amountCents,parsePending,pendingKey,signature,type Pending,type SaleLine,type CashRequest} from '../features/shared/retailCashRecovery'
import {sellableQuantity,sellingQuantityIssue,nextScannedQuantity} from '../features/shared/retailSellingUnits'
import {validateScan,printThermal,type PaperWidth,type PrintReceipt} from '../features/shared/retailDevices'
import {useRetailActionDialog} from '../components/RetailActionDialog'
import FrontOfficeDialog from '../components/FrontOfficeDialog'
import RetailProductImage from '../components/RetailProductImage'
import './retail-preview.css'
import './retail-checkout.css'
import './retail-modern.css'

type Store={id:string;name:string}
type Offer={id:string;name:string;sku:string;unit:string;brand?:string;factor?:string;photo_thumbnail?:string|null;weighted:boolean;active:boolean;conversion_ok:boolean;requires_fefo:boolean;fefo_enabled:boolean;price:{retail_price:string}|null;available_packs:string}
type CartLine=SaleLine&{product:Offer}
type Till={id:string;store:string;status:string;business_date:string;opening_float:string;registered_cash_sales:string;expected_cash:string;closing_count:string|null;variance:string|null;trading_state?:'open'|'closing_soon'|'awaiting_reconciliation'|'closed';cutoff_at?:string;variance_review_pending?:boolean}
type OutletHours={store:string;enabled:boolean;opens_at:string;closes_at:string;opening_at:string;cutoff_at:string;can_open:boolean}
type QuoteLine={item:string;offer:string;name:string;unit:string;quantity:string;unit_price:string;gross:string;tax:string}
type Lot={item:string;batch_id:string;batch_number:string;expiry_date:string|null;quantity:string}
type Quote={lots?:Lot[];lines:QuoteLine[];gross:string;net:string;tax:string;fingerprint:string}
type Receipt=Quote&PrintReceipt&{id:string;request_key:string;receipt_number:string;business_date:string;tendered:string;change:string;journal_status:string;notice:string}
const root='retail-checkout'
const fmt=(v:string|number|undefined|null)=>v==null?'—':Number(v).toLocaleString('en-UG',{minimumFractionDigits:2,maximumFractionDigits:2})
const linesOf=(cart:CartLine[]):SaleLine[]=>cart.map(({offer,quantity})=>({offer,quantity}))
const cutoffLabel=(v:string)=>new Intl.DateTimeFormat('en-UG',{timeZone:'Africa/Kampala',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(v))
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Kampala',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())

export default function RetailCheckout(){
 const app=useApp(),user=app.user.id,key=pendingKey(user)
 const [stores,setStores]=useState<Store[]>([]),[store,setStore]=useState(''),[tills,setTills]=useState<Till[]>([]),[enabled,setEnabled]=useState(false),[fictional,setFictional]=useState(false),[loading,setLoading]=useState(true)
 const [hours,setHours]=useState<OutletHours[]>([]),[variancePending,setVariancePending]=useState(false),[clock,setClock]=useState(Date.now()),[refreshFailed,setRefreshFailed]=useState(false)
 const reloadSequence=useRef(0)
 const [cart,setCartState]=useState<CartLine[]>([]),[held,setHeldState]=useState<CartLine[]|null>(null),[scan,setScan]=useState(''),[matches,setMatches]=useState<Offer[]>([])
 const [productQuery,setProductQuery]=useState(''),[productPage,setProductPage]=useState(0),[products,setProducts]=useState<Offer[]>([]),[productCount,setProductCount]=useState(0),[productsLoading,setProductsLoading]=useState(false),[productsError,setProductsError]=useState('')
 const galleryVersion=useRef(0)
 const [productScope,setProductScope]=useState(''),[productRefresh,setProductRefresh]=useState(0)
 const [quoteRevision,setQuoteRevision]=useState(0)
 const [quoted,setQuoted]=useState<{store:string;signature:string;value:Quote}|null>(null),[quoting,setQuoting]=useState(false),[quoteError,setQuoteError]=useState('')
 const [paper,setPaper]=useState<PaperWidth>(80),[queued,setQueued]=useState(0),[failedScans,setFailedScans]=useState<string[]>([])
 const scanQueue=useRef<string[]>([]),cartRef=useRef<CartLine[]>([]),heldRef=useRef<CartLine[]|null>(null),nameSearchLock=useRef(false)
 const setHeld=(next:CartLine[]|null)=>{heldRef.current=next;setHeldState(next)}
 const setCart=(update:CartLine[]|((old:CartLine[])=>CartLine[]))=>{const next=typeof update==='function'?update(cartRef.current):update;cartRef.current=next;setCartState(next)}
 const [confirmedLots,setConfirmedLots]=useState('')
 const [tillDialog,setTillDialog]=useState<'open'|'close'|null>(null),[historyOpen,setHistoryOpen]=useState(false),[galleryMode,setGalleryMode]=useState<'grid'|'list'>('grid')
 const cashInput=useRef<HTMLInputElement>(null)
 const [cash,setCash]=useState(''),[float,setFloat]=useState(''),[count,setCount]=useState(''),[pending,setPending]=useState<Pending|null>(null),[storageError,setStorageError]=useState('')
 const [busy,setBusy]=useState(false),[scanning,setScanning]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[last,setLast]=useState<Receipt|null>(null)
 const [historyTill,setHistoryTill]=useState(''),[history,setHistory]=useState<Receipt[]>([]),[historyPage,setHistoryPage]=useState(0),[historyCount,setHistoryCount]=useState(0)
 const basketRef=useRef<HTMLElement>(null)
 const input=useRef<HTMLInputElement>(null),actionLock=useRef(false),scanLock=useRef(false),seq=useRef(0),mounted=useRef(true)
 const open=tills.find(t=>t.status==='open')
 const cutoff=open?.cutoff_at?Date.parse(open.cutoff_at):null
 const canTradeNow=()=>Boolean(open&&open.business_date===today()&&open.trading_state!=='awaiting_reconciliation'&&(cutoff===null||Date.now()<cutoff))
 const awaiting=Boolean(open&&(open.business_date!==today()||open.trading_state==='awaiting_reconciliation'||(cutoff!==null&&clock>=cutoff)))
 const closingSoon=Boolean(open&&!awaiting&&(open.trading_state==='closing_soon'||(cutoff!==null&&cutoff-clock<=30*60000)))
 const selectedHours=hours.find(h=>h.store===store)
 const canOpen=Boolean(!variancePending&&!refreshFailed&&(!selectedHours||(selectedHours.can_open&&Date.parse(selectedHours.opening_at)<=clock&&clock<Date.parse(selectedHours.cutoff_at))))
 const cartSignature=signature(linesOf(cart))
 const quote=quoted?.store===store&&quoted.signature===cartSignature?quoted.value:null
 const tender=amountCents(cash),due=quote?amountCents(quote.gross):null
 const {ask,isOpen,open:dialogOpen,dialog}=useRetailActionDialog()
 const blocked=busy||dialogOpen||Boolean(pending)||Boolean(storageError)
 useEffect(()=>{if(store&&!pending&&!storageError&&!tillDialog&&!historyOpen)input.current?.focus({preventScroll:true})},[store])
 const refreshPending=useCallback(()=>{
  try{const p=parsePending(localStorage.getItem(key),user);setPending(p);setStorageError('');return p}
  catch(e){setStorageError(errorMessage(e));return undefined}
 },[key,user])
 useEffect(()=>{mounted.current=true;refreshPending();const listener=(e:StorageEvent)=>{if(e.key===key||e.key===null)refreshPending()};window.addEventListener('storage',listener);return()=>{mounted.current=false;window.removeEventListener('storage',listener)}},[key,refreshPending])
 const reload=useCallback(async()=>{
  const valid=captureSessionGuard(),sequence=++reloadSequence.current
  const [catalog,t]=await Promise.all([readBackendPayload<{stores:Store[]}>('retail-catalogue'),readBackendPayload<{pilot_enabled:boolean;fictional_demo?:boolean;tills:Till[];outlet_hours?:OutletHours[];variance_review_pending?:boolean}>(root+'/tills')])
  if(!valid()||!mounted.current||sequence!==reloadSequence.current)return
  setHours(t.outlet_hours||[]);setVariancePending(Boolean(t.variance_review_pending));setRefreshFailed(false);setClock(Date.now())
  setStores(catalog.stores);setTills(t.tills);setEnabled(t.pilot_enabled);setFictional(t.fictional_demo===true)
  setStore(old=>t.tills.find(v=>v.status==='open')?.store|| (catalog.stores.some(v=>v.id===old)?old:catalog.stores.length===1?catalog.stores[0].id:''))
 },[])
 useEffect(()=>{const valid=captureSessionGuard();void reload().catch(e=>{if(valid()&&mounted.current)setError(errorMessage(e))}).finally(()=>{if(valid()&&mounted.current)setLoading(false)})},[reload])
 useEffect(()=>{
  const tick=window.setInterval(()=>setClock(Date.now()),1000)
  const refresh=window.setInterval(()=>{if(!actionLock.current&&document.visibilityState==='visible')void reload().catch(()=>{if(mounted.current)setRefreshFailed(true)})},30000)
  return()=>{window.clearInterval(tick);window.clearInterval(refresh)}
 },[reload])
 useEffect(()=>{
  const id=++seq.current,valid=captureSessionGuard();setConfirmedLots('');setQuoted(null);setQuoteError('')
  if(!store||!cart.length||pending||storageError){setQuoting(false);return}
  for(const line of cart){
   const issue=sellingQuantityIssue(line.quantity,line.product.weighted)
   if(issue){setQuoteError(line.product.name+': '+issue);setQuoting(false);return}
  }
  setQuoting(true)
  const timer=setTimeout(()=>{void createBackendRecord(root+'/quote',{store,lines:linesOf(cart)}).then(r=>{if(valid()&&mounted.current&&id===seq.current)setQuoted({store,signature:cartSignature,value:r as Quote})}).catch(e=>{if(valid()&&mounted.current&&id===seq.current)setQuoteError(errorMessage(e))}).finally(()=>{if(valid()&&mounted.current&&id===seq.current)setQuoting(false)})},180)
  return()=>{clearTimeout(timer);seq.current++}
 },[store,cart,cartSignature,pending,storageError,quoteRevision])
 useEffect(()=>{const valid=captureSessionGuard();let active=true;setHistory([]);setHistoryCount(0)
  if(historyTill)void readBackendPayload<{results:Receipt[];count:number}>(root+'/tills/'+historyTill+'/receipts?offset='+historyPage*25).then(r=>{if(active&&valid()){setHistory(r.results);setHistoryCount(r.count)}}).catch(e=>{if(active&&valid())setError(errorMessage(e))})
  return()=>{active=false}
 },[historyTill,historyPage,last])
 useEffect(()=>{const stop=(event:Event)=>{
  if(actionLock.current||scanLock.current||isOpen()){event.preventDefault();return}
  if(event.defaultPrevented||(!cartRef.current.length&&!heldRef.current))return
  event.preventDefault()
  const valid=captureSessionGuard(),resume=(event as CustomEvent<{resume?:()=>void}>).detail?.resume
  void ask({title:'Discard unsaved baskets?',message:'Current and held baskets will be cleared. Saved pending payments remain recoverable.'+(resume?'':' After discarding, select your destination again.'),confirmLabel:'Discard baskets',cancelLabel:'Keep selling',tone:'danger'}).then(answer=>{
   if(!answer||!valid()||!mounted.current)return
   setCart([]);setHeld(null);setCash('');setScan('');setFailedScans([]);setMatches([])
   setNotice('Unsaved baskets discarded.');resume?.()
  })
 };window.addEventListener('hotel:before-navigation',stop);return()=>window.removeEventListener('hotel:before-navigation',stop)},[ask,isOpen])
 // Product browsing uses the same authorized, outlet-scoped catalogue as scanning.
 useEffect(()=>{
  const id=++galleryVersion.current,valid=captureSessionGuard()
  setProducts([]);setProductCount(0);setProductsError('');setProductScope('')
  if(!store){setProductsLoading(false);return}
  setProductsLoading(true)
  const timer=setTimeout(()=>{
   void readBackendPayload<{results:Offer[];count:number}>('retail-catalogue?'+new URLSearchParams({store,q:productQuery.trim(),offset:String(productPage*50)}))
    .then(r=>{if(valid()&&mounted.current&&id===galleryVersion.current){setProducts(r.results);setProductCount(r.count);setProductScope(store)}})
    .catch(e=>{if(valid()&&mounted.current&&id===galleryVersion.current)setProductsError(errorMessage(e))})
    .finally(()=>{if(valid()&&mounted.current&&id===galleryVersion.current)setProductsLoading(false)})
  },productQuery.trim()?220:0)
  return()=>{clearTimeout(timer);galleryVersion.current++}
 },[store,productQuery,productPage,last?.id,productRefresh])
 const withLock=async(fn:()=>Promise<void>)=>{
  if(actionLock.current||scanLock.current||isOpen())return
  if(!navigator.locks){setError('A secure browser with Web Locks is required for cash/till actions.');return}
  actionLock.current=true;setBusy(true);setError('');setNotice('')
  const valid=captureSessionGuard()
  try{await navigator.locks.request(key,{ifAvailable:true},async lock=>{if(!lock)throw new Error('Another tab is processing a checkout action.');if(!valid()||!mounted.current)return;await fn()})}
  catch(e){if(valid()&&mounted.current)setError(errorMessage(e))}
  finally{actionLock.current=false;if(valid()&&mounted.current)setBusy(false)}
 }
 const add=(p:Offer,clearInput=true)=>{
  const reject=(message:string)=>{if(!clearInput)throw new Error(message);setError(message)}
  if(blocked||!p.active||!p.conversion_ok||!p.price||(p.requires_fefo&&!p.fefo_enabled)||sellableQuantity(p)<=0){reject('Product unavailable or requires controlled batch checkout.');return}
  const item=cartRef.current.find(l=>l.offer===p.id)
  if(!item&&cartRef.current.length>=200){reject('Basket capacity exceeded. Reconcile physical items.');return}
  let quantity:string
  try{quantity=nextScannedQuantity(p,item?.quantity)}catch(e){reject(errorMessage(e));return}
  setCart(old=>item?old.map(l=>l.offer===p.id?{...l,quantity,product:p}:l):[...old,{offer:p.id,quantity,product:p}])
  if(clearInput){setScan('');setMatches([]);setError('')}setNotice(quantity===''?p.name+' · Enter the measured quantity before payment.':p.name+' added');input.current?.focus()
 }
 const lookup=async(exact:boolean)=>{
  if(blocked||!store||!scan.trim())return
  if(!exact){
   if(scanLock.current)return
   scanLock.current=true;nameSearchLock.current=true;setScanning(true);setError('');const valid=captureSessionGuard()
   try{const r=await readBackendPayload<{results:Offer[]}>('retail-catalogue?'+new URLSearchParams({store,q:scan.trim()}))
    if(valid()&&mounted.current){setMatches(r.results);if(!r.results.length)setError('No matching configured product.')}
   }catch(e){if(valid()&&mounted.current)setError(errorMessage(e))}
   finally{scanLock.current=false;nameSearchLock.current=false;if(valid()&&mounted.current){setScanning(false);input.current?.focus()}}
   return
  }
  if(nameSearchLock.current){setError('Wait for product search to complete; scanned barcode remains in the input.');return}
  let code:string
  try{code=validateScan(scan)}catch(e){setError(errorMessage(e));return}
  if(scanQueue.current.length>=50){setError('Scanner queue full. Wait before scanning again; this barcode is still in the input.');return}
  scanQueue.current.push(code);setScan('');setQueued(scanQueue.current.length);setMatches([])
  if(scanLock.current)return
  scanLock.current=true;setScanning(true);const valid=captureSessionGuard()
  try{
   while(scanQueue.current.length&&valid()&&mounted.current){
    const current=scanQueue.current.shift()!;setQueued(scanQueue.current.length)
    try{
     if(localStorage.getItem(key)!==null)throw new Error('Pending payment; resolve before scanning.')
     const r=await readBackendPayload<{results:Offer[]}>('retail-catalogue?'+new URLSearchParams({store,barcode:current}))
     if(!valid()||!mounted.current)return
     const p=r.results.length===1?r.results[0]:null
     if(!p||!p.active||!p.conversion_ok||!p.price||(p.requires_fefo&&!p.fefo_enabled))throw new Error('Unknown or unavailable barcode.')
     if(sellableQuantity(p)<=0)throw new Error(p.weighted?'No measured stock available.':'No complete selling unit available.')
     add(p,false)
    }catch(e){if(valid()&&mounted.current){setFailedScans(old=>[...old,current]);setError(current+': '+errorMessage(e))}}
   }
  }finally{scanLock.current=false;scanQueue.current=[];if(valid()&&mounted.current){setQueued(0);setScanning(false);input.current?.focus()}}
 }
 const finish=async(r:Receipt,p:Pending,valid:()=>boolean)=>{
  if(r.request_key!==p.payload.request_key||!r.receipt_number)throw new Error('Receipt verification mismatch; retain the pending request.')
  if(!valid()||!mounted.current)return
  const saved=parsePending(localStorage.getItem(key),user)
  if(!saved||saved.payload.request_key!==p.payload.request_key)throw new Error('Pending record changed; contact Finance.')
  // Do not discard evidence before the server returns the matching receipt.
  localStorage.removeItem(key);setPending(null);setLast(r);setCart([]);setCash('');setNotice('Cash receipt recorded. Change: UGX '+fmt(r.change));app.showToast('Sale recorded · '+r.receipt_number+' · Change UGX '+fmt(r.change));setHistoryTill(p.payload.till);setHistoryPage(0)
  await reload();input.current?.focus()
 }
 const submit=()=>void withLock(async()=>{
  const old=refreshPending();if(old!==null)throw new Error('Resolve the existing payment record first.')
  if(!enabled||!open||open.store!==store||!canTradeNow()||refreshFailed||!quote||quoting||due===null||tender===null||tender<due||!cart.length||scanLock.current||scan.trim()||failedScans.length||(quote.lots?.length&&confirmedLots!==quote.fingerprint))return
  const valid=captureSessionGuard(),quoteSequence=seq.current
  if(!await ask({title:'Confirm cash sale',message:'Confirm only after counting and receiving the physical cash. This records the sale once.',confirmLabel:'Record sale',payment:true,summary:[
   {label:'Total payable',value:'UGX '+fmt(quote.gross)},
   {label:'Cash received',value:'UGX '+fmt(cash)},
   {label:'Change due',value:'UGX '+fmt((tender-due)/100),emphasis:true}
  ]}))return
  if(!valid()||!mounted.current)return
  if(refreshPending()!==null)throw new Error('Resolve the existing payment record first.')
  if(quoteSequence!==seq.current||cartSignature!==signature(linesOf(cartRef.current))||!canTradeNow())throw new Error('Trading cutoff or checkout changed while awaiting confirmation. Do not retain unrecorded customer cash; contact the manager if needed.')
  const payload:CashRequest={store,till:open.id,lines:linesOf(cart),request_key:crypto.randomUUID(),fingerprint:quote.fingerprint,tendered:cash,confirmed:true,...(quote.lots?.length?{lots_confirmed:true}:{})}
  const p:Pending={version:1,user,payload}
  localStorage.setItem(key,JSON.stringify(p));const stored=parsePending(localStorage.getItem(key),user)
  if(stored?.payload.request_key!==payload.request_key)throw new Error('Cannot persist payment recovery record. No request sent.')
  setPending(p)
  const r=await createBackendRecord(root+'/cash',payload)
  await finish(r as Receipt,p,valid)
 })
 const recover=(retry:boolean)=>void withLock(async()=>{
  const p=refreshPending();if(!p)throw new Error('No readable pending request.')
  const valid=captureSessionGuard()
  if(retry&&!await ask({title:'Recover saved payment',message:'Retry the exact saved request only if the original physical cash was received. Do not collect cash again.',confirmLabel:'Retry saved payment',tone:'warning',payment:true,summary:[{label:'Original cash received',value:'UGX '+fmt(p.payload.tendered)}]}))return
  if(!valid()||!mounted.current)return
  if(JSON.stringify(refreshPending())!==JSON.stringify(p))throw new Error('Pending record changed. Review the saved payment before continuing.')
  const r=retry?await createBackendRecord(root+'/cash',p.payload):await readBackendPayload<Receipt>(root+'/tills/'+p.payload.till+'/receipts/'+p.payload.request_key)
  await finish(r as Receipt,p,valid)
 })
 const tillAction=(close:boolean)=>void withLock(async()=>{
  if(refreshPending()!==null)throw new Error('Resolve pending checkout before changing till custody.')
  if(cart.length||held)throw new Error('Clear or complete unsaved baskets before changing till custody.')
  const valid=captureSessionGuard()
  if(close){if(!open||amountCents(count)===null)return
   if(!await ask({title:'Close till',message:'Confirm the final physical cash count. The till will be closed and any variance recorded for review.',confirmLabel:'Close till',tone:'warning',summary:[{label:'Expected cash',value:'UGX '+fmt(open.expected_cash)},{label:'Physical cash counted',value:'UGX '+fmt(count)}]}))return
   if(!valid()||!mounted.current)return
   if(refreshPending()!==null)throw new Error('Resolve pending checkout before changing till custody.')
   await createBackendRecord(root+'/tills/'+open.id+'/close',{closing_count:count});if(!valid()||!mounted.current)return;setHistoryTill(open.id);setCount('');setTillDialog(null);setNotice('Till closed. Review any variance.');app.showToast('Till closed. Review the recorded cash count and variance.')
  }else{if(!enabled||!store||!canOpen||amountCents(float)===null)return;await createBackendRecord(root+'/tills',{store,opening_float:float});if(!valid()||!mounted.current)return;setFloat('');setTillDialog(null);setNotice('Till opened.');app.showToast('Till opened successfully.')}
  await reload()
 })
 const clearBasket=async()=>{
  if(blocked||scanLock.current||isOpen()||!cartRef.current.length)return
  const valid=captureSessionGuard()
  if(!await ask({title:'Clear current basket?',message:'All items in the current unsaved basket will be removed. Any held basket is kept.',confirmLabel:'Clear basket',tone:'danger'}))return
  if(valid()&&mounted.current){setCart([]);setCash('');setNotice('Current basket cleared.')}
 }
 const reconcileScans=async()=>{
  if(blocked||scanLock.current||isOpen()||!failedScans.length)return
  const valid=captureSessionGuard()
  if(!await ask({title:'Confirm barcode reconciliation',message:'Confirm every unresolved barcode was successfully rescanned or the physical item was removed from the basket.',confirmLabel:'Confirm reconciliation',tone:'warning',summary:[{label:'Unresolved barcodes',value:failedScans.join(', ')}]}))return
  if(valid()&&mounted.current){setFailedScans([]);setError('');setNotice('Barcode reconciliation confirmed.')}
 }
 const hold=()=>{if(!scanning&&!failedScans.length&&!scan.trim()&&!blocked&&cart.length&&!held){setHeld(cart);setCart([]);setCash('');setNotice('Basket held in this tab; prices and stock will be checked again.')}}
 const recall=()=>{if(!scanning&&!failedScans.length&&!scan.trim()&&!blocked&&!cart.length&&held){setCart(held);setHeld(null);setCash('');setNotice('Held basket recalled; refreshing quote.')}}
 const adjust=(offer:string,step:number)=>{
  const line=cartRef.current.find(l=>l.offer===offer)
  if(!line)return
  if(step>0){
   try{const quantity=nextScannedQuantity(line.product,line.quantity);setCart(old=>old.map(l=>l.offer===offer?{...l,quantity}:l));setError('')}
   catch(cause){setError(errorMessage(cause))}
   return
  }
  setCart(old=>old.map(l=>l.offer===offer?{...l,quantity:String(Number(Math.max(0,Number(l.quantity||0)+step).toFixed(4)))}:l).filter(l=>l.quantity!=='0'))
 }
 const fullScreen=()=>{if(document.fullscreenElement)void document.exitFullscreen().catch(e=>setError(errorMessage(e)));else void document.documentElement.requestFullscreen().catch(e=>setError(errorMessage(e)))}
 const ready=Boolean(enabled&&open&&open.store===store&&canTradeNow()&&!awaiting&&!refreshFailed&&quote&&!quoting&&due!==null&&tender!==null&&tender>=due&&!blocked&&!scanning&&!scan.trim()&&!failedScans.length&&(!quote.lots?.length||confirmedLots===quote.fingerprint))
 useEffect(()=>{const handler=(e:KeyboardEvent)=>{if(isOpen()||tillDialog||historyOpen||e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey){if((isOpen()||tillDialog||historyOpen)&&['F2','F4','F7','F8','F12'].includes(e.key))e.preventDefault();return}if(e.repeat&&['F4','F7','F12'].includes(e.key)){e.preventDefault();return}if(e.key==='F2'){e.preventDefault();input.current?.focus()}if(e.key==='F4'){e.preventDefault();hold()}if(e.key==='F7'){e.preventDefault();recall()}if(e.key==='F8'){e.preventDefault();if(cart.length&&!blocked&&!scanning)cashInput.current?.focus()}if(e.key==='F12'){e.preventDefault();if(ready)submit()}};window.addEventListener('keydown',handler);return()=>window.removeEventListener('keydown',handler)})
 return <section className="retail-preview retail-live retail-pos">{dialog}<OperationalHeader className="rp-pagehead" area="Retail / Point of sale" title="POS" icon="point_of_sale" description={fictional?'Fictional training — no actual cash or sales':app.user.name+' · Cash checkout'} actions={<div className="rc-actions"><span className={'rp-status '+(fictional||!enabled?'is-warn':'is-good')}><i/>{fictional?'Training only':enabled?'Cash pilot enabled':'Quote only · cash disabled'}</span><button className="rp-outline" disabled={busy||scanning||dialogOpen} onClick={()=>{setHistoryOpen(true);setError('')}}><ReceiptText size={17}/> Receipt history</button><button className="rp-outline" onClick={fullScreen}><Maximize2 size={17}/> Full screen</button></div>}/>
 {loading&&<p>Loading assigned outlets and till…</p>}
 {error&&!tillDialog&&!historyOpen&&<p role="alert" className="rc-error">{error}</p>}<p role="status" className="rc-sale-feedback"><span aria-hidden="true" className="rc-feedback-dot"/>{pending||storageError?'Resolve saved payment before continuing':awaiting?'Trading closed · reconcile the till':notice||(loading?'Loading register…':store?'Scan or choose a product':'Select an assigned outlet')}</p>
 {storageError&&<p role="alert" className="rc-error">{storageError}</p>}
 {pending&&<section className="rp-panel rc-pending"><h2>Payment status unresolved</h2><p>Do not take another payment. Request {pending.payload.request_key}. Look up the original receipt first. A failed lookup is not proof of failure; retry only the exact saved request.</p><div className="rc-actions"><button disabled={busy||!!storageError} onClick={()=>recover(false)}>Recover receipt</button><button disabled={busy||!!storageError} onClick={()=>recover(true)}>Retry same request</button></div></section>}
 {refreshFailed&&<p role="alert" className="rc-error">Till status could not be refreshed. Refresh before accepting a new payment.</p>}
 {awaiting&&<p role="alert" className="rc-error"><strong>Awaiting reconciliation.</strong> Trading cutoff reached. Leave the till open until actual cash has been counted. Clear unsaved baskets, resolve pending checkout/returns and close this till.</p>}
 {closingSoon&&<p role="status" className="rp-alert"><strong>Closing soon.</strong> Trading ends at {open?.cutoff_at?cutoffLabel(open.cutoff_at):'midnight'}. Prepare the physical cash count.</p>}
 {variancePending&&!open&&<p role="alert" className="rc-error">Previous till variance requires independent manager review before another till can be opened.</p>}
 {!open&&selectedHours?.enabled&&<p role="status" className="rp-alert">Outlet trading hours: {selectedHours.opens_at}–{selectedHours.closes_at}{canOpen?'':' · Trading unavailable'}</p>}
 <section className="rp-panel rc-till"><div className="rp-heading"><h2>Till &amp; cash control</h2></div><div className="rc-toolbar"><label>Outlet<select value={store} disabled={blocked||!!open||cart.length>0||!!held||scanning} onChange={e=>{setStore(e.target.value);setScan('');setMatches([]);setProductQuery('');setProductPage(0);setProducts([])}}><option value="">Choose assigned outlet</option>{stores.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
 {open?<><div><small>Business date / till</small><strong>{open.business_date}</strong><span className={'rp-status '+(awaiting||closingSoon?'is-warn':'is-good')}>{awaiting?'Awaiting reconciliation':closingSoon?'Closing soon':'Open'}</span>{open.cutoff_at&&<small>Cutoff {cutoffLabel(open.cutoff_at)}</small>}</div><div><small>Till sales (UGX)</small><strong>{fmt(open.registered_cash_sales)}</strong></div><div><small>Expected cash (UGX)</small><strong>{fmt(open.expected_cash)}</strong></div><button disabled={blocked||!!cart.length||!!held||scanning} onClick={()=>{setCount('');setError('');setTillDialog('close')}}>Close till</button></>:<><button disabled={blocked||loading||!enabled||!store||!canOpen||!!cart.length||!!held||scanning} onClick={()=>{setFloat('');setError('');setTillDialog('open')}}>Open till</button></>}
 <button disabled={busy||loading} onClick={()=>void withLock(async()=>{seq.current++;setQuoted(null);setQuoting(false);setConfirmedLots('');await reload();setProductRefresh(n=>n+1);setQuoteRevision(n=>n+1)})}>Refresh</button></div></section>
 {tillDialog&&<FrontOfficeDialog title={tillDialog==='close'?'Count and close till':'Open trading till'} subtitle={stores.find(s=>s.id===store)?.name||'Assigned outlet'} busy={busy||dialogOpen} onClose={()=>{if(!actionLock.current&&!isOpen()){setTillDialog(null);setError('')}}} footer={<><button className="rp-outline" disabled={busy||dialogOpen} onClick={()=>{setTillDialog(null);setError('')}}>Cancel</button><button type="submit" form="retail-till-form" className="rp-primary" disabled={blocked||(tillDialog==='close'?(!open||amountCents(count)===null):amountCents(float)===null)||!!cart.length||!!held}>{busy?'Processing…':tillDialog==='close'?'Review closing count':'Open till'}</button></>}>
 {error&&<p role="alert" className="rc-error">{error}</p>}<form id="retail-till-form" className="rp-editor-form" onSubmit={e=>{e.preventDefault();tillAction(tillDialog==='close')}}>
 {tillDialog==='close'?(open?<><p>Count the cash physically present. A difference will be recorded for independent manager review; the system will not invent a cash count.</p><div className="rc-summary"><span>Expected cash (UGX)</span><b>{fmt(open.expected_cash)}</b></div><label>Physical closing count<input data-dialog-initial-focus required value={count} onChange={e=>setCount(e.target.value)} inputMode="decimal" disabled={busy}/></label></>:<p role="alert">The open till changed. Close this form and refresh before continuing.</p>):<><p>Enter the opening cash actually received for your assigned outlet.</p><label>Opening float (UGX)<input data-dialog-initial-focus required value={float} onChange={e=>setFloat(e.target.value)} inputMode="decimal" disabled={busy}/></label></>}
 </form></FrontOfficeDialog>}
 <div className="rc-grid"><section className="rp-panel rc-catalogue"><div className="rp-heading"><h2><Package size={19}/> Products <small>{productCount} offers</small></h2><div className="rc-gallery-switch" role="group" aria-label="Product display"><button type="button" aria-label="Product grid" title="Grid view" aria-pressed={galleryMode==='grid'} onClick={()=>setGalleryMode('grid')}><LayoutGrid size={16}/> Grid</button><button type="button" aria-label="Product list" title="List view" aria-pressed={galleryMode==='list'} onClick={()=>setGalleryMode('list')}><List size={16}/> List</button></div></div><form className="rc-scan" onSubmit={e=>{e.preventDefault();void lookup(true)}}><label><span><Barcode size={17}/> Scan barcode <kbd>F2</kbd></span><input ref={input} value={scan} onChange={e=>setScan(e.target.value)} disabled={blocked||!store} autoComplete="off" placeholder="Scan barcode then Enter"/></label><button disabled={blocked||!scan.trim()}>Scan</button><button type="button" disabled={blocked||!scan.trim()||scanning} onClick={()=>void lookup(false)}><Search size={16}/> Search name</button></form>
 {scanning&&<p role="status">Resolving barcode queue · {queued} waiting. Keep scanning; payment remains locked.</p>}
 {failedScans.length>0&&<div className="rc-error" role="alert"><p>Unresolved barcodes: {failedScans.join(', ')}. Reconcile the physical basket before payment.</p><button disabled={scanning||blocked} onClick={()=>void reconcileScans()}>Confirm scan reconciliation</button></div>}
 {matches.length>0&&<div className="rc-matches">{matches.map(p=><button disabled={blocked||!p.conversion_ok||!p.active||!p.price||(p.requires_fefo&&!p.fefo_enabled)||sellableQuantity(p)<=0} key={p.id} onClick={()=>add(p)}>{p.name} · {p.unit} · UGX {fmt(p.price?.retail_price)}</button>)}</div>}

 <label className="rc-search-label"><span><Search size={17}/> Browse products</span><input type="search" value={productQuery} onChange={e=>{setProductQuery(e.target.value);setProductPage(0)}} placeholder="Search product name, SKU or barcode" disabled={!store}/></label>
 {productsError&&<p className="rc-error" role="alert">{productsError}</p>}
 {!store?<div className="rc-empty"><Package size={32}/><strong>Select an outlet</strong><p>See its configured products and prices.</p></div>:productsLoading?<div className="rc-empty" role="status">Loading products…</div>:!products.length&&!productsError?<div className="rc-empty"><Package size={32}/><strong>No matching products</strong><p>Check the search or product catalogue.</p></div>:<div className={"rc-product-grid"+(galleryMode==='list'?' rc-product-list':'')}>{products.map(p=>{
 const unavailable=!p.active||!p.conversion_ok||!p.price||(p.requires_fefo&&!p.fefo_enabled)||sellableQuantity(p)<=0
 return <button type="button" className="rc-product" key={p.id} disabled={blocked||scanning||Boolean(scan.trim())||unavailable||productScope!==store} onClick={()=>add(p)}><span className="rc-product-top"><span className={'rc-stock '+(unavailable?'unavailable':'')}>{unavailable?'Unavailable':sellableQuantity(p).toLocaleString('en-UG',{maximumFractionDigits:4})+' in stock'}</span></span><RetailProductImage product={p}/><strong>{p.name}</strong><small>{p.sku} · {p.unit}</small><span className="rc-product-price">UGX {fmt(p.price?.retail_price)}<Plus size={18}/></span></button>
 })}</div>}
 {productCount>50&&<div className="rp-heading rc-pagination"><button aria-label="Previous products" disabled={productPage===0||productsLoading} onClick={()=>setProductPage(n=>n-1)}><ChevronLeft size={17}/> Previous</button><small>Page {productPage+1} of {Math.ceil(productCount/50)}</small><button aria-label="Next products" disabled={productsLoading||(productPage+1)*50>=productCount} onClick={()=>setProductPage(n=>n+1)}>Next <ChevronRight size={17}/></button></div>}
 {cart.length>0&&<button className="rp-primary rc-mobile-basket" onClick={()=>{basketRef.current?.focus({preventScroll:true});basketRef.current?.scrollIntoView({block:'start',behavior:'auto'})}}><ShoppingCart size={18}/> View basket ({cart.length})</button>}
 </section><aside className="rp-panel rc-checkout-side" aria-label="Basket and checkout">
 <section ref={basketRef} tabIndex={-1} className="rc-basket"><div className="rp-heading"><h2><ShoppingCart size={19}/> Current basket</h2><span className="rp-count">{cart.length} {cart.length===1?'line':'lines'}</span></div>
 <div className="rc-actions"><button disabled={blocked||scanning||!!failedScans.length||!cart.length||!!held} onClick={hold}><Pause size={15}/> Hold <kbd>F4</kbd></button><button disabled={blocked||scanning||!!failedScans.length||!!cart.length||!held} onClick={recall}><RotateCcw size={15}/> Recall {held?'(1)':''} <kbd>F7</kbd></button><button disabled={blocked||scanning||!cart.length} onClick={()=>void clearBasket()}><Trash2 size={15}/> Clear</button></div>
 <div className="rc-basket-lines" role="region" aria-label="Basket items" tabIndex={cart.length?0:undefined}>
 {cart.map(l=>{
  const q=quote?.lines.find(v=>v.offer===l.offer)
  return <article className="rc-basket-line" key={l.offer}>
   <div className="rc-basket-photo"><RetailProductImage product={l.product}/></div>
   <div className="rc-line-name"><strong title={l.product.name}>{l.product.name}</strong><small title={l.product.sku}>{q?'UGX '+fmt(q.unit_price)+' / '+l.product.unit:'Checking price · '+l.product.unit}</small></div>
   <button type="button" className="rc-remove" disabled={blocked||scanning} onClick={()=>setCart(old=>old.filter(v=>v.offer!==l.offer))} aria-label={'Remove '+l.product.name}><Trash2 size={15}/></button>
   <div className="rc-quantity"><button type="button" disabled={blocked||scanning} aria-label={'Decrease '+l.product.name} onClick={()=>adjust(l.offer,-1)}><Minus size={14}/></button><input aria-label={l.product.name+' quantity'} inputMode={l.product.weighted?'decimal':'numeric'} value={l.quantity} disabled={blocked||scanning} onChange={e=>{const v=e.target.value;if(/^\d{0,6}(\.\d{0,4})?$/.test(v))setCart(old=>old.map(x=>x.offer===l.offer?{...x,quantity:v}:x))}}/><button type="button" disabled={blocked||scanning} aria-label={'Increase '+l.product.name} onClick={()=>adjust(l.offer,1)}><Plus size={14}/></button></div>
   <div className="rc-line-total"><small>Total</small><strong>{q?'UGX '+fmt(q.gross):'—'}</strong></div>
  </article>
 })}
 {!cart.length&&<div className="rc-empty"><ShoppingCart size={30}/><strong>Your basket is empty</strong><p>Scan a barcode or select a product.</p></div>}
 </div>
 {quoteError&&<p role="alert" className="rc-error">{quoteError}</p>}{quoting&&<p className="rc-quote-status" role="status">Checking server prices and available stock…</p>}
 </section>
 <section className="rc-payment" aria-label="Payment summary">
 <div className="rc-summary"><span>Net sales (excl. tax)</span><b>{cart.length?fmt(quote?.net):fmt(0)}</b><span>VAT / tax</span><b>{cart.length?fmt(quote?.tax):fmt(0)}</b><span>Manual discounts</span><span className="rc-summary-note">Not enabled</span></div>
 <div className="rp-total" aria-live="polite"><span>Total payable {cart.length>0&&!quote?'· awaiting verified quote':''}</span><strong>UGX {cart.length?fmt(quote?.gross):fmt(0)}</strong></div>
 <fieldset className="rc-methods"><legend>Payment method</legend><div className="rc-method-grid">
  <div className="rc-method rc-method-active" aria-label="Cash, selected"><Banknote size={17}/><span>Cash</span><CheckCircle2 size={12} className="rc-method-check"/></div>
  <button type="button" disabled title="Card payments are not enabled"><CreditCard size={17}/> Card</button>
  <button type="button" disabled title="Mobile Money payments are not enabled"><Smartphone size={17}/> Mobile Money</button>
  <button type="button" disabled title="Split payments are not enabled"><Split size={17}/> Split</button>
 </div><small>Cash only · Other methods unavailable</small></fieldset>
 <div className="rc-cash-row"><label><span className="rc-cash-label">Cash received (UGX) <kbd aria-hidden="true">F8</kbd></span><input ref={cashInput} aria-label="Cash received (UGX)" value={cash} disabled={blocked} inputMode="decimal" placeholder="0.00" onChange={e=>setCash(e.target.value)}/></label><div className={'rc-change'+(due!==null&&tender!==null&&tender<due?' rc-shortfall':'')}><small>{due!==null&&tender!==null&&tender<due?'Balance due (UGX)':'Change due (UGX)'}</small><b>{due!==null&&tender!==null?fmt(Math.abs(tender-due)/100):'—'}</b></div></div>
 {Boolean(quote?.lots?.length)&&<details key={quote?.fingerprint} className="rc-lot-check" data-verified={confirmedLots===quote?.fingerprint}><summary><ShieldCheck size={17}/><span>Verify physical lots <small>{confirmedLots===quote?.fingerprint?'Verified':'Required before payment'}</small></span><ChevronDown size={16}/></summary><div className="rc-lot-body"><p>Match each item, batch, expiry and base-unit quantity. If goods differ, stop and correct the basket or contact stock control.</p><div className="rp-table"><table><thead><tr><th>Product</th><th>Batch</th><th>Expiry</th><th>Base units</th></tr></thead><tbody>{quote?.lots?.map(l=><tr key={l.batch_id}><td>{cart.find(x=>quote?.lines.find(q=>q.offer===x.offer&&q.item===l.item))?.product.name||l.item}</td><td>{l.batch_number}</td><td>{l.expiry_date||'Not dated'}</td><td>{l.quantity}</td></tr>)}</tbody></table></div><label><input type="checkbox" disabled={blocked||scanning} checked={confirmedLots===quote?.fingerprint} onChange={e=>setConfirmedLots(e.target.checked?quote?.fingerprint||'':'')}/> Physical goods match all allocated lots.</label></div></details>}
 {!enabled&&<p className="rc-payment-warning" role="status"><AlertCircle size={15}/> Cash sales are disabled. Do not accept payment.</p>}
 <button className="rp-primary rc-pay-button" disabled={!ready} onClick={submit} aria-label={(quote?'Charge UGX '+fmt(quote.gross):'Charge'+(!cart.length?' UGX '+fmt(0):''))+' — Confirm cash sale'}><Wallet size={19}/> <span>{quote?'Charge UGX '+fmt(quote.gross):'Charge'+(!cart.length?' UGX '+fmt(0):'')}</span><kbd>F12</kbd></button>
 <label className="rc-paper-setting"><ReceiptText size={16}/> Receipt paper<select value={paper} onChange={e=>setPaper(Number(e.target.value)===58?58:80)}><option value={80}>80 mm</option><option value={58}>58 mm</option></select></label>
 {last&&<div className="rc-receipt"><strong>{last.receipt_number}</strong><p>Recorded · UGX {fmt(last.gross)} · Change {fmt(last.change)}</p><button onClick={()=>{try{printThermal(last,paper)}catch(e){setError(errorMessage(e))}}}>Print receipt</button></div>}
 </section></aside></div>
 {historyOpen&&<FrontOfficeDialog title="Receipt history & reconciliation" subtitle="Review your own till receipts and recorded cash totals." wide onClose={()=>{setHistoryOpen(false);setError('')}} footer={<button className="rp-outline" onClick={()=>setHistoryOpen(false)}>Close</button>}>{error&&<p role="alert" className="rc-error">{error}</p>}<section className="rc-history"><label>Till<select value={historyTill} onChange={e=>{setHistoryTill(e.target.value);setHistoryPage(0)}}><option value="">Select own till</option>{tills.map(t=><option key={t.id} value={t.id}>{t.business_date} · {t.status} · {t.id.slice(0,8)}</option>)}</select></label>{tills.filter(t=>t.id===historyTill).map(t=><p key={t.id}>Opening UGX {fmt(t.opening_float)} · Sales {fmt(t.registered_cash_sales)} · Counted {fmt(t.closing_count)} · Variance {fmt(t.variance)}</p>)}
 <div className="rp-table"><table><thead><tr><th>Receipt</th><th>Total</th><th>Journal</th><th>Action</th></tr></thead><tbody>{history.map(r=><tr key={r.id}><td>{r.receipt_number}</td><td>{fmt(r.gross)}</td><td>{r.journal_status}</td><td><button onClick={()=>{try{printThermal(r,paper,'reprint')}catch(e){setError(errorMessage(e))}}}>Reprint</button></td></tr>)}</tbody></table></div>
 <div className="rc-actions"><button disabled={historyPage===0} onClick={()=>setHistoryPage(p=>p-1)}>Previous</button><span>Page {historyPage+1}</span><button disabled={(historyPage+1)*25>=historyCount} onClick={()=>setHistoryPage(p=>p+1)}>Next</button></div></section></FrontOfficeDialog>}
 <footer>Online pilot. Held baskets are temporary and not reserved. Printed receipts are internal, not fiscal invoices. No automatic offline sales or electronic payment claims.</footer></section>
}
