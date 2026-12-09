import {renderToStaticMarkup} from 'react-dom/server';
import {expect,test} from 'vitest';
import {ReviewPanel} from './review';

test('Review waits for a Host reply before it presents an empty approval queue',()=>{
 const html=renderToStaticMarkup(<ReviewPanel onRunsChanged={()=>{}}/>);
 expect(html).toContain('Connecting to the local FRAG Host');
 expect(html).not.toContain('0 pending');
 expect(html).not.toContain('Ready for FRAG calls');
});
