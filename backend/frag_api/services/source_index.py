"""Explicitly refreshed, directory-scoped multi-file FTS evidence."""
import os
from pathlib import Path, PurePosixPath
from frag_api.errors import PolicyRejectedError, RagIndexNotReadyError, RagIndexStaleError
from frag_api.request_spec import fingerprint
from frag_api.repositories.rag_index_repository import RagIndexRepository, IndexDocument, IndexParent, IndexChunk
from frag_api.schemas.governance import SourceIdentity, SourceBinding
from frag_api.services.context_source_service import ContextSourceService, ContextSourceError, PARSER_VERSION, SUPPORTED
from frag_api.services.memory_service import search_terms
from frag_api.services.rag_markdown import MarkdownSection, children_for
from frag_api.services.runtime_policy import redact

EXCLUDED = {"node_modules", "dist", "venv", "agents.md", "agents.override.md", "settings.json", "chatlanguagemodels.json",
    "fc.env", "private", "personal-review", "finance-captures"}
INDEX_FORMAT = PARSER_VERSION + "/markdown-hierarchy-v2"


def _document_id(relative):
    return fingerprint(relative.casefold())[:24]


def _evidence_id(parent_id, revision):
    return fingerprint({"parent": parent_id, "revision": revision})[:24]


class SourceIndex:
    def __init__(self, profile, directory):
        self.profile = profile
        root = Path(profile.root)
        if not root.is_absolute():
            raise PolicyRejectedError()
        if any(ContextSourceService._is_reparse_point(path) for path in (root, *root.parents)):
            raise PolicyRejectedError()
        self.sources = ContextSourceService(root, project_files=True)
        if not self.sources.root.is_dir() or self.sources._is_reparse_point(self.sources.root):
            raise PolicyRejectedError()
        for value in profile.excluded_paths:
            path = Path(value)
            if not value or path.is_absolute() or path.drive or ".." in path.parts or ":" in value:
                raise PolicyRejectedError()
        self.included = None
        if profile.included_paths is not None:
            self.included = sorted(self.exact_path(value) for value in profile.included_paths)
            if len(set(value.casefold() for value in self.included)) != len(self.included):
                raise PolicyRejectedError()
        self.scope = {"sourceId": profile.id, "root": str(self.sources.root), "excludedPaths": profile.excluded_paths}
        if self.included is not None:
            self.scope["includedPaths"] = self.included
        self.repository = RagIndexRepository(Path(directory) / (fingerprint(self.scope) + ".sqlite3"))

    def exact_path(self, value):
        normalized = value.replace("\\", "/")
        path = PurePosixPath(normalized)
        if (len(value) > 1000 or any(c in normalized for c in ':*?"<>|') or any(ord(c) < 32 for c in normalized)
                or any(not part or part in {'.', '..'} or part.rstrip(' .') != part for part in normalized.split('/'))
                or self.excluded(path) or path.suffix.lower() not in SUPPORTED):
            raise PolicyRejectedError()
        return normalized

    def excluded(self, path):
        parts = path.parts
        if any(part.startswith(".") or part.casefold() in EXCLUDED for part in parts):
            return True
        normalized = path.as_posix().casefold()
        return any(normalized == value.replace("\\", "/").strip("/").casefold() or normalized.startswith(value.replace("\\", "/").strip("/").casefold() + "/") for value in self.profile.excluded_paths)

    def manifest(self):
        files = {}
        if self.included is not None:
            for relative in self.included:
                files[relative] = self.sources.read_snapshot(relative)[0].sha256
            parser = INDEX_FORMAT + ("/tex-lines-v1" if any(
                Path(value).suffix.lower() == ".tex" for value in files) else "")
            return {"scope": self.scope, "parserVersion": parser, "files": files}
        for directory, folders, names in os.walk(self.sources.root, followlinks=False):
            parent = Path(directory)
            folders[:] = sorted(name for name in folders if not self.excluded((parent / name).relative_to(self.sources.root)) and not self.sources._is_reparse_point(parent / name))
            for name in sorted(names):
                path = parent / name
                relative = path.relative_to(self.sources.root)
                if self.excluded(relative) or path.suffix.lower() not in SUPPORTED or path.suffix.lower() == ".tex" or self.sources._is_reparse_point(path):
                    continue
                files[relative.as_posix()] = self.sources.read_snapshot(relative.as_posix())[0].sha256
        return {"scope": self.scope, "parserVersion": INDEX_FORMAT, "files": files}

    def ready(self, expected=None):
        saved = self.repository.saved_manifest()
        if saved != self.manifest() or (expected is not None and saved != expected):
            raise RagIndexStaleError()
        return saved

    def status(self):
        try:
            self.ready()
            state = "ready"
        except RagIndexNotReadyError:
            state = "not_built"
        except (RagIndexStaleError, ContextSourceError, OSError):
            state = "stale"
        snapshot = self.repository.snapshot()
        return {"state": state, "documentCount": snapshot.document_count, "chunkCount": snapshot.chunk_count, "indexRevision": snapshot.index_revision}

    def build(self):
        manifest = self.manifest()
        documents, parents, chunks = [], [], []
        for relative, revision in manifest["files"].items():
            parsed = self.sources.parse(relative)
            if parsed.source.sha256 != revision:
                raise RagIndexStaleError()
            document_id = _document_id(relative)
            documents.append(IndexDocument(document_id, self.profile.id, self.profile.id, revision))
            for item in parsed.sections:
                parent_id = fingerprint({"document": document_id, "locator": item.locator.id})[:24]
                text = redact(item.text)
                label = redact(item.locator.label)
                section = MarkdownSection(parent_id, item.locator.id, label, label, text)
                parents.append(IndexParent(parent_id, document_id, item.locator.id, label, label, text))
                for child in children_for(section):
                    chunk_id = fingerprint({"parent": parent_id, "ordinal": child.ordinal})[:24]
                    chunks.append(IndexChunk(chunk_id, document_id, self.profile.id, item.locator.id, label,
                        child.ordinal, child.text, fingerprint(child.text), parent_id, " ".join(search_terms(child.text))))
        if manifest != self.manifest():
            raise RagIndexStaleError()
        self.repository.rebuild(documents, chunks, parents, fingerprint(manifest), manifest)
        return self.status()

    def identity(self, relative, revision):
        return SourceIdentity(kind="local_file", namespace="native-local-v1/" + fingerprint({"scope": self.scope, "hash": revision}), resourceId=_document_id(relative))

    def scope_bindings(self, manifest):
        return [SourceBinding(identity=self.identity(relative, revision), revision=revision, parserVersion=manifest["parserVersion"], locatorIds=("scope",), evidenceIds=("scope",)) for relative, revision in manifest["files"].items()]

    def search(self, query, top_k):
        manifest = self.ready()
        terms = search_terms(query, query=True)
        if not terms:
            return [], []
        expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        snapshot, hits, parents = self.repository.search_snapshot(expression, top_k)
        if snapshot.index_revision != fingerprint(manifest):
            raise RagIndexStaleError()
        relative_by_id = {_document_id(path): path for path in manifest["files"]}
        evidence, bindings = [], []
        for hit in hits:
            parent_id = hit.parent_id
            parent = parents[parent_id]
            relative = relative_by_id[parent.document_id]
            revision = manifest["files"][relative]
            position = max(0, parent.text.find(hit.text.partition("\n")[2]))
            start = max(0, position - 400)
            text = parent.text[start:start + 2200]
            evidence_id = _evidence_id(parent_id, revision)
            evidence.append({"evidenceId": evidence_id, "sourceId": self.profile.id, "locatorId": parent.locator_id,
                "locatorLabel": parent.locator_label, "text": text,
                "relativePath": relative, "parentId": parent_id, "windowed": start > 0 or len(text) < len(parent.text)})
            bindings.append(SourceBinding(identity=self.identity(relative, revision), revision=revision, parserVersion=manifest["parserVersion"], locatorIds=(parent.locator_id,), evidenceIds=(evidence_id,)))
        self.ready(expected=manifest)
        return evidence, bindings

    def expand(self, evidence):
        manifest = self.ready()
        parents = self.repository.read_parents([item["parentId"] for item in evidence], fingerprint(manifest))
        # The displayed path may be redacted. Resolve by the document ID, and
        # never preview refreshed content under an earlier Search evidence ID.
        revisions = {_document_id(path): revision for path, revision in manifest["files"].items()}
        result = []
        for item in evidence:
            parent = parents[item["parentId"]]
            revision = revisions.get(parent.document_id)
            if not revision or _evidence_id(parent.parent_id, revision) != item["evidenceId"]:
                raise RagIndexStaleError()
            position = max(0, parent.text.find(item["text"]))
            start = max(0, min(position - 1500, len(parent.text) - 8000))
            result.append({**item, "text": parent.text[start:start + 8000], "windowed": start > 0 or len(parent.text) > 8000})
        self.ready(expected=manifest)
        return result

    def complete_plans(self, evidence):
        """Whole explicitly confirmed UTF-8 Markdown/text documents, never excerpts."""
        manifest = self.ready()
        selected = {value.relative_path: value.revision for value in self.profile.confirmed_plans}
        result, bindings = [], []
        documents = {}
        for item in evidence:
            relative = item["relativePath"]
            revision = manifest["files"].get(relative)
            if not revision or selected.get(relative) != revision or Path(relative).suffix.lower() not in {".md", ".txt"}:
                raise PolicyRejectedError()
            if _evidence_id(item["parentId"], revision) != item["evidenceId"]:
                raise RagIndexStaleError()
            documents[relative] = revision
        for relative, revision in documents.items():
            metadata, data = self.sources.read_snapshot(relative)
            if metadata.sha256 != revision:
                raise RagIndexStaleError()
            identity = self.identity(relative, revision)
            key = fingerprint({"identity": identity.model_dump(by_alias=True), "role": "confirmed_plan"})[:24]
            result.append({"evidenceId": key, "sourceId": self.profile.id, "locatorId": "document",
                "locatorLabel": "Complete confirmed plan", "relativePath": relative,
                "text": redact(data.decode("utf-8-sig")),
                "windowed": False, "role": "confirmed_plan", "planRevision": revision})
            bindings.append(SourceBinding(identity=identity, revision=revision, parserVersion=manifest["parserVersion"],
                locatorIds=("document",), evidenceIds=(key,)))
        self.ready(expected=manifest)
        return result, bindings
