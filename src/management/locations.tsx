import {useEffect,useState} from 'react';
import {codexReview,request} from './client';
import {Icon} from './icons';
type Locations={stateRoot:string;hostRoot:string;storageRoot:string;storageSource:string;runtimeDatabase:string;indexRoot:string;evidenceMaxTokens:number};
export function LocationsPanel(){
  const [locations,setLocations]=useState<Locations>();const [error,setError]=useState('');
  const [open,setOpen]=useState(false);
  useEffect(()=>{if(!open)return;let current=true;void request('locations-info').then(value=>{if(current){setLocations(value);setError('');}}).catch(e=>{if(current)setError(e instanceof Error?e.message:'LOCATION_UNAVAILABLE');});return()=>{current=false;};},[open]);
  async function act(name:string){try{await request(name);setError('');}catch(e){setError(e instanceof Error?e.message:'LOCATION_UNAVAILABLE');}}
  return <details className="panel locations-panel" onToggle={e=>setOpen(e.currentTarget.open)}><summary>Folders & storage <span className="muted">Private state stays separate from sources</span></summary>
    {error&&<p role="alert" className="error">{error}</p>}
    {locations&&<dl className="path-list"><dt>Storage · {locations.storageSource}</dt><dd><code>{locations.storageRoot}</code></dd><dt>Private project state</dt><dd><code>{locations.stateRoot}</code></dd><dt>Runtime database</dt><dd><code>{locations.runtimeDatabase}</code></dd><dt>Index directory</dt><dd><code>{locations.indexRoot}</code></dd><dt>Host</dt><dd><code>{locations.hostRoot}</code></dd><dt>Evidence budget</dt><dd>{codexReview?'16 KiB; no native tokenizer':locations.evidenceMaxTokens || 'Host budget only, when available'}</dd></dl>}
    {!codexReview&&<div className="toolbar"><button onClick={()=>void act('state-open')}><Icon name="folder"/>Open private state</button><button onClick={()=>void act('settings-open')}>Configure locations…</button></div>}
    <p className="muted">Use Check index under a saved source for its current state. Stop/reload after changing state or Host; nothing is migrated, merged or deleted.</p>
  </details>;
}
