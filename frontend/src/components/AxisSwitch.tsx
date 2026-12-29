import type { ReactNode } from 'react'
/** Controlled, keyboard-operable preference switch. Never implies a financial transaction. */
export default function AxisSwitch({label,checked,onChange,description,disabled=false,icon}:{label:string;checked:boolean;onChange:(checked:boolean)=>void;description?:string;disabled?:boolean;icon?:ReactNode}){
 return <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} className="axis-switch" onClick={()=>onChange(!checked)}>
  {icon&&<span className="axis-switch-icon" aria-hidden="true">{icon}</span>}
  <span className="axis-switch-copy"><strong>{label}</strong>{description&&<small>{description}</small>}</span>
  <span className="axis-switch-track" aria-hidden="true"><span className="axis-switch-thumb"/></span>
 </button>
}
