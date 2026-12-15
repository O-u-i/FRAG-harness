from types import SimpleNamespace

import pytest

from frag_api.errors import PolicyRejectedError
from frag_api.repositories.tool_store import ToolStore
from frag_api.schemas.native import CompleteInput, FcInput, SearchInput, SourceProfile
from frag_api.services.evidence_tools import EvidenceTools, MAX_PACK_BYTES
from frag_api.request_spec import canonical_json
from frag_api.fc_connection import catalog_id
from frag_api.fc_reader import FC_VERSION
from conftest import approval


@pytest.fixture
def tools(tmp_path):
    records = {"monthly-review:2025-03": {"text": "Three months, adjustments and completeness warnings", "revision": "a" * 64},
        }
    reader = SimpleNamespace(version=FC_VERSION, digest="c" * 64, source_revision="d" * 64,
        secret="synthetic-grant", workspace_id="sandbox", approval_binding="f" * 64, check_file=lambda: None,
        connection_options=lambda: {"workspace": {"id":"sandbox", "label":"Synthetic"},
            "items": [{"id": key, "label": key, "kind": key.split(":")[0], "segment": None}
                      for key in sorted({catalog_id(record) for record in records})]},
        read_selected=lambda _workspace, ids: [{"label": key, **records[key]} for key in ids])
    store = ToolStore(tmp_path / "tools.sqlite3")
    try:
        service = EvidenceTools(store, tmp_path / "indexes", reader)
        approve_fc(service, records)
        yield service, records
    finally:
        store.close()


def approve_fc(service, records):
    from frag_api.errors import RuntimeNotFoundError
    try:
        revision = service.repository.profile("finance-core").revision
    except RuntimeNotFoundError:
        revision = 0
    service.repository.save_profile(SourceProfile(id="finance-core", kind="fc", approved=True, revision=revision,
        fcSelection={"workspaceId": "sandbox", "recordIds": list(records)}), fc_binding=service.fc.approval_binding)


def test_required_report_is_generated_server_side_and_cannot_be_omitted(tools):
    service, _ = tools
    pack = service.fc_read(FcInput(operation="read", workspaceId="sandbox", recordIds=["monthly-review:2025-03"]))
    required = pack["requiredEvidenceIds"]
    assert required == [pack["evidence"][-1]["evidenceId"]]
    with pytest.raises(PolicyRejectedError):
        service.complete(CompleteInput(runId=pack["runId"], omittedEvidenceIds=required))
    assert service.repository.get(pack["runId"]).status == "prepared"
    final = service.complete(CompleteInput(**approval(pack)))
    assert final["requiredEvidenceIds"] == required and len(final["evidence"]) == 1
    assert final["evidence"][0]["text"] == "Three months, adjustments and completeness warnings"


def test_byte_budget_omits_optional_items_even_when_report_is_last(tools):
    service, _ = tools
    profile = service.repository.profile("finance-core")
    required = {"evidenceId": "required", "text": "Whole report"}
    pack = service.prepare("frag_search", SearchInput(query="demo"), profile,
        [{"evidenceId": "optional", "text": "x" * MAX_PACK_BYTES}, required], [], [], required=["required"])
    assert len(canonical_json(pack).encode()) <= MAX_PACK_BYTES
    assert pack["evidence"] == [required]
    assert pack["budget"]["omittedEvidenceIds"] == ["optional"]


def test_report_alone_too_large_is_rejected_not_delivered_empty(tools):
    service, records = tools
    records["monthly-review:2025-03"]["text"] = "x" * MAX_PACK_BYTES
    with pytest.raises(PolicyRejectedError):
        service.fc_read(FcInput(operation="read", workspaceId="sandbox", recordIds=["monthly-review:2025-03"]))


def test_economic_report_is_whole_required_evidence_at_preparation_and_completion(tools):
    service, records = tools
    record_id = 'economic-evidence:2026-08-31:2026-09-30'
    records[record_id] = {'text': 'Full synthetic stock, debt and dated-obligation report', 'revision': 'e' * 64}
    approve_fc(service, records)
    pack = service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))
    key = next(item['evidenceId'] for item in pack['evidence'] if item['locatorId'] == record_id)
    assert pack['requiredEvidenceIds'] == [key]
    with pytest.raises(PolicyRejectedError):
        service.complete(CompleteInput(runId=pack['runId'], omittedEvidenceIds=[key]))
    records[record_id]['text'] = 'x' * MAX_PACK_BYTES
    with pytest.raises(PolicyRejectedError):
        service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))


def test_month_to_date_is_whole_required_evidence_not_optional_excerpt(tools):
    service, records = tools
    record_id = 'month-to-date:2026-08-18'
    records[record_id] = {'text': 'Full provisional single-month summary; unrecorded days unknown.', 'revision': 'f' * 64}
    approve_fc(service, records)
    pack = service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))
    key = pack['evidence'][0]['evidenceId']
    assert pack['requiredEvidenceIds'] == [key]
    with pytest.raises(PolicyRejectedError):
        service.complete(CompleteInput(runId=pack['runId'], omittedEvidenceIds=[key]))
    records[record_id]['text'] = 'x' * MAX_PACK_BYTES
    with pytest.raises(PolicyRejectedError):
        service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))


def test_selected_financial_item_is_whole_required_evidence(tools):
    service, records = tools
    record_id = 'finance-item:account:' + 'a' * 32
    records[record_id] = {'text': 'Whole selected-account facts; not a complete balance sheet.', 'revision': 'a' * 64}
    approve_fc(service, records)
    pack = service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))
    key = pack['evidence'][0]['evidenceId']
    assert pack['requiredEvidenceIds'] == [key]
    with pytest.raises(PolicyRejectedError):
        service.complete(CompleteInput(runId=pack['runId'], omittedEvidenceIds=[key]))
    records[record_id]['text'] = 'x' * MAX_PACK_BYTES
    with pytest.raises(PolicyRejectedError):
        service.fc_read(FcInput(operation='read', workspaceId='sandbox', recordIds=[record_id]))
