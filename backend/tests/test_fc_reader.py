from conftest import approval
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from frag_api.fc_connection import parse_configuration
from frag_api.fc_reader import FC_VERSION, install_fc, load_fc, _checked_package, _compiled_adapter
from frag_api.main import create_app
from test_fc_connection import fc_case, fc_service, config, import_fc, auth_scope, AUTH
from frag_api.errors import PluginValidationError


def test_fc_package_is_named_and_byte_pinned(tmp_path, fc_archive, monkeypatch):
    state = tmp_path/'state'; state.mkdir()
    install_fc(fc_archive,state)
    monkeypatch.setenv('FINANCE_CORE_PLUGIN_READ_TOKEN','synthetic-token')
    monkeypatch.setenv('FINANCE_CORE_PLUGIN_RECORDS_JSON','{"synthetic":["entry:one"]}')
    reader = load_fc(state/'plugins')
    assert reader.version == FC_VERSION
    assert reader.id == 'finance-core'
    with pytest.raises(PluginValidationError):
        _checked_package(state/'plugins','untrusted-other')
    (reader.directory/'ui.js').write_text('altered package')
    with pytest.raises(PluginValidationError):
        reader.ensure_current()
    with pytest.raises(PluginValidationError):
        install_fc(fc_archive,state)


def test_failed_reader_switch_leaves_previous_pointer_intact(tmp_path, fc_archive, monkeypatch):
    pointer = tmp_path / 'plugins/finance-core/current.json'
    pointer.parent.mkdir(parents=True)
    original = '{"enabled":true,"version":"1.12.0"}'
    pointer.write_text(original)

    def interrupted(pending, target):
        assert target == pointer and pending.parent == pointer.parent
        assert json.loads(pending.read_text()) == {'enabled': True, 'version': FC_VERSION}
        raise PermissionError('Synthetic switch failure')

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'replace', interrupted)
        with pytest.raises(PermissionError, match='Synthetic switch failure'):
            install_fc(fc_archive, tmp_path)
    assert pointer.read_text() == original and not list(pointer.parent.glob('.fc-reader-*'))
    install_fc(fc_archive, tmp_path)
    assert load_fc(tmp_path / 'plugins').version == FC_VERSION


def test_adapter_code_reuse_never_shares_credentials_or_skips_integrity_and_grant_checks(fc_case):
    state, _, _, calls, controls = fc_case
    root = state / 'plugins'
    _compiled_adapter.cache_clear()
    first = load_fc(root, parse_configuration(config()))
    second = load_fc(root, parse_configuration(config('other-token', 'other')))
    assert _compiled_adapter.cache_info().misses == 1
    assert _compiled_adapter.cache_info().hits == 1
    assert first.source_revision != second.source_revision
    assert first.connection_options()['workspace']['id'] == 'synthetic'
    with pytest.raises(PluginValidationError):
        second.connection_options()
    controls.update(tokens={'other-token'}, vault='other', catalog_vault='other')
    assert second.connection_options()['workspace']['id'] == 'other'
    with pytest.raises(PluginValidationError):
        first.connection_options()
    assert calls.count('/api/v3/health') == 4
    calls.clear()
    (first.directory / 'adapter.py').write_bytes(b'# changed')
    with pytest.raises(PluginValidationError):
        load_fc(root, parse_configuration(config()))
    with pytest.raises(PluginValidationError):
        second.connection_options()
    assert not calls


@pytest.mark.parametrize('report,segment,invalid_grant', [
    ('month-to-date', 'investment', 'living'),
    ('monthly-review', 'investment', 'living'),
    ('economic-evidence', None, 'investment'),
    ('economic-evidence', None, 'living'),
])
def test_report_cannot_be_granted_by_mislabeling_its_segment(fc_case, report, segment, invalid_grant):
    state, items, _, calls, controls = fc_case
    item_id = 'report:' + report
    controls['grant'] = {'mode': 'selected', 'itemIds': [item_id]}
    items[item_id] = {'id': item_id, 'kind': 'report', 'label': report, 'segment': segment}
    reader = load_fc(state / 'plugins', parse_configuration(config()))
    assert reader.connection_options()['items'] == [items[item_id]]
    controls['grant'] = {'mode': invalid_grant, 'itemIds': []}
    items[item_id]['segment'] = invalid_grant
    with pytest.raises(PluginValidationError):
        reader.connection_options()
    assert not any('/reports/' in path for path in calls)


def test_month_to_date_official_reader_completes_whole_native_run_and_refuses_changed_or_oversized_reports(fc_case):
    state, items, facts, calls, controls = fc_case
    record = 'month-to-date:2026-08-18'
    row = {'commodityCode': 'CNY', 'cashInflow': '12.34', 'cashOutflow': '0', 'cashNet': '12.34',
        'income': '12.34', 'expenses': '0', 'netIncome': '12.34', 'cashAdjustment': '0',
        'incomeAdjustment': '0', 'expenseAdjustment': '0', 'cashNetChange': None, 'incomeChange': None, 'expensesChange': None}
    report = {'schemaVersion': 1, 'calculationVersion': 'month-to-date-v1', 'month': '2026-08',
        'asOf': '2026-08-18', 'windowStart': '2026-08-01', 'windowEndExclusive': '2026-08-19',
        'periodStatus': 'partial', 'status': 'ready', 'revision': 'a' * 64,
        'period': {'month': '2026-08', 'postedEntryCount': 1, 'reversalEntryCount': 0,
                   'otherCategoryPostingCount': 2, 'currencies': [row]},
        'coverage': {'ledgerCalculation': 'complete', 'externalCompleteness': 'unknown',
                     'accountClassification': 'current-account-definitions', 'invalidDateEntryCount': 0,
                     'activityBasis': 'posted-journal-only', 'unrecordedDays': 'unknown'}}
    controls['grant'] = {'mode': 'investment', 'itemIds': []}
    items['report:month-to-date'] = {'id': 'report:month-to-date', 'kind': 'report',
                                    'label': 'Month to date · Journal', 'segment': 'investment'}
    facts['/api/v3/workspaces/synthetic/reports/month-to-date'] = report
    with TestClient(create_app(state, 'x'*64), headers=AUTH) as api:
        assert import_fc(api).status_code == 200
        assert auth_scope(api,[record]).status_code == 200
        listing = api.post('/api/tools/frag_fc_read', json={'operation': 'list'})
        assert listing.status_code == 200
        assert not any('/reports/' in path for path in calls)
        assert api.post('/api/tools/complete', json=approval(listing.json())).status_code == 200
        payload = {'operation': 'read', 'workspaceId': 'synthetic', 'recordIds': [record]}
        pack = api.post('/api/tools/frag_fc_read', json=payload).json()
        assert pack['requiredEvidenceIds'] == [pack['evidence'][0]['evidenceId']]
        result = api.post('/api/tools/complete', json=approval(pack))
        assert result.status_code == 200
        assert json.loads(result.json()['evidence'][0]['text'].split('\n', 1)[1]) == report
        saved = api.post('/api/manage/run-get', json={'runId': pack['runId']}).json()
        assert saved['status'] == 'completed'
        assert 'synthetic-read-token' not in json.dumps(saved)
        pending = api.post('/api/tools/frag_fc_read', json=payload).json()
        report['revision'] = 'b' * 64
        refused = api.post('/api/tools/complete', json=approval(pending))
        assert refused.status_code == 409 and refused.json()['error']['code'] == 'REVISION_CONFLICT'
        failed = api.post('/api/manage/run-get', json={'runId': pending['runId']}).json()
        assert failed['status'] == 'failed' and failed['pack'] is None
        report['period']['currencies'] = [{**row, 'commodityCode': f'C{i:02d}'} for i in range(64)]
        too_large = api.post('/api/tools/frag_fc_read', json=payload)
        assert too_large.status_code == 403 and too_large.json()['error']['code'] == 'POLICY_REJECTED'
        assert api.post('/api/manage/run-get', json={'runId': pack['runId']}).json() == saved
