from conftest import approval
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import pytest
from fastapi.testclient import TestClient
from frag_api.main import create_app
from frag_api.request_spec import canonical_json, fingerprint
from frag_api.schemas.native import SearchInput, ReadInput, CompleteInput, SourceProfile
from frag_api.schemas.memory import MemoryCandidateRequest, MemoryPromotionRequest, MemoryRevisionRequest, MemoryConflictRequest, MemoryConflictResolutionRequest, MemoryVersionRequest
from frag_api.errors import PolicyRejectedError, RuntimeConflictError, RagIndexStaleError


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / 'kb'
    root.mkdir()
    (root / 'a.md').write_text('# Alpha\nEvidence alpha apples.\napi_key=synthetic-secret\n', encoding='utf8')
    (root / 'b.md').write_text('# Beta\nEvidence beta apples.\n', encoding='utf8')
    (root / 'excluded').mkdir()
    (root / 'excluded/private.md').write_text('apples forbidden subtree')
    (root / 'AGENTS.md').write_text('apples forbidden instructions')
    app = create_app(tmp_path / 'state', 'x' * 64)
    tools = app.state.tools
    profile = tools.repository.save_profile(SourceProfile(id='kb', root=str(root), approved=True, excludedPaths=['excluded']))
    try:
        yield root, tools, profile, app
    finally:
        tools.repository.close()


def search(tools, query='apples'):
    pack = tools.search(SearchInput(query=query, topK=10))
    return tools.complete(CompleteInput(**approval(pack)))


def test_multifile_search_read_and_source_change(setup):
    root, tools, profile, _ = setup
    assert tools.index('kb').build()['documentCount'] == 2
    pack = search(tools)
    assert {e['relativePath'] for e in pack['evidence']} == {'a.md','b.md'}
    assert 'synthetic-secret' not in canonical_json(pack)
    assert tools.repository.get(pack['runId']).result_digest == fingerprint(pack)
    read = tools.read(ReadInput(searchRunId=pack['runId'], evidenceIds=[pack['evidence'][0]['evidenceId']]))
    tools.complete(CompleteInput(**approval(read)))
    with pytest.raises(RuntimeConflictError):
        tools.complete(CompleteInput(**approval(read)))
    with pytest.raises(PolicyRejectedError):
        tools.read(ReadInput(searchRunId=pack['runId'], evidenceIds=['outside']))
    pending = tools.search(SearchInput(query='apples'))
    (root/'b.md').write_text('# Changed\napples changed')
    with pytest.raises(RagIndexStaleError):
        tools.complete(CompleteInput(**approval(pending)))
    tools.index('kb').build()
    (root/'b.md').unlink()
    with pytest.raises(RagIndexStaleError):
        tools.index('kb').ready()
    assert tools.index('kb').build()['documentCount'] == 1
    assert len(search(tools)['evidence']) == 1


def test_memory_manual_review_pins_and_legacy_are_readonly(setup):
    _, tools, profile, _ = setup
    tools.index('kb').build()
    pack = search(tools)
    candidate = tools.memory.candidate(MemoryCandidateRequest(runId=pack['runId'], text='Reviewed apple background'))
    active = tools.memory.promote(candidate.id, MemoryPromotionRequest(version=1, reviewed=True, note='Checked provenance and scope'))
    assert tools.memory.recommend('apple', tools.memory.sources(tools.repository.get(pack['runId'])))[0].id == active.id
    profile = tools.repository.save_profile(profile.model_copy(update={'selected_memory':[
        __import__('frag_api.schemas.memory', fromlist=['MemorySelection']).MemorySelection(memoryId=active.id, version=active.version)]}))
    pending = tools.search(SearchInput(query='apples'))
    assert pending['memoryBackground'][0]['version'] == active.version
    tools.memory.revise(active.id, MemoryRevisionRequest(version=active.version, text='Edited background'))
    with pytest.raises(PolicyRejectedError):
        tools.complete(CompleteInput(**approval(pending)))
    with tools.repository.connection() as db:
        db.execute('CREATE TABLE runs (id TEXT PRIMARY KEY, record TEXT NOT NULL)')
        body = json.dumps({'unknownLegacySchema':True,'preparedCall':{'doNotReplay':True}})
        db.execute('INSERT INTO runs VALUES (?,?)', ('old', body))
        legacy = active.model_copy(update={'id':'legacy','provenance_run_id':'old'})
        tools.memory._insert(db, legacy)
    assert tools.memory.records()[-1].id == active.id
    with pytest.raises(PolicyRejectedError):
        tools.memory.revise('legacy', MemoryRevisionRequest(version=legacy.version, text='Not permitted'))
    with closing(sqlite3.connect(tools.repository.path)) as db:
        assert db.execute('SELECT record FROM runs WHERE id="old"').fetchone()[0] == body


def test_private_api_strict_input_no_old_routes(setup):
    _, tools, _, app = setup
    client = TestClient(app)
    auth = {'authorization':'Bearer '+'x'*64}
    assert client.get('/api/health').status_code == 403
    assert client.get('/api/health', headers={**auth,'origin':'https://untrusted.example'}).status_code == 403
    assert client.get('/api/health', headers=auth).json()['serviceVersion'] == '1.17.0'
    for body in ['{"query":"apples","query":"other"}', '{"query":"apples","topK":NaN}', '{"query":"apples","path":"../secret"}']:
        assert client.post('/api/tools/frag_search', headers=auth, content=body).status_code == 422
    assert client.post('/api/manage/source-save', headers=auth, json={'id':'bad','root':'invalid','approved':1}).status_code == 422
    assert client.post('/api/tools/frag_search', headers=auth, content='x'*65537).status_code == 413
    for path in ['/api/agents/ahp','/api/research/preview','/api/harness/inference','/api/plugins']:
        assert client.get(path, headers=auth).status_code == 404
    tools.index('kb').build()
    pack = client.post('/api/tools/frag_search', headers=auth, json={'query':'apples'}).json()
    final = client.post('/api/tools/complete', headers=auth,
        json=approval(pack, [pack['evidence'][-1]['evidenceId']], tokens=17, budget=32)).json()
    assert len(final['evidence']) == len(pack['evidence'])-1
    assert tools.repository.get(pack['runId']).output_tokens == 17


def test_index_transaction_rollback_owner_lease_and_path_scope(setup):
    root, tools, profile, _ = setup
    index = tools.index('kb')
    index.build()
    revision = index.repository.snapshot().index_revision
    from frag_api.repositories.rag_index_repository import IndexDocument
    with pytest.raises(Exception):
        index.repository.rebuild([IndexDocument('duplicate','kb','kb','hash')]*2, [], [], 'bad', {})
    assert index.repository.snapshot().index_revision == revision
    from frag_api.repositories.tool_store import ToolStore
    with pytest.raises(OSError):
        ToolStore(tools.repository.path)
    from frag_api.services.source_index import SourceIndex
    with pytest.raises(PolicyRejectedError):
        SourceIndex(profile.model_copy(update={'excluded_paths':['../outside']}), tools.index_root)
    with pytest.raises(PolicyRejectedError):
        SourceIndex(profile.model_copy(update={'root':'relative'}), tools.index_root)


def test_profile_revision_cancellation_and_scope_changes(setup):
    _, tools, profile, _ = setup
    tools.index('kb').build()
    pending = tools.search(SearchInput(query='apples'))
    tools.complete(CompleteInput(runId=pending['runId'],cancelled=True))
    assert tools.repository.get(pending['runId']).status == 'cancelled'
    pending = tools.search(SearchInput(query='apples'))
    tools.repository.save_profile(profile.model_copy(update={'enabled':False}))
    with pytest.raises(PolicyRejectedError):
        tools.complete(CompleteInput(**approval(pending)))


def test_pending_and_rejected_payloads_stay_out_of_sqlite_overview_and_run_get(setup):
    _, tools, _, app = setup
    tools.index('kb').build()
    client = TestClient(app, headers={'authorization':'Bearer '+'x'*64})
    cases = [({}, 'failed'), ({'failure':'TOOL_RESULT_FAILED'}, 'failed'), ({'cancelled':True}, 'cancelled')]
    for request, end in cases:
        pending = client.post('/api/tools/frag_search', json={'query':'apples'}).json()
        key = pending['runId']
        for action, body in [('overview', {}), ('run-get', {'runId':key})]:
            response = client.post('/api/manage/'+action,json=body)
            assert 'Evidence alpha apples.' not in response.text and 'synthetic-secret' not in response.text
        client.post('/api/tools/complete', json={'runId':key,**request})
        with tools.repository.connection() as db:
            row = json.loads(db.execute('SELECT record FROM tool_runs WHERE id=?',(key,)).fetchone()[0])
        assert row['status'] == end and row['pack'] is None and not row['input'] and not row['sourceBindings']
        assert client.post('/api/tools/complete', json=approval(pending)).status_code == 409


@pytest.mark.parametrize("alter", ["wrong-payload", "above-host", "above-override", "missing-tokenizer"])
def test_approval_is_exact_and_never_overrides_budget(setup, alter):
    _, tools, _, app = setup
    tools.index('kb').build()
    client = TestClient(app, headers={'authorization':'Bearer '+'x'*64})
    pending = client.post('/api/tools/frag_search', json={'query':'apples'}).json()
    confirmed = approval(pending, tokens=10, budget=20, max_tokens=15)
    if alter == 'wrong-payload': confirmed['omittedEvidenceIds'] = [pending['evidence'][0]['evidenceId']]
    if alter == 'above-host': confirmed['hostTokenBudget'] = 8
    if alter == 'above-override': confirmed['maxTokens'] = 8
    if alter == 'missing-tokenizer':
        confirmed.update(tokenCount=None, hostTokenBudget=None)
    assert client.post('/api/tools/complete', json=confirmed).status_code == 403
    assert tools.repository.get(pending['runId']).pack is None


def test_cancellation_wins_during_revision_check_and_release_is_single_use(setup, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    _, tools, _, app = setup
    tools.index('kb').build()
    entered, resume = Event(), Event()
    auth = {'authorization':'Bearer '+'x'*64}
    original = tools.validate_current
    def slow(*args):
        entered.set()
        assert resume.wait(5)
        return original(*args)
    monkeypatch.setattr(tools, 'validate_current', slow)
    with TestClient(app, headers=auth) as client, ThreadPoolExecutor(max_workers=1) as pool:
        pending = client.post('/api/tools/frag_search',json={'query':'apples'}).json()
        result = pool.submit(client.post,'/api/tools/complete',json=approval(pending))
        try:
            assert entered.wait(5)
            assert client.post('/api/tools/complete',json={'runId':pending['runId'],'cancelled':True}).json() == {'cancelled':True}
        finally:
            resume.set()
        assert result.result(timeout=5).status_code == 409
        cancelled = tools.repository.get(pending['runId'])
        assert cancelled.status == 'cancelled' and cancelled.pack is None
        saved = client.post('/api/tools/frag_search',json={'query':'apples'}).json()
        assert client.post('/api/tools/complete',json=approval(saved)).status_code == 200
        for request in (approval(saved), {'runId':saved['runId'],'cancelled':True}):
            assert client.post('/api/tools/complete', json=request).status_code == 409
        assert tools.repository.get(saved['runId']).pack == saved


def test_expired_preview_cannot_be_completed(setup, monkeypatch):
    _, tools, _, app = setup
    tools.index('kb').build()
    with TestClient(app, headers={'authorization':'Bearer '+'x'*64}) as api:
        pending = api.post('/api/tools/frag_search', json={'query':'apples'}).json()
        deadline = tools._pending[pending['runId']].expires_at
        monkeypatch.setattr('frag_api.services.evidence_tools.monotonic', lambda: deadline)
        assert api.post('/api/tools/complete', json=approval(pending)).status_code == 409
        expired = tools.repository.get(pending['runId'])
        assert (expired.status, expired.error_code, expired.pack) == ('interrupted', 'PREVIEW_EXPIRED', None)


def test_legacy_receipt_decodes_without_reactivating_c(setup):
    _, _, _, app = setup
    from frag_api.schemas.workflow import WorkflowReceipt
    from synthetic.workflow_budget import WorkflowBudget
    receipt = WorkflowReceipt(id='a'*32, ruleVersion='recommendation-bounded-review-v1',
        revision=1, stage='finished', status='refused', reasonCode='REVIEW_MISSING',
        createdAt='2026-10-20T00:00:00+00:00', updatedAt='2026-10-20T00:00:01+00:00', budget=WorkflowBudget().snapshot())
    app.state.workflows.save(receipt)
    client = TestClient(app, headers={'authorization':'Bearer '+'x'*64})
    result = client.post('/api/manage/overview',json={}).json()
    assert result['workflowReceipts'][0]['reasonCode'] == 'REVIEW_MISSING'
    assert result['recommendations']['available'] is False


def test_exact_files_and_latex_evidence_retains_original_lines_without_includes(setup):
    root, tools, profile, _ = setup
    paper = root/'published/paper.tex'; paper.parent.mkdir()
    paper.write_text(r"""\documentclass{article}
\begin{document}
% private-comment-sentinel
\section{Liquidity}
Observed liquidity is 17 units. This is not a forecast.
\input{unapproved.tex}
\subsection{Limitations}
Uncertainty remains.
\end{document}
""",encoding='utf8')
    (paper.parent/'unapproved.tex').write_text('liquidity private-include-sentinel')
    for name in ['.private','Personal-Review','finance-captures','build']:
        path = root/name/'index.md'; path.parent.mkdir(); path.write_text('liquidity excluded sentinel')
        if name != 'build':
            with pytest.raises(PolicyRejectedError):
                from frag_api.services.source_index import SourceIndex
                SourceIndex(profile.model_copy(update={'included_paths':[name+'/index.md']}), tools.index_root)
    tools.repository.save_profile(profile.model_copy(update={'included_paths':['published/paper.tex'], 'excluded_paths':['build']}))
    assert tools.index('kb').build()['documentCount'] == 1
    found = search(tools,'liquidity')
    assert {item['relativePath'] for item in found['evidence']} == {'published/paper.tex'}
    item = next(item for item in found['evidence'] if 'Observed liquidity' in item['text'])
    assert item['locatorId'] == 'lines-4-6' and item['locatorLabel'] == 'Liquidity · lines 4–6'
    final = tools.read(ReadInput(searchRunId=found['runId'], evidenceIds=[item['evidenceId']]))
    delivered = tools.complete(CompleteInput(**approval(final)))
    assert 'private-include-sentinel' not in canonical_json(delivered) and 'private-comment-sentinel' not in canonical_json(delivered)
    assert str(root) not in canonical_json(delivered)
    (paper.parent/'later.tex').write_text('liquidity not automatically selected')
    assert tools.index('kb').status()['state'] == 'ready'


def test_redaction_handles_legacy_secret_fields_and_quoted_source_keys():
    from frag_api.services.runtime_policy import redact, redact_value
    assert 'synthetic-private-value' not in redact('{"api_key":"synthetic-private-value"}')
    assert redact_value({'nested':{'authorization':'synthetic-private-value'}})['nested']['authorization']=='[REDACTED_SECRET]'


def test_named_credentials_are_masked_in_text_and_structured_fields():
    from frag_api.services.runtime_policy import ordered_secrets, redact, redact_value

    for name in ('FINANCE_CORE_PLUGIN_READ_TOKEN', 'FRAG_EXTENSION_TOKEN', 'readToken'):
        assert 'synthetic-private' not in redact(f'{name}=synthetic-private')
        assert 'synthetic-private' not in redact(json.dumps({name: 'prefix " synthetic-private'}))
        assert redact_value({name: 'synthetic-private'})[name] == '[REDACTED_SECRET]'
    assert redact('Bearer synthetic-private-value') == '[REDACTED_SECRET]'
    value = 'synthetic-user@example.invalid:private-tail'
    assert redact(value, ordered_secrets('synthetic-user', value)) == '[REDACTED_SECRET]'
    assert redact_value({'readGrant': 'reviewed', 'tokenCount': 14}) == {'readGrant': 'reviewed', 'tokenCount': 14}


def test_heading_and_body_redaction_before_windowing_and_persistence(setup):
    root, tools, _, _ = setup
    (root / 'a.md').write_text(
        '# apples FINANCE_CORE_PLUGIN_READ_TOKEN=synthetic-headingmarker\n'
        'FRAG_EXTENSION_TOKEN=synthetic-bodymarker\nA public result.\n', encoding='utf8')
    index = tools.index('kb')
    index.build()
    assert index.search('headingmarker', 10)[0] == []
    assert index.search('bodymarker', 10)[0] == []
    with closing(sqlite3.connect(index.repository.path)) as db:
        for table in ('rag_parents', 'rag_chunks', 'rag_chunks_fts'):
            assert 'marker' not in str(db.execute(f'SELECT * FROM {table}').fetchall())
    pack = search(tools, 'apples ' + 'x' * 64)
    saved = tools.repository.get(pack['runId']).model_dump_json()
    assert 'A public result' in saved and '[REDACTED_SECRET]' in saved
    assert 'marker' not in saved and 'x' * 64 not in saved
    with closing(sqlite3.connect(index.repository.path)) as db, db:
        db.execute("UPDATE rag_documents SET chunk_strategy_version='markdown-hierarchy-v2'")
    assert index.status()['state'] == 'stale'
    with pytest.raises(RagIndexStaleError):
        index.search('apples', 10)
    assert index.build()['state'] == 'ready'


def test_restart_only_marks_new_prepared_deliveries_never_legacy(setup):
    _,tools,_,_=setup
    tools.index('kb').build()
    pending=tools.search(SearchInput(query='apples'))
    with tools.repository.connection() as db:
        db.execute('CREATE TABLE runs (id TEXT PRIMARY KEY, record TEXT NOT NULL)')
        db.execute('INSERT INTO runs VALUES (?,?)',('legacy','{"status":"in_flight","unknown":true}'))
    path=tools.repository.path
    tools.repository.close()
    from frag_api.repositories.tool_store import ToolStore
    reopened=ToolStore(path)
    try:
        assert reopened.get(pending['runId']).status=='interrupted'
        with reopened.connection() as db:
            assert json.loads(db.execute('SELECT record FROM runs WHERE id=?',('legacy',)).fetchone()[0])['status']=='in_flight'
    finally:
        reopened.close()


def test_memory_content_versions_review_revisions_and_unchanged_save(setup):
    _, tools, _, _ = setup
    tools.index('kb').build()
    pack = search(tools)
    candidate = tools.memory.candidate(MemoryCandidateRequest(runId=pack['runId'], text='First background'))
    active = tools.memory.promote(candidate.id, MemoryPromotionRequest(version=candidate.version, reviewed=True, note='Reviewed'))
    assert (candidate.content_version, candidate.version) == (1, 1)
    assert (active.content_version, active.version) == (1, 2)
    unchanged = tools.memory.revise(active.id, MemoryRevisionRequest(version=active.version, text='  First background  '))
    assert unchanged == active and len(tools.memory.versions(active.id)) == 2
    edited = tools.memory.revise(active.id, MemoryRevisionRequest(version=active.version, text='Second background'))
    assert (edited.content_version, edited.version, edited.status) == (2, 3, 'candidate')
    with pytest.raises(RuntimeConflictError):
        tools.memory.promote(edited.id, MemoryPromotionRequest(version=active.version, reviewed=True, note='Stale review'))
    promoted = tools.memory.promote(edited.id, MemoryPromotionRequest(version=edited.version, reviewed=True, note='Reviewed edit'))
    assert (promoted.content_version, promoted.version) == (2, 4)
    rescoped = tools.memory.revise(promoted.id, MemoryRevisionRequest(version=promoted.version, text=promoted.text, general=True))
    assert (rescoped.content_version, rescoped.version) == (3, 5)
    retired = tools.memory.retire(rescoped.id, MemoryVersionRequest(version=rescoped.version))
    assert (retired.content_version, retired.version) == (3, 6)


def test_historical_memory_content_versions_are_derived_without_row_rewrites(setup):
    _, tools, _, _ = setup
    tools.index('kb').build()
    pack = search(tools)
    candidate = tools.memory.candidate(MemoryCandidateRequest(runId=pack['runId'], text='Original'))
    active = tools.memory.promote(candidate.id, MemoryPromotionRequest(version=1, reviewed=True, note='Reviewed'))
    tools.memory.revise(active.id, MemoryRevisionRequest(version=active.version, text='Changed'))
    with tools.repository.connection() as db:
        rows = db.execute('SELECT version,record FROM memory_versions WHERE id=? ORDER BY version',(active.id,)).fetchall()
        for revision, body in rows:
            value = json.loads(body)
            value.pop('contentVersion', None)
            db.execute('UPDATE memory_versions SET record=? WHERE id=? AND version=?',(json.dumps(value),active.id,revision))
        before = db.execute('SELECT record FROM memory_versions WHERE id=? ORDER BY version',(active.id,)).fetchall()
    assert [record.content_version for record in tools.memory.versions(active.id)] == [1,1,2]
    assert tools.memory.records()[0].content_version == 2
    with tools.repository.connection() as db:
        assert before == db.execute('SELECT record FROM memory_versions WHERE id=? ORDER BY version',(active.id,)).fetchall()


def test_memory_overview_batches_histories_and_native_provenance_in_one_snapshot(setup, monkeypatch):
    from contextlib import contextmanager

    _, tools, _, _ = setup
    tools.index('kb').build()
    pack = search(tools)
    first, second = [tools.memory.candidate(MemoryCandidateRequest(runId=pack['runId'], text=text))
                     for text in ('First', 'Second')]
    with tools.repository.connection() as db:
        tools.memory._insert(db, second.model_copy(update={'id': 'legacy', 'provenance_run_id': 'old'}))
    tools.memory.revise(first.id, MemoryRevisionRequest(version=1, text='Edited'))
    tools.memory.promote(first.id, MemoryPromotionRequest(version=2, reviewed=True, note='Reviewed'))
    connect = tools.repository.connection
    statements = []

    @contextmanager
    def traced():
        with connect() as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(tools.repository, 'connection', traced)
    result = tools.memory.overview()
    assert [(r['id'], r['contentVersion'], r['legacyReadOnly']) for r in result] == [
        (first.id, 2, False), ('legacy', 1, True), (second.id, 1, False)]
    assert sum(sql.startswith('SELECT') for sql in statements) == 2
    assert statements.count('COMMIT') == 1


def test_memory_conflict_changes_keep_content_version_and_reject_stale_review(setup):
    _, tools, _, _ = setup
    tools.index('kb').build()
    pack = search(tools)
    records = [tools.memory.candidate(MemoryCandidateRequest(runId=pack['runId'], text=text)) for text in ('First','Second')]
    conflict = tools.memory.conflict(MemoryConflictRequest(memoryIds=[r.id for r in records]))
    assert [(r.content_version,r.version) for r in conflict] == [(1,2),(1,2)]
    with pytest.raises(RuntimeConflictError):
        tools.memory.conflict(MemoryConflictResolutionRequest(memoryIds=[r.id for r in records],versions=[{'memoryId':r.id,'version':1} for r in records],reviewed=True,note='Outdated'),resolve=True)
    resolved = tools.memory.conflict(MemoryConflictResolutionRequest(memoryIds=[r.id for r in records],versions=[{'memoryId':r.id,'version':r.version} for r in conflict],reviewed=True,note='Reviewed both'),resolve=True)
    assert [(r.content_version,r.version) for r in resolved] == [(1,3),(1,3)]


def test_exact_run_lookup_beyond_overview_limit_and_no_legacy_export(setup):
    _, tools, _, app = setup
    tools.index('kb').build()
    pack = search(tools)
    original = tools.repository.get(pack['runId'])
    for i in range(201):
        key = f'newer-{i}'
        tools.repository.save(original.model_copy(update={'id':key,'pack':{**original.pack,'runId':key}}))
    with tools.repository.connection() as db:
        db.execute('CREATE TABLE runs (id TEXT PRIMARY KEY, record TEXT NOT NULL)')
        db.execute('INSERT INTO runs VALUES (?,?)',('old','{"privateArchive":true}'))
    client = TestClient(app)
    auth = {'authorization':'Bearer '+'x'*64}
    overview = client.post('/api/manage/overview',headers=auth,json={}).json()
    assert len(overview['runs']) == 200 and original.id not in {r['id'] for r in overview['runs']}
    assert 'legacyRuns' not in overview and 'privateArchive' not in canonical_json(overview)
    reply = client.post('/api/manage/run-get',headers=auth,json={'runId':original.id})
    assert reply.status_code == 200 and reply.json()['id'] == original.id
    assert client.post('/api/manage/run-get',headers=auth,json={'runId':'old'}).status_code == 404
    assert client.post('/api/manage/run-get',headers=auth,json={'runId':'missing'}).status_code == 404
    for body in ({'runId':''},{'runId':'a'*65},{'runId':original.id,'path':'unapproved'}):
        assert client.post('/api/manage/run-get',headers=auth,json=body).status_code == 422
    assert client.post('/api/manage/run-get',json={'runId':original.id}).status_code == 403
    with tools.repository.connection() as db:
        assert db.execute('SELECT record FROM runs WHERE id=?',('old',)).fetchone()[0] == '{"privateArchive":true}'
