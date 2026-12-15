"""User-visible connection operations, no real credentials or production installation."""
from conftest import approval
import asyncio
import json
from hashlib import sha256
from pathlib import Path
import os
import shutil
import socket
import subprocess
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from frag_api.codex_host import CodexHost
from frag_api.codex_mcp import create_server
from frag_api.codex_protocol import MAX_WIRE_BYTES, open_identity, project_paths, publish_endpoint
from frag_api.errors import PluginValidationError
from frag_api.fc_connection import ensure_bundled_reader
from frag_api.fc_reader import FC_API_VERSION, FC_VERSION, install_fc
from frag_api.main import create_app


from frag_api.request_spec import fingerprint

SECRET = 'synthetic-private-connection-secret'
AUTH = {'Authorization': 'Bearer ' + 'x' * 64}


def config(token=SECRET, workspace='synthetic', *, port=5174):
    return ('FINANCE_CORE_PLUGIN_API_URL=http://127.0.0.1:8788\n'
        f'FINANCE_CORE_PLUGIN_UI_URL=http://127.0.0.1:{port}\n'
        f'FINANCE_CORE_PLUGIN_READ_TOKEN={token}\n'
        f'FINANCE_CORE_PLUGIN_RECORDS_JSON={{"{workspace}":[]}}\n')


def import_fc(api, text=None):
    return api.post('/api/manage/fc-connection-import', json={'configuration': config() if text is None else text})


@pytest.fixture
def fc_service(monkeypatch):
    items, facts, calls = {}, {}, []
    controls = {'apiVersion': FC_API_VERSION, 'tokens': {SECRET}, 'vault': 'synthetic', 'catalog_vault': 'synthetic',
        'grant': {'mode': 'living', 'itemIds': []}, 'scopes': ['ledger:read']}
    def serve(request):
        assert request.method == 'GET'
        path = request.url.path
        calls.append(path)
        if request.headers['authorization'].removeprefix('Bearer ') not in controls['tokens']:
            return httpx.Response(401, json={})
        if path == '/api/v3/health':
            value = {'status': 'ok', 'service': 'finance-core', 'serviceVersion': '3.14.2',
                     'apiVersion': controls['apiVersion'], 'supportedApiVersions': [FC_API_VERSION]}
        elif path == '/api/v3/access-token-self':
            value = {'data': {'actorKind':'token', 'status':'active', 'workspaceIds':[controls['vault']],
                'scopes':controls['scopes'], 'readGrant':controls['grant']}}
        elif path == '/api/v3/workspaces':
            value = {'data': [{'id':controls['vault'], 'displayName':'Synthetic Vault', 'kind':'sandbox', 'status':'active'}]}
        elif path.endswith('/reader/catalog'):
            value = {'workspaceId':controls['catalog_vault'], 'readOnly':True,
                'data': {'schemaVersion':1, 'readGrant':controls['grant'], 'items':list(items.values())}}
        elif path in facts:
            value = {'workspaceId':controls['vault'], 'readOnly':True, 'data':facts[path]}
        else:
            pytest.fail('Unexpected FC endpoint: '+path)
        return httpx.Response(200, json=value)
    real = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: real(**{**kw, 'transport': httpx.MockTransport(serve)}))
    return items, facts, calls, controls


@pytest.fixture
def fc_case(tmp_path, fc_archive, fc_service):
    state = tmp_path / 'state'; state.mkdir(); install_fc(fc_archive, state)
    return state, *fc_service


def account(index):
    key = f'cash-{index:02}'
    item_id = 'account:' + sha256(('account\0'+key).encode()).hexdigest()[:32]
    label = f'Living cash {index:02}'
    data = {'schemaVersion':1,'kind':'account','segment':'living','label':label,'itemId':item_id,
        'content':{'account':{'id':key,'name':label,'segment':'living'},'observations': [
            {'id':'observation-one','subjectId':key,'kind':'balance','observedDate':'2026-08-18','currency':'CNY',
             'amount':'102.34','confirmed':True}], 'postings':[], 'repayments':[]},
        'coverage':{'selectionOnly':True,'externalCompleteness':'unknown','financialAdviceReady':False}}
    return {'id':item_id,'label':label,'kind':'account','segment':'living'}, {**data,'revision':fingerprint(data)}


def auth_scope(api, records, *, revision=0, workspace='synthetic', connection=None):
    if connection is None:
        connection = api.post('/api/manage/fc-connection-check', json={}).json()['connectionRevision']
    return api.post('/api/manage/source-save', json={'id':'finance-core','kind':'fc','approved':True,'revision':revision,
        'fcSelection':{'workspaceId':workspace,'recordIds':records}, 'connectionRevision':connection})


@pytest.mark.parametrize('change', ['extra-key','duplicate-key','remote-url','two-vaults','duplicate-vault','large','bad-shape','deep'])
def test_invalid_import_refuses_before_http(fc_case, change):
    state, _, _, calls, _ = fc_case
    text = config()
    if change == 'extra-key': text += 'OPENAI_API_KEY=synthetic-unused-secret\n'
    if change == 'duplicate-key': text += config()
    if change == 'remote-url': text = text.replace('http://127.0.0.1:8788', 'https://example.com:8788')
    if change == 'two-vaults': text = text.replace('{"synthetic":[]}', '{"synthetic":[],"other":[]}')
    if change == 'duplicate-vault': text = text.replace('{"synthetic":[]}', '{"synthetic":[],"synthetic":[]}')
    if change == 'large': text += '#' * 16384
    if change == 'bad-shape': text = text.replace('[]', 'null')
    if change == 'deep': text = text.replace('[]', '[' * 3000 + ']' * 3000)
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        response = import_fc(api, text)
        assert response.status_code == 409 and SECRET not in response.text
        assert not calls and not (state / 'fc.env').exists()


@pytest.mark.parametrize('content', ['', 'synthetic-secret-in-nonprivate-file'])
def test_existing_nonprivate_file_is_not_repaired_or_overwritten(fc_case, monkeypatch, content):
    state, _, _, calls, _ = fc_case
    path = state / 'fc.env'; path.write_text(content)
    monkeypatch.setattr('frag_api.fc_connection.private_acl', lambda *_, **__: False)
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        response = import_fc(api)
        assert response.status_code == 409 and 'synthetic-secret' not in response.text
        assert not calls and path.read_text() == content


def test_connection_validates_before_atomic_replace_and_changed_auth_cannot_reuse_approval(fc_case):
    state, items, facts, _, controls = fc_case
    item, data = account(0)
    items[item['id']] = item
    facts['/api/v3/workspaces/synthetic/reader/items/'+item['id']] = data
    rid = 'finance-item:'+item['id']
    read = {'operation':'read','workspaceId':'synthetic','recordIds':[rid]}
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        catalog = import_fc(api, '\ufeff' + config().replace('\n','\r\n'))
        assert catalog.status_code == 200 and catalog.json()['items'] == [item]
        assert SECRET not in catalog.text and catalog.json()['approvalCurrent'] is False
        assert auth_scope(api,[rid],workspace='other').status_code == 403
        assert auth_scope(api,[rid]).status_code == 200
        path = state/'fc.env'; original = path.read_bytes(); stamp = path.stat().st_mtime_ns
        pending = api.post('/api/tools/frag_fc_read', json=read).json()
        for control, value in [('apiVersion','3.11.0'),('catalog_vault','other'),('scopes',['ledger:read','ledger:write'])]:
            previous = controls[control]; controls[control] = value
            bad = import_fc(api, config(port=5175))
            assert bad.status_code == 409 and SECRET not in bad.text and path.read_bytes() == original
            controls[control] = previous
        assert import_fc(api,config('synthetic-invalid')).status_code == 409 and path.stat().st_mtime_ns == stamp
        assert import_fc(api).json()['approvalCurrent'] is True and path.stat().st_mtime_ns == stamp
        assert api.post('/api/tools/complete', json=approval(pending)).status_code == 200
        pending = api.post('/api/tools/frag_fc_read', json=read).json()
        assert import_fc(api,config(port=5175)).json()['approvalCurrent'] is False
        assert path.read_bytes() != original and not list(state.glob('.fc-import-*.tmp'))
        assert auth_scope(api, [rid], revision=1, connection=catalog.json()['connectionRevision']).status_code == 409
        assert api.post('/api/tools/complete', json=approval(pending)).status_code != 200
        assert api.post('/api/tools/frag_fc_read', json=read).status_code == 403
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        assert api.post('/api/tools/frag_fc_read', json=read).status_code == 403
        assert auth_scope(api,[rid],revision=1).status_code == 200
        assert api.post('/api/tools/frag_fc_read', json=read).status_code == 200


def test_changed_config_or_revoked_grant_refuses_pending_delivery(fc_case):
    state, items, facts, calls, controls = fc_case
    item, data = account(0)
    items[item['id']] = item
    facts['/api/v3/workspaces/synthetic/reader/items/' + item['id']] = data
    rid = 'finance-item:' + item['id']
    read = {'operation':'read', 'workspaceId':'synthetic', 'recordIds':[rid]}
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        assert import_fc(api).status_code == 200 and auth_scope(api, [rid]).status_code == 200
        prepared = api.post('/api/tools/frag_fc_read', json=read).json()
        controls['tokens'].clear()
        assert api.post('/api/tools/complete', json=approval(prepared)).status_code == 409
        run = api.post('/api/manage/run-get', json={'runId':prepared['runId']}).json()
        assert run['status'] == 'failed' and run['pack'] is None

        controls['tokens'].add(SECRET)
        prepared = api.post('/api/tools/frag_fc_read', json=read).json()
        with (state / 'fc.env').open('a', encoding='utf-8') as handle:
            handle.write('# synthetic external edit\n')
        calls.clear()
        assert api.post('/api/tools/complete', json=approval(prepared)).status_code == 409
        assert api.post('/api/manage/overview', json={}).json()['fcState'] == 'connection_required'
        assert not calls
        assert import_fc(api).json()['approvalCurrent'] is False


@pytest.mark.parametrize('published', [False, True])
def test_codex_fc_read_releases_only_approved_evidence_and_rechecks_live_grant(tmp_path, fc_archive, fc_service, published):
    items, facts, calls, controls = fc_service
    item, fact = account(0)
    items[item['id']] = item
    controls['grant'] = {'mode': 'selected', 'itemIds': [item['id']]}
    day = '2026-08-18'
    endpoint = '/api/v3/workspaces/synthetic/reader/' + ('published-living-balances/' if published else 'items/') + item['id']
    record_id = 'finance-item:' + item['id']
    read = {'operation': 'read', 'workspaceId': 'synthetic', 'recordIds': [record_id]}
    if published:
        record_id = f"published-living-balance:{item['id']}:{day}"
        data = {'accountItemId': item['id'], 'label': item['label'], 'observedDate': day, 'amount': '216.34',
            'currency': 'CNY', 'publishedRecordId': 'synthetic-living-publication', 'publishedRevision': 1}
        fact = {**data, 'revision': fingerprint(data)}
        read = {'operation': 'published_balance', 'account': item['label'], 'observedDate': day}
    facts[endpoint] = fact

    async def run():
        project, installation = tmp_path / 'project', tmp_path / 'installation'
        (project / '.git').mkdir(parents=True)
        bundled = installation / f'resources/finance-core/finance-core-frag-plugin-v{FC_VERSION}.zip'
        bundled.parent.mkdir(parents=True)
        shutil.copyfile(fc_archive, bundled)
        configuration = tmp_path / 'synthetic.env'
        configuration.write_text(config(), encoding='utf-8')
        workspace, state, identity = project_paths(project, tmp_path / 'private', installation)
        open_identity(state, identity)
        host = CodexHost(workspace, state, installation, enable_fc=True)
        repository = host.api.state.tools.repository
        async with host.api.router.lifespan_context(host.api):
            server = await asyncio.start_server(host.client, '127.0.0.1', 0, limit=MAX_WIRE_BYTES)
            async with server:
                publish_endpoint(state, identity, server.sockets[0].getsockname()[1], host.key)
                imported = (await host.manage('fc-import-file', {'path': str(configuration)}))['value']
                assert imported['approvalCurrent'] is False and imported['items'] == [item]
                async with create_connected_server_and_client_session(create_server(state, identity, enable_fc=True)) as mcp:
                    before = list(calls)
                    unselected = await mcp.call_tool('frag_fc_read', read)
                    assert unselected.isError and unselected.content[0].text == 'NOT_FOUND'
                    assert calls == before and not host.reviews.queue()
                    saved = await host.manage('source-save', {'id': 'finance-core', 'kind': 'fc', 'approved': True,
                        'revision': 0, 'fcSelection': {'workspaceId': 'synthetic', 'recordIds': [record_id]},
                        'connectionRevision': imported['connectionRevision']})
                    assert 'value' in saved
                    if published:
                        for wrong in ({'observedDate': '2026-08-19'}, {'account': 'Living cash'}, {'account': 'Other account'}):
                            refused = await mcp.call_tool('frag_fc_read', {**read, **wrong})
                            assert refused.isError and refused.content[0].text == 'POLICY_REJECTED'
                        assert endpoint not in calls and not host.reviews.queue()
                    for changed in (['none', 'revision', 'grant'] if published else ['none', 'grant']):
                        pending = asyncio.create_task(mcp.call_tool('frag_fc_read', read))
                        async with asyncio.timeout(8):
                            while not (queue := (await host.manage('review-queue', {}))['pending']):
                                await asyncio.sleep(.02)
                        key = queue[0]['runId']
                        assert queue == [{'runId': key, 'tool': 'frag_fc_read'}]
                        preview = await host.manage('review-preview', {'runId': key})
                        assert not pending.done() and repository.get(key).pack is None
                        assert SECRET not in preview['payload']
                        if changed == 'grant':
                            controls['tokens'].clear()
                        if changed == 'revision':
                            updated = {**data, 'publishedRevision': 2, 'amount': '216.35'}
                            facts[endpoint] = {**updated, 'revision': fingerprint(updated)}
                        assert (await host.manage('review-decision', {'runId': key, 'digest': preview['digest'],
                            'approve': True})) == {'recorded': True}
                        result = await asyncio.wait_for(pending, 8)
                        final = repository.get(key)
                        assert not host.reviews.queue()
                        if changed != 'none':
                            error = 'REVISION_CONFLICT' if changed == 'revision' else 'FC_ARTIFACT_OR_CONFIG_INVALID'
                            assert result.isError and result.content[0].text == error
                            assert final.status == 'failed' and final.pack is None
                            facts[endpoint] = fact
                        else:
                            assert not result.isError and result.content[0].text == preview['payload']
                            value = json.loads(json.loads(preview['payload'])['evidence'][0]['text'].split('\n', 1)[1])
                            assert value == fact
                            assert final.status == 'completed' and final.result_digest == preview['digest']
    asyncio.run(run())


def test_large_approval_paginated_metadata_and_batch_bound_reads(fc_case):
    state, items, facts, calls, _ = fc_case
    for i in range(14):
        item, data = account(i); items[item['id']] = item
        facts['/api/v3/workspaces/synthetic/reader/items/'+item['id']] = data
    records = ['finance-item:'+key for key in list(items)[:13]]
    with TestClient(create_app(state,'x'*64),headers=AUTH) as api:
        assert import_fc(api).status_code == 200 and auth_scope(api,records).status_code == 200
        for page, count in [(1,10),(2,3),(3,0)]:
            pack = api.post('/api/tools/frag_fc_read', json={'operation':'list','kind':'account','query':'living CASH','page':page}).json()
            data = pack['discovery']
            assert data['totalMatches'] == 13 and data['nextPage'] == (2 if page == 1 else None)
            assert len(data['scopes'][0]['records']) == count and all(v['id'] in records for v in data['scopes'][0]['records'])
            assert not pack['evidence'] and not pack['memoryBackground']
            assert api.post('/api/tools/complete',json=approval(pack)).status_code == 200
        missing = api.post('/api/tools/frag_fc_read',json={'operation':'list','query':'cash 13'}).json()
        assert missing['discovery']['totalMatches'] == 0
        assert not any('/reader/items/' in p or '/reports/' in p for p in calls)
        read = {'operation':'read','workspaceId':'synthetic','recordIds':records[:1]}
        assert api.post('/api/tools/frag_fc_read',json={**read,'workspaceId':'other'}).status_code == 403
        assert api.post('/api/tools/frag_fc_read',json={**read,'recordIds':records[:11]}).status_code == 422
        one = api.post('/api/tools/frag_fc_read',json=read).json()
        both = api.post('/api/tools/frag_fc_read',json={**read,'recordIds':records[:2]}).json()
        assert one['sourceBindings'][0] == both['sourceBindings'][0]
        observation = json.loads(one['evidence'][0]['text'].split('\n',1)[1])['content']['observations'][0]
        assert (observation['amount'],observation['observedDate'],observation['currency'],observation['confirmed']) == ('102.34','2026-08-18','CNY',True)
        assert api.post('/api/tools/complete',json=approval(one)).status_code == 200
        changed = api.post('/api/tools/frag_fc_read',json={'operation':'list'}).json()
        del items[records[0].removeprefix('finance-item:')]
        assert api.post('/api/tools/complete',json=approval(changed)).status_code == 409
        assert api.post('/api/tools/complete',json=approval(both)).status_code == 403
        assert api.post('/api/tools/frag_fc_read',json=read).status_code == 403


def test_individually_approved_portfolio_review_preserves_fc_pnl_and_unknowns(fc_case):
    state, items, facts, calls, controls = fc_case
    key, as_of = 'a'*64, '2026-09-30'
    item_id = 'portfolio-review:'+key
    label = 'Portfolio review 2026-09-30 (aaaaaaaa)'
    summary = {'schema_version':1,'contract':'pl-nonaccounting-review-summary-v1','recipient':'Finance Core',
        'pl_target_version':'0.6.0','vault':'synthetic','plan_sha256':'b'*64,'protocol_sha256':'c'*64,
        'reconciliation_sha256':'d'*64,'as_of':as_of,'checkpoints':2,
        'counts':{'pending':0,'missing':0,'needs-evidence':1,'reconciled':1},'deposit_divergences':0,
        'fc_gap_checkpoints':1,'unresolved_fc_gap_checkpoints':1,
        'limits':['non-accounting','no-pnl','no-holdings','human-attestations','no-orders']}
    request_bytes = (json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2) + '\n').encode()
    receipt = {'id':key,'contract':summary['contract'],'requestSha256':sha256(request_bytes).hexdigest(),
        'planSha256':'b'*64,'protocolSha256':'c'*64,'reconciliationSha256':'d'*64,'asOf':as_of,
        'approvedAt':'2026-10-01T08:00:00+08:00','receivedAt':'2026-10-01T08:01:00+08:00'}
    outcome = {'fromDate':'2026-09-01','asOf':as_of,'holdingAccountIds':['positions'],'realizedAccountIds':['gain'],
        'valuationBasis':'latest-recorded-same-currency-quote-through-as-of','externalCompleteness':'unknown',
        'holdings':[{'lotId':'lot-one','accountId':'positions','commodityCode':'DEMO','acquiredDate':'2026-09-05',
            'originalUnits':'2','remainingUnits':'1','originalCost':'10','remainingCost':'5','costCommodityCode':'CNY',
            'latestPrice':'20','priceAsOf':as_of,'marketValue':'20','unrealizedPnL':'15'}],
        'currencies':[{'currency':'CNY','missingPriceCount':0,'unattributedDisposalCount':0,'unrealizedPnL':'15','realizedPnL':'20'},
                      {'currency':'USD','missingPriceCount':1,'unattributedDisposalCount':0,'unrealizedPnL':None,'realizedPnL':'0'}]}
    data = {'schemaVersion':1,'kind':'portfolio-review','segment':'investment','itemId':item_id,'label':label,
        'content':{'receipt':receipt,'summary':summary,'outcome':outcome},
        'coverage':{'selectionOnly':True,'externalCompleteness':'unknown','financialAdviceReady':False}}
    endpoint = '/api/v3/workspaces/synthetic/reader/portfolio-reviews/'+key
    facts[endpoint] = {**data,'revision':fingerprint(data)}
    ordinary, _ = account(0); items[ordinary['id']] = ordinary
    item = {'id':item_id,'label':label,'kind':'portfolio-review','segment':'investment'}
    controls['grant'] = {'mode':'selected','itemIds':[ordinary['id'],item_id]}
    items[item_id] = item
    review = 'finance-item:'+item_id
    with TestClient(create_app(state,'x'*64),headers=AUTH) as api:
        assert import_fc(api).status_code == 200
        assert auth_scope(api,['finance-item:'+ordinary['id']]).status_code == 200
        read = {'operation':'read','workspaceId':'synthetic','recordIds':[review]}
        assert api.post('/api/tools/frag_fc_read',json=read).status_code == 403 and endpoint not in calls
        assert auth_scope(api,[review],revision=1).status_code == 200
        pack = api.post('/api/tools/frag_fc_read',json=read).json()
        result = api.post('/api/tools/complete',json=approval(pack))
        assert result.status_code == 200
        kept = json.loads(result.json()['evidence'][0]['text'].split('\n',1)[1])
        assert kept['content']['outcome'] == outcome and kept['content']['summary'] == summary
        assert SECRET not in result.text
        controls['grant'] = {'mode':'all','itemIds':[]}
        assert api.post('/api/tools/frag_fc_read',json=read).status_code == 409  # Wrong grant shape for review.
        del items[item_id]
        assert api.post('/api/tools/frag_fc_read',json=read).status_code == 403


@pytest.mark.parametrize('original', [
    '{"enabled":true,"version":"1.14.0"}',
    '{"enabled":true,"version":"1.12.1"}',
    '{"enabled":true,"version":12}',
    '{"enabled":false,"enabled":true,"version":"1.12.0"}',
    '{"enabled":true,"version":"1.12.0","unexpected":true}',
])
def test_host_declines_unknown_reader_or_ambiguous_pointer_without_touching_state(tmp_path, fc_archive, original):
    archive = tmp_path / f'resources/finance-core/finance-core-frag-plugin-v{FC_VERSION}.zip'
    archive.parent.mkdir(parents=True)
    shutil.copyfile(fc_archive, archive)
    state = tmp_path / 'state'
    pointer = state / 'plugins/finance-core/current.json'
    pointer.parent.mkdir(parents=True)
    pointer.write_text(original)
    private = state / 'fc.env'
    private.write_text('synthetic-unchanged')
    with pytest.raises(PluginValidationError, match='reader pointer'):
        ensure_bundled_reader(tmp_path, state)
    with TestClient(create_app(state, 'x' * 64, installation=tmp_path), headers=AUTH) as api:
        assert api.get('/api/health').status_code == 200
        assert api.post('/api/manage/fc-connection-check', json={}).status_code == 409
        assert import_fc(api).status_code == 409
    assert pointer.read_text() == original and private.read_text() == 'synthetic-unchanged'
    assert not (pointer.parent / 'versions').exists()


@pytest.mark.parametrize('disabled,legacy_version', [
    (False, '1.9.0'), (False, '1.10.0'), (False, '1.12.0'),
    (True, '1.9.0'), (True, '1.10.0'), (True, '1.14.0'),
])
def test_first_host_start_prepares_bundled_pinned_reader_without_credentials_or_financial_reads(tmp_path, fc_archive, disabled, legacy_version):
    installation, project, state = (tmp_path / name for name in ('installation', 'project', 'state'))
    for path in (installation, project, state):
        path.mkdir()
    resources = installation / 'resources/finance-core'; resources.mkdir(parents=True)
    shutil.copyfile(fc_archive, resources / f'finance-core-frag-plugin-v{FC_VERSION}.zip')
    legacy = state / 'plugins/finance-core/versions' / legacy_version / 'retained.txt'
    legacy.parent.mkdir(parents=True); legacy.write_text('Synthetic old version: retain for rollback.')
    pointer = state / 'plugins/finance-core/current.json'
    pointer.write_text(json.dumps({'enabled': not disabled, 'version': legacy_version}))
    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1', 0)); port = reserved.getsockname()[1]
    env = {**os.environ, 'FRAG_EXTENSION_TOKEN': 'x' * 64,
        'PYTHONPATH': str(Path(__file__).resolve().parents[1]), 'PYTHONDONTWRITEBYTECODE': '1'}
    process = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', '-m', 'frag_api.host',
        '--installation', str(installation), '--workspace', str(project), '--state-dir', str(state), '--port', str(port)],
        cwd=installation, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', headers={'Authorization': 'Bearer ' + 'x' * 64}, trust_env=False) as api:
            for _ in range(100):
                assert process.poll() is None, 'Owned synthetic Host exited before health became ready.'
                try:
                    if api.get('/api/health', timeout=.3).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.1)
            else:
                pytest.fail('Owned synthetic Host did not become ready.')
            assert api.get('/api/health').json()['serviceVersion'] == '1.17.0'
            overview = api.post('/api/manage/overview', json={}).json()
            assert overview['runs'] == []
            assert overview['fcState'] == ('not_installed_or_disabled' if disabled else 'connection_required')
            assert legacy.read_text() == 'Synthetic old version: retain for rollback.'
            assert not (state / 'fc.env').exists()
            current = json.loads(pointer.read_text())
            assert current == {'enabled': False, 'version': legacy_version} if disabled else current == {'enabled': True, 'version': FC_VERSION}
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_duplicate_host_cannot_upgrade_reader_files_owned_by_a_running_backend(tmp_path, fc_archive):
    installation, project, state = (tmp_path / name for name in ('installation', 'project', 'state'))
    for path in (installation, project, state): path.mkdir()
    resources = installation / 'resources/finance-core'; resources.mkdir(parents=True)
    shutil.copyfile(fc_archive, resources / f'finance-core-frag-plugin-v{FC_VERSION}.zip')
    pointer = state / 'plugins/finance-core/current.json'; pointer.parent.mkdir(parents=True)
    original = json.dumps({'enabled': True, 'version': '1.9.0'})
    pointer.write_text(original)
    with TestClient(create_app(state, 'x' * 64), headers={'Authorization': 'Bearer ' + 'x' * 64}) as owner:
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-m', 'frag_api.host', '--installation', str(installation),
            '--workspace', str(project), '--state-dir', str(state), '--port', '49152'], cwd=installation,
            env={**os.environ, 'FRAG_EXTENSION_TOKEN': 'x' * 64, 'PYTHONPATH': str(Path(__file__).resolve().parents[1])},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        assert result.returncode != 0
        assert pointer.read_text() == original
        assert owner.get('/api/health').status_code == 200
