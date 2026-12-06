import {expect,test,vi} from 'vitest';
import type {ReactElement,ReactNode} from 'react';
const hooks=vi.hoisted(()=>({states:[] as unknown[],cursor:0,effects:[] as {deps:unknown[];cleanup?:()=>void}[]}));
vi.mock('react',async original=>({...await original<typeof import('react')>(),
  useState:(initial:unknown)=>{const i=hooks.cursor++;if(!(i in hooks.states))hooks.states[i]=initial;return [hooks.states[i],(value:unknown)=>{hooks.states[i]=typeof value==='function'?value(hooks.states[i]):value;}];},
  useEffect:(effect:()=>void|(()=>void),deps:unknown[])=>{const i=hooks.cursor++,previous=hooks.effects[i];if(!previous||deps.some((value,j)=>value!==previous.deps[j])){previous?.cleanup?.();hooks.effects[i]={deps,cleanup:effect()||undefined};}},
}));
vi.mock('./client',()=>({request:vi.fn(),codexReview:false}));
import {request} from './client';
import {LocationsPanel} from './locations';
type Node=ReactElement<Record<string,any>>;
function render(component:()=>ReactElement){hooks.cursor=0;const element=component() as Node;return (typeof element.type==='function'?(element.type as (props:Record<string,any>)=>ReactElement)(element.props):element) as Node;}
function nodes(node:ReactNode):Node[]{if(Array.isArray(node))return node.flatMap(nodes);if(!node||typeof node!=='object'||!('props' in node))return [];const value=node as Node;return [value,...nodes(value.props.children)];}
function reset(){hooks.effects.forEach(effect=>effect?.cleanup?.());hooks.states=[];hooks.effects=[];hooks.cursor=0;vi.mocked(request).mockReset();}
test('Settings reads the actual project database and ignores a stale response after close/reopen',async()=>{
  reset();let finishOld!:(value:unknown)=>void;
  vi.mocked(request).mockImplementationOnce(()=>new Promise(resolve=>{finishOld=resolve;}));
  const view=render(()=> <LocationsPanel/>);
  expect(request).not.toHaveBeenCalled();
  view.props.onToggle({currentTarget:{open:true}});render(()=> <LocationsPanel/>);
  expect(request).toHaveBeenCalledExactlyOnceWith('locations-info');
  view.props.onToggle({currentTarget:{open:false}});render(()=> <LocationsPanel/>);
  const fresh={stateRoot:'state',hostRoot:'host',storageRoot:'root',storageSource:'VS Code globalStorageUri',runtimeDatabase:'state/runtime.sqlite3',indexRoot:'state/rag/native',evidenceMaxTokens:1234};
  vi.mocked(request).mockResolvedValueOnce(fresh);
  view.props.onToggle({currentTarget:{open:true}});render(()=> <LocationsPanel/>);await Promise.resolve();
  expect(hooks.states[0]).toEqual(fresh);finishOld({...fresh,stateRoot:'old'});await Promise.resolve();
  expect(hooks.states[0]).toEqual(fresh);expect(request).toHaveBeenCalledTimes(2);
  const code=nodes(render(()=> <LocationsPanel/>)).filter(item=>item.type==='code').map(item=>item.props.children);
  expect(code).toContain('state/runtime.sqlite3');expect(code).toContain('state/rag/native');
  reset();
});
