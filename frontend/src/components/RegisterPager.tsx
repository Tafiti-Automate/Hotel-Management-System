import { Icon } from './Icon'
export default function RegisterPager({window:view,onPage,disabled=false}:{window:{page:number;pages:number;total:number;from:number;to:number};onPage:(page:number)=>void;disabled?:boolean}){
 if(view.total===0)return null
 return <div className="axis-register-pager" aria-label="Register pagination"><span role="status">{view.from.toLocaleString()}–{view.to.toLocaleString()} of {view.total.toLocaleString()}</span><div><button type="button" className="mc-action" aria-label="Previous page" disabled={disabled||view.page<=1} onClick={()=>onPage(view.page-1)}><Icon name="chevron_left" size={16}/>Previous</button><span>Page {view.page} of {view.pages}</span><button type="button" className="mc-action" aria-label="Next page" disabled={disabled||view.page>=view.pages} onClick={()=>onPage(view.page+1)}>Next<Icon name="chevron_right" size={16}/></button></div></div>
}
