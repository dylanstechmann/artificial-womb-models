"""Stdlib-only JSON Schema Draft 2020-12 parity & corpus validation tests."""
from __future__ import annotations

import copy
import json
import math
import re
import unittest
from pathlib import Path

from wombmodels import observations, phenotype_intake

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = ROOT / "schemas"
OBSERVATIONS_DIR = ROOT / "config" / "observations"
OBS_FIXTURE = ROOT / "examples" / "observation_intake_fixture.json"
PHENOTYPE_FIXTURE = ROOT / "examples" / "phenotype_intake_fixture.json"

SCHEMA_FILENAMES = (
    "cohort-coverage.schema.json",
    "developmental-observation.schema.json",
    "observation-dataset.schema.json",
    "phenotype-intake.schema.json",
)


def _load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise AssertionError(f"Expected JSON object in {path}")
    return data


def _json_equal(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    return a == b


def _is_json_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_json_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _matches_type(value: object, expected_type: str) -> bool:
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "integer":
        return _is_json_integer(value)
    if expected_type == "number":
        return _is_json_number(value)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "null":
        return value is None
    raise AssertionError(f"Unsupported JSON Schema type: {expected_type!r}")


def _resolve_json_pointer(doc: dict, pointer: str) -> dict:
    if not pointer.startswith("#"):
        raise AssertionError(f"Expected local JSON pointer, got {pointer!r}")
    if pointer == "#":
        return doc
    if not pointer.startswith("#/"):
        raise AssertionError(f"Unsupported JSON pointer format: {pointer!r}")
    cur: object = doc
    for raw_token in pointer[2:].split("/"):
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if not isinstance(cur, dict) or token not in cur:
            raise AssertionError(f"Unresolvable JSON pointer {pointer!r}")
        cur = cur[token]
    if not isinstance(cur, dict):
        raise AssertionError(f"Schema target at {pointer!r} is not an object")
    return cur


def _resolve_ref(
    ref: str,
    root_schema: dict,
    schemas_by_name: dict[str, dict],
) -> tuple[dict, dict]:
    if ref.startswith("#"):
        return _resolve_json_pointer(root_schema, ref), root_schema
    if "#" in ref:
        filename, frag = ref.split("#", 1)
        target_root = schemas_by_name[filename]
        return _resolve_json_pointer(target_root, "#" + frag), target_root
    if ref in schemas_by_name:
        target_root = schemas_by_name[ref]
        return target_root, target_root
    raise AssertionError(f"Unresolvable $ref: {ref!r}")


def validate_schema_shape(
    instance: object,
    schema: dict,
    schemas_by_name: dict[str, dict],
    *,
    root_schema: dict | None = None,
    path: str = "$",
) -> list[str]:
    """Deterministic stdlib-only Draft 2020-12 structural validator."""
    if root_schema is None:
        root_schema = schema
    errors: list[str] = []

    if "$ref" in schema:
        ref_schema, ref_root = _resolve_ref(schema["$ref"], root_schema, schemas_by_name)
        errors.extend(
            validate_schema_shape(
                instance,
                ref_schema,
                schemas_by_name,
                root_schema=ref_root,
                path=path,
            )
        )

    if "type" in schema:
        allowed = schema["type"]
        allowed_list = [allowed] if isinstance(allowed, str) else allowed
        if not any(_matches_type(instance, item) for item in allowed_list):
            errors.append(
                f"{path}: expected type {allowed!r}, got {type(instance).__name__}"
            )
            return errors

    if "const" in schema:
        if not _json_equal(instance, schema["const"]):
            errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema:
        if not any(_json_equal(instance, item) for item in schema["enum"]):
            errors.append(f"{path}: value {instance!r} not in enum {schema['enum']!r}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: length {len(instance)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: length {len(instance)} > maxLength {schema['maxLength']}")
        if "pattern" in schema:
            pattern = schema["pattern"]
            matched = (
                re.fullmatch(pattern, instance) is not None
                if pattern.startswith("^") and pattern.endswith("$") and "|" not in pattern
                else re.search(pattern, instance) is not None
            )
            if not matched:
                errors.append(f"{path}: string {instance!r} does not match pattern {pattern!r}")

    if _is_json_number(instance):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} > maximum {schema['maximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: len {len(instance)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: len {len(instance)} > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            for i in range(len(instance)):
                for j in range(i + 1, len(instance)):
                    if _json_equal(instance[i], instance[j]):
                        errors.append(f"{path}: duplicate item at indices {i} and {j} violates uniqueItems")
                        break
        if "items" in schema:
            item_schema = schema["items"]
            for idx, item in enumerate(instance):
                errors.extend(
                    validate_schema_shape(
                        item,
                        item_schema,
                        schemas_by_name,
                        root_schema=root_schema,
                        path=f"{path}[{idx}]",
                    )
                )

    if isinstance(instance, dict):
        for req in schema.get("required", ()):
            if req not in instance:
                errors.append(f"{path}: missing required property {req!r}")
        props = schema.get("properties", {})
        for key, prop_schema in props.items():
            if key in instance:
                errors.extend(
                    validate_schema_shape(
                        instance[key],
                        prop_schema,
                        schemas_by_name,
                        root_schema=root_schema,
                        path=f"{path}.{key}",
                    )
                )
        add_props = schema.get("additionalProperties", True)
        extra_keys = sorted(k for k in instance if k not in props)
        if add_props is False:
            for key in extra_keys:
                errors.append(f"{path}: unexpected additional property {key!r}")
        elif isinstance(add_props, dict):
            for key in extra_keys:
                errors.extend(
                    validate_schema_shape(
                        instance[key],
                        add_props,
                        schemas_by_name,
                        root_schema=root_schema,
                        path=f"{path}.{key}",
                    )
                )

    if "allOf" in schema:
        for idx, subschema in enumerate(schema["allOf"]):
            errors.extend(
                validate_schema_shape(
                    instance,
                    subschema,
                    schemas_by_name,
                    root_schema=root_schema,
                    path=f"{path}<allOf[{idx}]>",
                )
            )

    if "anyOf" in schema:
        branch_errors = [
            validate_schema_shape(
                instance,
                subschema,
                schemas_by_name,
                root_schema=root_schema,
                path=f"{path}<anyOf[{idx}]>",
            )
            for idx, subschema in enumerate(schema["anyOf"])
        ]
        if not any(len(errs) == 0 for errs in branch_errors):
            errors.append(f"{path}: matched 0 branches of anyOf")

    if "oneOf" in schema:
        matched_indices = []
        for idx, subschema in enumerate(schema["oneOf"]):
            errs = validate_schema_shape(
                instance,
                subschema,
                schemas_by_name,
                root_schema=root_schema,
                path=f"{path}<oneOf[{idx}]>",
            )
            if not errs:
                matched_indices.append(idx)
        if len(matched_indices) != 1:
            errors.append(
                f"{path}: oneOf expected exactly 1 matching branch, got {len(matched_indices)} ({matched_indices})"
            )

    if "not" in schema:
        not_errs = validate_schema_shape(
            instance,
            schema["not"],
            schemas_by_name,
            root_schema=root_schema,
            path=f"{path}<not>",
        )
        if not not_errs:
            errors.append(f"{path}: matched disallowed 'not' subschema")

    if "if" in schema:
        if_errs = validate_schema_shape(
            instance,
            schema["if"],
            schemas_by_name,
            root_schema=root_schema,
            path=f"{path}<if>",
        )
        if not if_errs:
            if "then" in schema:
                errors.extend(
                    validate_schema_shape(
                        instance,
                        schema["then"],
                        schemas_by_name,
                        root_schema=root_schema,
                        path=f"{path}<then>",
                    )
                )
        elif "else" in schema:
            errors.extend(
                validate_schema_shape(
                    instance,
                    schema["else"],
                    schemas_by_name,
                    root_schema=root_schema,
                    path=f"{path}<else>",
                )
            )

    return errors


def _walk_schema_enums(node: object, prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], list]]:
    found: list[tuple[tuple[str, ...], list]] = []
    if isinstance(node, dict):
        if "enum" in node and "if" not in prefix:
            found.append((prefix + ("enum",), node["enum"]))
        for key, value in node.items():
            if key == "enum":
                continue
            found.extend(_walk_schema_enums(value, prefix + (key,)))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            found.extend(_walk_schema_enums(item, prefix + (f"[{idx}]",)))
    return found


def _get_at_path(doc: dict, path: tuple[str, ...]) -> list[str]:
    cur: object = doc
    for part in path:
        if not isinstance(cur, dict) or part not in cur:
            raise AssertionError(f"Missing schema path {'.'.join(path)}")
        cur = cur[part]
    if not isinstance(cur, list):
        raise AssertionError(f"Expected list at {'.'.join(path)}")
    return cur


class SchemaParityAndCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = {
            name: _load_json(SCHEMAS_DIR / name)
            for name in SCHEMA_FILENAMES
        }

    def test_one_to_one_enum_parity_across_all_four_schemas(self):
        expected_map: dict[tuple[str, tuple[str, ...]], set[str] | frozenset[str]] = {
            # cohort-coverage.schema.json (11)
            ("cohort-coverage.schema.json", ("properties", "group_label_status", "enum")): {
                "reported", "not_reported", "ambiguous",
            },
            ("cohort-coverage.schema.json", ("properties", "counted_entity_kind", "enum")):
                observations.COUNTED_ENTITIES,
            ("cohort-coverage.schema.json", ("properties", "denominator", "properties", "value_status", "enum")):
                observations.COVERAGE_VALUE_STATUSES,
            ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "category", "enum")):
                observations.COVERAGE_CATEGORIES,
            ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "scope", "enum")): {
                "within_denominator", "outside_denominator", "unresolved",
            },
            ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "quantity_kind", "enum")): {
                "count", "percentage", "other",
            },
            ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "value_status", "enum")):
                observations.COVERAGE_VALUE_STATUSES,
            ("cohort-coverage.schema.json", ("properties", "cohort_window_status", "enum")):
                observations.COHORT_WINDOW_STATUSES,
            ("cohort-coverage.schema.json", ("properties", "disposition_completeness", "enum")):
                observations.DISPOSITION_COMPLETENESS,
            ("cohort-coverage.schema.json", ("properties", "categories_mutually_exclusive", "enum")):
                observations.SOURCE_DECLARATION_STATES,
            ("cohort-coverage.schema.json", ("properties", "categories_exhaustive", "enum")):
                observations.SOURCE_DECLARATION_STATES,
            # developmental-observation.schema.json (13)
            ("developmental-observation.schema.json", ("properties", "evidence_status", "enum")):
                observations.EVIDENCE_STATUSES,
            ("developmental-observation.schema.json", ("properties", "species", "enum")):
                observations.SPECIES,
            ("developmental-observation.schema.json", ("properties", "stage_track", "enum")):
                observations.STAGE_TRACKS,
            ("developmental-observation.schema.json", ("properties", "model_system", "properties", "kind", "enum")):
                observations.MODEL_KINDS,
            ("developmental-observation.schema.json", ("properties", "assay", "properties", "measurement_role", "enum")):
                observations.MEASUREMENT_ROLES,
            ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_evidence_class", "enum")):
                observations.FUNCTIONAL_EVIDENCE_CLASSES,
            ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_context", "properties", "process", "enum")):
                observations.FUNCTIONAL_PROCESSES,
            ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_context", "properties", "assessment_context", "enum")):
                observations.ASSESSMENT_CONTEXTS,
            ("developmental-observation.schema.json", ("properties", "independent_unit", "properties", "kind", "enum")):
                observations.UNIT_KINDS,
            ("developmental-observation.schema.json", ("properties", "independent_unit", "properties", "members", "items", "properties", "kind", "enum")):
                observations.UNIT_KINDS - {"sample_pool", "not_reported"},
            ("developmental-observation.schema.json", ("properties", "observation", "properties", "replicate_role", "enum")):
                observations.REPLICATE_ROLES,
            ("developmental-observation.schema.json", ("properties", "observation", "properties", "summary_statistic", "properties", "kind", "enum")): {
                "median_iqr", "mean_sd", "reported_plus_minus",
            },
            ("developmental-observation.schema.json", ("properties", "observation", "properties", "summary_statistic", "properties", "plus_minus_type", "enum")): {
                "standard_deviation",
                "standard_error",
                "confidence_interval",
                "measurement_uncertainty",
                "not_reported",
            },
            # observation-dataset.schema.json (11)
            ("observation-dataset.schema.json", ("properties", "source_revision", "properties", "source_kind", "enum")):
                observations.SOURCE_KINDS,
            ("observation-dataset.schema.json", ("properties", "source_revision", "properties", "review_status", "enum")):
                observations.REVIEW_STATES,
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "developmental_scope", "properties", "species", "enum")):
                observations.SPECIES,
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "developmental_scope", "properties", "stage_tracks", "items", "enum")):
                observations.STAGE_TRACKS,
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "version_type", "enum")): {
                "published_version",
                "accepted_manuscript",
                "author_manuscript",
                "preprint",
                "repository_record",
                "unknown",
            },
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "access_status", "enum")): {
                "full_text_free_to_read", "metadata_only", "restricted", "unknown",
            },
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "oa_subset_status", "enum")): {
                "included", "not_included", "not_checked", "not_applicable",
            },
            ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "reuse_status", "enum")): {
                "explicit_license", "not_confirmed", "permission_required", "public_domain",
            },
            ("observation-dataset.schema.json", ("properties", "transitions", "items", "properties", "continuity_status", "enum")): {
                "demonstrated", "contradicted", "not_reported",
            },
            ("observation-dataset.schema.json", ("properties", "measurement_pairs", "items", "properties", "pair_type", "enum")):
                observations.MEASUREMENT_PAIR_TYPES,
            ("observation-dataset.schema.json", ("properties", "measurement_pairs", "items", "properties", "linkage_basis", "enum")):
                observations.MEASUREMENT_PAIR_LINKAGE_BASES,
            # phenotype-intake.schema.json (4)
            ("phenotype-intake.schema.json", ("$defs", "condition", "properties", "role", "enum")): {
                "comparator", "exposure", "other",
            },
            ("phenotype-intake.schema.json", ("$defs", "outcome", "properties", "status", "enum")):
                phenotype_intake.OUTCOMES,
            ("phenotype-intake.schema.json", ("$defs", "cohort", "properties", "population", "enum")):
                phenotype_intake.POPULATIONS,
            ("phenotype-intake.schema.json", ("$defs", "cohort", "properties", "selection_frame", "enum")): {
                "reported_complete", "partial", "not_reported",
            },
        }

        discovered_non_if_enums: set[tuple[str, tuple[str, ...]]] = set()
        for name, doc in self.schemas.items():
            for path_tuple, _ in _walk_schema_enums(doc):
                discovered_non_if_enums.add((name, path_tuple))
        self.assertEqual(discovered_non_if_enums, set(expected_map))

        for (schema_name, path_tuple), runtime_enum in expected_map.items():
            with self.subTest(schema=schema_name, field=".".join(path_tuple)):
                schema_enum = _get_at_path(self.schemas[schema_name], path_tuple)
                self.assertEqual(len(schema_enum), len(set(schema_enum)))
                self.assertEqual(set(schema_enum), set(runtime_enum))

    def test_all_tracked_observation_cards_and_fixtures_conform_to_schemas(self):
        cards = sorted(OBSERVATIONS_DIR.glob("*.json"))
        self.assertEqual(len(cards), 34)
        obs_schema = self.schemas["observation-dataset.schema.json"]

        for card_path in cards:
            with self.subTest(card=card_path.name):
                data = _load_json(card_path)
                errors = validate_schema_shape(data, obs_schema, self.schemas)
                self.assertEqual(errors, [], f"{card_path.name} schema errors: {errors}")

        obs_fixture = _load_json(OBS_FIXTURE)
        self.assertEqual(
            validate_schema_shape(obs_fixture, obs_schema, self.schemas),
            [],
        )

        pheno_schema = self.schemas["phenotype-intake.schema.json"]
        pheno_fixture = _load_json(PHENOTYPE_FIXTURE)
        self.assertEqual(
            validate_schema_shape(pheno_fixture, pheno_schema, self.schemas),
            [],
        )

    def test_negative_validator_catches_required_additional_enum_oneof_and_type_violations(self):
        obs_schema = self.schemas["observation-dataset.schema.json"]
        pheno_schema = self.schemas["phenotype-intake.schema.json"]
        base_obs = _load_json(OBS_FIXTURE)
        base_pheno = _load_json(PHENOTYPE_FIXTURE)

        # 1. Missing required key (top-level and nested $ref)
        missing_req = copy.deepcopy(base_obs)
        del missing_req["source_revision"]
        errs = validate_schema_shape(missing_req, obs_schema, self.schemas)
        self.assertTrue(any("missing required property 'source_revision'" in e for e in errs), errs)

        missing_nested = copy.deepcopy(base_pheno)
        del missing_nested["cohorts"][0]["specimens"][0]["condition_id"]
        errs = validate_schema_shape(missing_nested, pheno_schema, self.schemas)
        self.assertTrue(any("missing required property 'condition_id'" in e for e in errs), errs)

        # 2. additionalProperties: false violation
        extra_prop = copy.deepcopy(base_obs)
        extra_prop["unexpected_extra_field"] = 123
        errs = validate_schema_shape(extra_prop, obs_schema, self.schemas)
        self.assertTrue(any("unexpected additional property 'unexpected_extra_field'" in e for e in errs), errs)

        # 3. Enum drift violation (both runtime data & schema enum drift)
        bad_enum = copy.deepcopy(base_obs)
        bad_enum["observations"][0]["species"] = "zebrafish_unlisted"
        errs = validate_schema_shape(bad_enum, obs_schema, self.schemas)
        self.assertTrue(any("not in enum" in e for e in errs), errs)

        drifted_schemas = copy.deepcopy(self.schemas)
        drifted_schemas["developmental-observation.schema.json"]["properties"]["species"]["enum"].append("zebrafish_unlisted")
        self.assertNotEqual(
            set(drifted_schemas["developmental-observation.schema.json"]["properties"]["species"]["enum"]),
            set(observations.SPECIES),
        )

        # 4. oneOf violation (0 branches matched and mixed-kind violation via 'not')
        bad_summary_missing = copy.deepcopy(base_obs)
        bad_summary_missing["observations"][0]["observation"]["summary_statistic"] = {
            "kind": "median_iqr",
            "lower_quartile": 1.0,
            # missing upper_quartile
            "reported_sample_size": 10,
            "sample_size_scope": "cohort",
            "sample_size_source_locator": "Table 1",
            "source_literal": "2 (1-3)",
        }
        errs = validate_schema_shape(bad_summary_missing, obs_schema, self.schemas)
        self.assertTrue(any("oneOf expected exactly 1 matching branch, got 0" in e for e in errs), errs)

        bad_summary_mixed = copy.deepcopy(base_obs)
        bad_summary_mixed["observations"][0]["observation"]["summary_statistic"] = {
            "kind": "median_iqr",
            "lower_quartile": 1.0,
            "upper_quartile": 3.0,
            "mean": 2.0,  # forbidden by 'not' clause on median_iqr
            "reported_sample_size": 10,
            "sample_size_scope": "cohort",
            "sample_size_source_locator": "Table 1",
            "source_literal": "2 (1-3)",
        }
        errs = validate_schema_shape(bad_summary_mixed, obs_schema, self.schemas)
        self.assertTrue(any("oneOf expected exactly 1 matching branch, got 0" in e for e in errs), errs)

        # Synthetic >1 matching branch oneOf check
        multi_oneof_schema = {
            "oneOf": [
                {"type": "integer", "minimum": 0},
                {"type": "number", "maximum": 10},
            ]
        }
        errs = validate_schema_shape(5, multi_oneof_schema, self.schemas)
        self.assertTrue(any("oneOf expected exactly 1 matching branch, got 2" in e for e in errs), errs)

        # 5. bool must not satisfy const: 1 or integer/number, and trailing newline pattern check
        bool_version = copy.deepcopy(base_obs)
        bool_version["schema_version"] = True
        errs = validate_schema_shape(bool_version, obs_schema, self.schemas)
        self.assertTrue(any("expected const 1" in e for e in errs), errs)

        newline_id = copy.deepcopy(base_obs)
        newline_id["dataset_id"] = "synthetic-intake-example\n"
        errs = validate_schema_shape(newline_id, obs_schema, self.schemas)
        self.assertTrue(any("does not match pattern" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
