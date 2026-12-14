// Synthetic browser evidence, not production telemetry or measured INP.
export function installObservers(){
 const samples={longTasks:[],shifts:[],paint:{},supported:[]}
 window.__axisUXEvidence=samples
 const supported=PerformanceObserver.supportedEntryTypes||[]
 for(const type of ['longtask','layout-shift','paint']){
  if(!supported.includes(type))continue
  try{
   const observer=new PerformanceObserver(list=>{
    for(const e of list.getEntries()){
     if(type==='longtask')samples.longTasks.push(e.duration)
     if(type==='layout-shift'&&!e.hadRecentInput)samples.shifts.push({value:e.value,time:e.startTime})
     if(type==='paint')samples.paint[e.name]=e.startTime
    }
   })
   observer.observe({type,buffered:true});samples.supported.push(type)
  }catch{/* unsupported instrumentation is reported as null */}
 }
}
export function percentile(values,p){
 if(!values.length)return null
 const sorted=[...values].sort((a,b)=>a-b)
 return sorted[Math.max(0,Math.min(sorted.length-1,Math.ceil(p*sorted.length)-1))]
}
export function maxLayoutShiftWindow(shifts){
 let best=0,total=0,first=null,last=null
 for(const e of [...shifts].sort((a,b)=>a.time-b.time)){
  if(first===null||e.time-last>1000||e.time-first>5000){first=e.time;total=0}
  total+=e.value;last=e.time;best=Math.max(best,total)
 }
 return best
}
export async function collectEvidence(page,axePath){
 const raw=await page.evaluate(async()=>{
  const frames=[]
  await new Promise(resolve=>{
   let previous=null
   function frame(t){if(previous!==null)frames.push(t-previous);previous=t
    if(frames.length>=30)resolve();else requestAnimationFrame(frame)}
   requestAnimationFrame(frame)
  })
  const nav=performance.getEntriesByType('navigation')[0]
  const s=window.__axisUXEvidence||{supported:[],longTasks:[],shifts:[],paint:{}}
  return {domContentLoadedMs:nav?.domContentLoadedEventEnd||null,loadMs:nav?.loadEventEnd||null,
   firstContentfulPaintMs:s.paint['first-contentful-paint']??null,frames,
   longTasks:s.supported.includes('longtask')?s.longTasks:null,
   shifts:s.supported.includes('layout-shift')?s.shifts:null,
   horizontalOverflowPx:Math.max(0,document.documentElement.scrollWidth-innerWidth),
   unmappedIcons:document.querySelectorAll('[data-icon-unmapped]').length}
 })
 const {frames,longTasks,shifts,...navigation}=raw
 await page.addScriptTag({path:axePath})
 const findings=await page.evaluate(async()=>{
  const r=await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})
  return r.violations.map(v=>({id:v.id,impact:v.impact,help:v.help,affectedNodes:v.nodes.length}))
 })
 return {metrics:{...navigation,idleFrameIntervalP95Ms:percentile(frames,.95),longTaskCount:longTasks?.length??null,maxLongTaskMs:longTasks===null?null:Math.max(0,...longTasks),observedLayoutShift:shifts===null?null:maxLayoutShiftWindow(shifts)},accessibility:findings}
}
export function summarizeEvidence(evidence){
 return {scenarios:evidence.length,scenariosWithOverflow:evidence.filter(x=>x.metrics.horizontalOverflowPx>2).length,scenariosWithUnmappedIcons:evidence.filter(x=>x.metrics.unmappedIcons>0).length,scenariosWithAccessibilityFindings:evidence.filter(x=>x.accessibility.length).length}
}
