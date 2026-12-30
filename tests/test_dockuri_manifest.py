from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
TESTS_DIR = ROOT / "tests"
MANIFEST_PATH = SRC_DIR / "dockuri.json"
PROFILE_FIXTURE = ROOT / "docs" / "profiles" / "subactor-ecosystem.workspace.v1.json"

for _entry in (str(SRC_DIR), str(TESTS_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from test_modularity import valid_document

import modularity
from modularity_io import DuplicateKeyError

EXPECTED_OPERATION_IDS = {
    "validate_modularity_document",
    "validate_modularity_path",
    "load_modularity_json_bytes",
    "render_modularity_json",
    "render_modularity_text",
}
ALLOWED_EFFECTS = {"pure", "read"}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_manifest() -> dict[str, Any]:
    raw = MANIFEST_PATH.read_text(encoding="utf-8")
    data = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(data, dict):
        raise TypeError("Manifest root must be a JSON object")
    return data


def _resolve_runtime_ref(runtime_ref: str) -> Any:
    rel_path, attr_name = runtime_ref.split(":", 1)
    target = (ROOT / rel_path).resolve()
    src_root = SRC_DIR.resolve()
    if not target.is_relative_to(src_root) or not target.is_file():
        raise AssertionError(f"runtimeRef outside src/ or missing: {runtime_ref}")
    module = importlib.import_module(target.stem)
    fn = getattr(module, attr_name)
    if not callable(fn):
        raise TypeError(f"runtimeRef target is not callable: {runtime_ref}")
    return fn


class TestDockuriManifest(unittest.TestCase):
    def test_manifest_is_closed_pure_and_non_authoritative(self) -> None:
        manifest = _load_manifest()
        self.assertEqual(manifest.get("schema"), "wellmanifest.dockuri/manifest/v1")
        self.assertEqual(manifest.get("app"), "wellmanifest-modularity")
        self.assertEqual(
            manifest.get("repository"), "https://github.com/wellmanifest/modularity"
        )
        self.assertEqual(manifest.get("authority"), "catalog_only_no_execution_grant")
        self.assertIs(manifest.get("grants_execution_authority"), False)

        operations = manifest.get("operations")
        self.assertIsInstance(operations, list)
        self.assertEqual(len(operations), 5)

        seen_ids: set[str] = set()
        seen_uris: set[str] = set()
        for op in operations:
            self.assertIsInstance(op, dict)
            op_id = op.get("id")
            uri = op.get("uri")
            effects = op.get("effects")
            schema = op.get("inputSchema")
            self.assertIsInstance(op_id, str)
            self.assertNotIn(op_id, seen_ids)
            seen_ids.add(op_id)

            self.assertIsInstance(uri, str)
            self.assertTrue(uri.startswith("proc://wellmanifest-modularity/"))
            self.assertTrue(uri.endswith("/v1"))
            self.assertNotIn(uri, seen_uris)
            seen_uris.add(uri)

            self.assertIsInstance(effects, list)
            self.assertTrue(effects)
            self.assertTrue(set(effects).issubset(ALLOWED_EFFECTS))

            self.assertIsInstance(schema, dict)
            self.assertEqual(schema.get("type"), "object")
            self.assertIs(schema.get("additionalProperties"), False)

        self.assertEqual(seen_ids, EXPECTED_OPERATION_IDS)

    def test_runtime_refs_resolve_and_invoke_all_five_operations(self) -> None:
        manifest = _load_manifest()
        callables = {
            op["id"]: _resolve_runtime_ref(op["runtimeRef"])
            for op in manifest["operations"]
        }
        self.assertEqual(set(callables.keys()), EXPECTED_OPERATION_IDS)

        load_json_bytes = callables["load_modularity_json_bytes"]
        self.assertEqual(load_json_bytes(b'{"ok": 1}'), {"ok": 1})
        with self.assertRaises(DuplicateKeyError):
            load_json_bytes(b'{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            load_json_bytes(b'{"x": NaN}')

        validate_document = callables["validate_modularity_document"]
        valid_doc = valid_document()
        self.assertEqual(validate_document(valid_doc), [])
        invalid_findings = validate_document({})
        self.assertTrue(invalid_findings)
        for finding in invalid_findings:
            self.assertTrue(hasattr(finding, "code"))
            self.assertTrue(hasattr(finding, "severity"))

        validate_path = callables["validate_modularity_path"]
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            valid_file = tmp_root / "valid.json"
            valid_file.write_text(json.dumps(valid_doc), encoding="utf-8")
            self.assertEqual(validate_path(valid_file, root=tmp_root), [])

            invalid_file = tmp_root / "invalid.json"
            invalid_file.write_text('{"schema": "invalid"}', encoding="utf-8")
            self.assertTrue(validate_path(invalid_file, root=tmp_root))

            dup_file = tmp_root / "dup.json"
            dup_file.write_bytes(b'{"a": 1, "a": 2}')
            dup_findings = validate_path(dup_file, root=tmp_root)
            self.assertEqual(len(dup_findings), 1)
            self.assertEqual(dup_findings[0].code, "MOD-JSON-001")

        self.assertEqual(validate_path(PROFILE_FIXTURE, root=ROOT), [])

        render_json = callables["render_modularity_json"]
        ok_report = json.loads(render_json(PROFILE_FIXTURE, []))
        self.assertEqual(
            ok_report["schema"], "subactor.modularity/validation-report/v1"
        )
        self.assertIs(ok_report["valid"], True)
        self.assertEqual(ok_report["findings"], [])

        err_report = json.loads(render_json(Path("invalid.json"), invalid_findings))
        self.assertIs(err_report["valid"], False)
        self.assertEqual(len(err_report["findings"]), len(invalid_findings))

        render_text = callables["render_modularity_text"]
        self.assertTrue(render_text(PROFILE_FIXTURE, []).startswith("PASS "))
        err_text = render_text(Path("invalid.json"), invalid_findings)
        for finding in invalid_findings:
            self.assertIn(finding.code, err_text)

        self.assertIsNotNone(modularity.Finding)

    def test_all_five_output_schemas_are_closed_and_match_live_outputs(self) -> None:
        manifest = _load_manifest()
        by_id = {op["id"]: op for op in manifest["operations"]}
        self.assertEqual(set(by_id.keys()), EXPECTED_OPERATION_IDS)
        for op_id, op in by_id.items():
            self.assertIn("outputSchema", op, f"missing outputSchema for {op_id}")
            self.assertIsInstance(op["outputSchema"], dict)

        expected_finding_keys = {"code", "path", "message", "severity"}
        invalid_findings = modularity.validate_document({})
        self.assertTrue(invalid_findings)
        for op_id in ("validate_modularity_document", "validate_modularity_path"):
            schema = by_id[op_id]["outputSchema"]
            self.assertEqual(schema.get("type"), "array")
            item_schema = schema["items"]
            self.assertEqual(item_schema.get("type"), "object")
            self.assertIs(item_schema.get("additionalProperties"), False)
            self.assertEqual(set(item_schema["required"]), expected_finding_keys)
            self.assertEqual(set(item_schema["properties"]), expected_finding_keys)
            for finding in invalid_findings:
                payload = {k: getattr(finding, k) for k in expected_finding_keys}
                self.assertEqual(set(payload.keys()), set(item_schema["required"]))
                for k, v in payload.items():
                    self.assertIsInstance(v, str)
                    self.assertGreaterEqual(len(v), item_schema["properties"][k]["minLength"])
                tampered = dict(payload)
                tampered["unexpectedField"] = "extra"
                self.assertNotEqual(set(tampered.keys()), set(item_schema["required"]))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            bad_file = tmp_root / "bad.json"
            bad_file.write_text('{"schema": "invalid"}', encoding="utf-8")
            path_findings = modularity.validate_path(bad_file, root=tmp_root)
            self.assertTrue(path_findings)
            for finding in path_findings:
                payload = {k: getattr(finding, k) for k in expected_finding_keys}
                self.assertEqual(set(payload.keys()), expected_finding_keys)

        load_schema = by_id["load_modularity_json_bytes"]["outputSchema"]
        branches = load_schema["anyOf"]
        self.assertEqual(len(branches), 3)
        obj_branch = next(b for b in branches if b.get("type") == "object")
        arr_branch = next(b for b in branches if b.get("type") == "array")
        prim_branch = next(b for b in branches if isinstance(b.get("type"), list))
        self.assertIsInstance(obj_branch.get("additionalProperties"), dict)
        self.assertIsInstance(arr_branch.get("items"), dict)
        self.assertEqual(set(prim_branch["type"]), {"string", "number", "boolean", "null"})
        load_json_bytes = _resolve_runtime_ref(by_id["load_modularity_json_bytes"]["runtimeRef"])
        self.assertIsInstance(load_json_bytes(b'{"a": 1}'), dict)
        self.assertIsInstance(load_json_bytes(b'[1, 2]'), list)
        self.assertIsInstance(load_json_bytes(b'"ok"'), str)
        self.assertIsNone(load_json_bytes(b"null"))

        rj_schema = by_id["render_modularity_json"]["outputSchema"]
        self.assertEqual(rj_schema, {"type": "string", "minLength": 2})
        rj_out = modularity.render_json(PROFILE_FIXTURE, [])
        self.assertIsInstance(rj_out, str)
        self.assertGreaterEqual(len(rj_out), rj_schema["minLength"])

        rt_schema = by_id["render_modularity_text"]["outputSchema"]
        self.assertEqual(rt_schema, {"type": "string", "minLength": 1})
        rt_out = modularity.render_text(PROFILE_FIXTURE, [])
        self.assertIsInstance(rt_out, str)
        self.assertGreaterEqual(len(rt_out), rt_schema["minLength"])
