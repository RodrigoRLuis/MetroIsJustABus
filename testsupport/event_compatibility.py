"""Compatibility checks for versioned event schemas."""

import json
import os
import posixpath
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from testsupport import contracts

_ANNOTATIONS = {
    "$defs",
    "$comment",
    "title",
    "description",
    "examples",
    "default",
    "deprecated",
    "readOnly",
    "writeOnly",
}
_MINIMUM_KEYWORDS = {
    "minimum",
    "exclusiveMinimum",
    "minLength",
    "minItems",
    "minProperties",
    "minContains",
}
_MAXIMUM_KEYWORDS = {
    "maximum",
    "exclusiveMaximum",
    "maxLength",
    "maxItems",
    "maxProperties",
    "maxContains",
}
_KNOWN_KEYWORDS = _ANNOTATIONS | {
    "type",
    "enum",
    "const",
    "required",
    "properties",
    "additionalProperties",
    "items",
    "allOf",
    "uniqueItems",
    "multipleOf",
    "pattern",
    "format",
    "contentEncoding",
    "contentMediaType",
} | _MINIMUM_KEYWORDS | _MAXIMUM_KEYWORDS
_MISSING = object()


def _type_set(value: Any) -> set[str] | None:
    if isinstance(value, str):
        return {value}
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return set(value)
    return None


def _old_types_are_accepted(old: set[str], new: set[str]) -> bool:
    return all(
        old_type in new or (old_type == "integer" and "number" in new)
        for old_type in old
    )


def _json_value(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _finite_values_fit_candidate(previous: dict[str, Any], candidate: dict[str, Any]) -> bool:
    if "const" not in previous:
        return False
    values = [previous["const"]]
    if any(_references(candidate)):
        return False

    for keyword in set(previous) | set(candidate):
        if keyword.startswith("x-"):
            continue
        if keyword not in _KNOWN_KEYWORDS and previous.get(keyword, _MISSING) != candidate.get(
            keyword, _MISSING
        ):
            return False

    validator = Draft202012Validator(
        candidate,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    return all(validator.is_valid(value) for value in values)


def _schema_or_boolean_issues(old: Any, new: Any, path: str) -> list[str]:
    if old == new or new is True:
        return []
    if old is True or new is False:
        return [f"{path} became more restrictive"]
    if old is False:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        return schema_compatibility_issues(old, new, path)
    return [f"{path} changed to an unclassified schema"]


def schema_compatibility_issues(
    previous: Any, candidate: Any, path: str = "$"
) -> list[str]:
    """Return changes that may reject instances accepted by a previous schema."""
    if previous == candidate:
        return []
    if not isinstance(previous, dict) or not isinstance(candidate, dict):
        return [f"{path} changed schema shape"]
    if _finite_values_fit_candidate(previous, candidate):
        return []

    issues: list[str] = []
    keys = set(previous) | set(candidate)

    old_type = previous.get("type", _MISSING)
    new_type = candidate.get("type", _MISSING)
    if old_type != new_type:
        old_types = _type_set(old_type) if old_type is not _MISSING else None
        new_types = _type_set(new_type) if new_type is not _MISSING else None
        if old_type is _MISSING:
            issues.append(f"{path}.type adds a constraint")
        elif new_type is _MISSING:
            pass
        elif old_types is None or new_types is None:
            if new_type is not _MISSING:
                issues.append(f"{path}.type changed to an unclassified value")
        elif not _old_types_are_accepted(old_types, new_types):
            issues.append(f"{path}.type excludes a previously accepted type")

    old_enum = previous.get("enum", _MISSING)
    new_enum = candidate.get("enum", _MISSING)
    if old_enum != new_enum:
        if isinstance(old_enum, list) and isinstance(new_enum, list):
            new_values = {_json_value(value) for value in new_enum}
            if any(_json_value(value) not in new_values for value in old_enum):
                issues.append(f"{path}.enum excludes a previously accepted value")
        elif old_enum is _MISSING and new_enum is not _MISSING:
            issues.append(f"{path}.enum restricts previously accepted values")

    old_const = previous.get("const", _MISSING)
    new_const = candidate.get("const", _MISSING)
    const_changed = (
        old_const is not _MISSING
        and new_const is not _MISSING
        and _json_value(old_const) != _json_value(new_const)
    ) or ((old_const is _MISSING) != (new_const is _MISSING))
    if const_changed:
        if new_const is not _MISSING:
            issues.append(f"{path}.const changed")

    old_required = previous.get("required", [])
    new_required = candidate.get("required", [])
    if "required" in keys and (
        not isinstance(old_required, list) or not isinstance(new_required, list)
    ):
        issues.append(f"{path}.required changed to an unclassified value")
    elif set(new_required) - set(old_required):
        issues.append(f"{path}.required adds a required property")

    old_properties = previous.get("properties", {})
    new_properties = candidate.get("properties", {})
    if "properties" in keys and (
        not isinstance(old_properties, dict) or not isinstance(new_properties, dict)
    ):
        issues.append(f"{path}.properties changed to an unclassified value")
    elif isinstance(old_properties, dict) and isinstance(new_properties, dict):
        for name in sorted(set(old_properties) - set(new_properties)):
            issues.append(f"{path}.properties.{name} was removed")
        for name in sorted(set(old_properties) & set(new_properties)):
            issues.extend(
                schema_compatibility_issues(
                    old_properties[name], new_properties[name], f"{path}.properties.{name}"
                )
            )

    for keyword in _MINIMUM_KEYWORDS | _MAXIMUM_KEYWORDS:
        old_value = previous.get(keyword, _MISSING)
        new_value = candidate.get(keyword, _MISSING)
        if old_value == new_value:
            continue
        if old_value is _MISSING:
            issues.append(f"{path}.{keyword} adds a constraint")
        elif new_value is not _MISSING:
            is_tighter = (
                new_value > old_value
                if keyword in _MINIMUM_KEYWORDS
                else new_value < old_value
            )
            if is_tighter:
                issues.append(f"{path}.{keyword} tightens a constraint")

    for keyword in ("pattern", "format", "contentEncoding", "contentMediaType", "multipleOf"):
        if (
            previous.get(keyword, _MISSING) != candidate.get(keyword, _MISSING)
            and keyword in candidate
        ):
            issues.append(f"{path}.{keyword} changed or adds a constraint")

    if previous.get("uniqueItems") != candidate.get("uniqueItems"):
        if candidate.get("uniqueItems") is True:
            issues.append(f"{path}.uniqueItems adds a constraint")

    for keyword in ("items", "additionalProperties"):
        if previous.get(keyword) != candidate.get(keyword):
            issues.extend(
                _schema_or_boolean_issues(
                    previous.get(keyword, True),
                    candidate.get(keyword, True),
                    f"{path}.{keyword}",
                )
            )

    old_all_of = previous.get("allOf", [])
    new_all_of = candidate.get("allOf", [])
    if "allOf" in keys and (
        not isinstance(old_all_of, list) or not isinstance(new_all_of, list)
    ):
        issues.append(f"{path}.allOf changed to an unclassified value")
    elif isinstance(old_all_of, list) and isinstance(new_all_of, list):
        if len(new_all_of) > len(old_all_of):
            issues.append(f"{path}.allOf adds a constraint")
        for index, (old_schema, new_schema) in enumerate(zip(old_all_of, new_all_of)):
            issues.extend(
                schema_compatibility_issues(
                    old_schema, new_schema, f"{path}.allOf[{index}]"
                )
            )

    handled = (
        _KNOWN_KEYWORDS
        | {"required", "properties", "additionalProperties", "items", "allOf"}
        | _MINIMUM_KEYWORDS
        | _MAXIMUM_KEYWORDS
    )
    for keyword in sorted(keys - handled):
        if keyword.startswith("x-") or (
            keyword in previous
            and keyword in candidate
            and previous[keyword] == candidate[keyword]
        ):
            continue
        issues.append(f"{path}.{keyword} changed to an unclassified keyword")

    return issues


def _event_schemas(
    documents: dict[str, Any],
) -> dict[tuple[str, int], tuple[str, dict[str, Any]]]:
    result = {}
    for path, document in documents.items():
        if not path.startswith("contracts/events/") or not isinstance(document, dict):
            continue
        properties = document.get("properties", {})
        event_type = properties.get("event_type", {}).get("const")
        version = properties.get("event_version", {}).get("const")
        if isinstance(event_type, str) and isinstance(version, int):
            key = (event_type, version)
            if key in result:
                raise ValueError(f"duplicate event contract for {event_type} v{version}")
            result[key] = (path, document)
    return result


def _resolve_reference(source: str, reference: str) -> tuple[str, str]:
    parsed = urlsplit(reference)
    if parsed.scheme or parsed.netloc:
        raise ValueError(f"event contracts must not use remote references: {reference}")
    target_path = source
    if parsed.path:
        target_path = posixpath.normpath(
            posixpath.join(posixpath.dirname(source), unquote(parsed.path))
        )
    if not target_path.startswith(("contracts/events/", "contracts/schemas/")):
        raise ValueError(f"event contract reference escapes contracts/: {reference}")
    fragment = unquote(parsed.fragment)
    if fragment and not fragment.startswith("/"):
        raise ValueError(f"unsupported named JSON Schema anchor: {reference}")
    return target_path, fragment


def _pointer_value(document: Any, fragment: str) -> Any:
    value = document
    if not fragment:
        return value
    for token in fragment.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def _references(node: Any):
    if isinstance(node, dict):
        reference = node.get("$ref")
        if isinstance(reference, str):
            yield reference
        for key, value in node.items():
            if key in {"$defs", "examples"}:
                continue
            yield from _references(value)
    elif isinstance(node, list):
        for value in node:
            yield from _references(value)


def _reachable_schemas(documents: dict[str, Any], root_path: str) -> dict[tuple[str, str], Any]:
    found: dict[tuple[str, str], Any] = {}
    pending = [(root_path, "")]
    while pending:
        path, fragment = pending.pop()
        key = (path, fragment)
        if key in found:
            continue
        document = documents.get(path)
        if document is None:
            continue
        node = _pointer_value(document, fragment)
        found[key] = node
        for reference in _references(node):
            pending.append(_resolve_reference(path, reference))
    return found


def _registry(documents: dict[str, Any]) -> Registry:
    resources = []
    for path, document in documents.items():
        uri = (contracts.REPO_ROOT / Path(*path.split("/"))).resolve().as_uri()
        resource = Resource(contents=document, specification=DRAFT202012)
        resources.append((uri, resource))
        if isinstance(document, dict) and isinstance(document.get("$id"), str):
            resources.append((document["$id"], resource))
    return Registry().with_resources(resources)


def event_contract_validator(
    documents: dict[str, Any], event_schema_path: str
) -> Draft202012Validator:
    uri = (contracts.REPO_ROOT / Path(*event_schema_path.split("/"))).resolve().as_uri()
    return Draft202012Validator(
        {"$ref": uri},
        registry=_registry(documents),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def event_contract_compatibility_issues(
    previous: dict[str, Any], candidate: dict[str, Any]
) -> list[str]:
    """Find removed versions and breaking changes in effective event schemas."""
    previous_events = _event_schemas(previous)
    candidate_events = _event_schemas(candidate)
    issues: list[str] = []

    for event_key, (previous_path, previous_schema) in previous_events.items():
        current = candidate_events.get(event_key)
        event_type, version = event_key
        if current is None:
            issues.append(f"{event_type} v{version} schema was removed")
            continue
        candidate_path, _ = current
        if previous_path != candidate_path:
            issues.append(f"{event_type} v{version} schema path changed")
            continue

        old_nodes = _reachable_schemas(previous, previous_path)
        new_nodes = _reachable_schemas(candidate, candidate_path)
        for node_key, old_node in old_nodes.items():
            new_node = new_nodes.get(node_key)
            if new_node is None:
                issues.append(f"{event_type} v{version} removed referenced schema {node_key}")
                continue
            issues.extend(
                f"{event_type} v{version}: {problem}"
                for problem in schema_compatibility_issues(
                    old_node, new_node, f"{node_key[0]}{node_key[1]}"
                )
            )

        validator = event_contract_validator(candidate, candidate_path)
        for index, example in enumerate(previous_schema.get("examples", [])):
            if not isinstance(example, dict):
                continue
            errors = list(validator.iter_errors(example))
            if errors:
                issues.append(
                    f"{event_type} v{version} base example {index} is invalid under the "
                    f"candidate schema: {errors[0].message}"
                )

    return issues


def _git_json_documents(base_revision: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", base_revision):
        raise ValueError("event contract base revision must be a full Git commit SHA")
    listed = subprocess.run(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            base_revision,
            "--",
            "contracts/events",
            "contracts/schemas",
        ],
        cwd=contracts.REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    paths = [path for path in listed.stdout.splitlines() if path.endswith(".json")]
    if not paths:
        raise ValueError(f"no event contract schemas found at base revision {base_revision}")

    documents = {}
    for path in paths:
        result = subprocess.run(
            ["git", "show", f"{base_revision}:{path}"],
            cwd=contracts.REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        documents[path] = json.loads(result.stdout)
    return documents


def current_event_contract_documents() -> dict[str, Any]:
    documents = {}
    for directory in ("events", "schemas"):
        for path in (contracts.CONTRACTS / directory).glob("*.json"):
            documents[contracts.relative(path)] = contracts.load(path)
    return documents


def check_event_contract_compatibility(base_revision: str) -> list[str]:
    """Compare the working tree's event contracts with a supplied Git base commit."""
    return event_contract_compatibility_issues(
        _git_json_documents(base_revision),
        current_event_contract_documents(),
    )


def required_event_contract_base_revision() -> str:
    """Return the CI-provided base commit, or fall back to git merge-base locally."""
    revision = os.environ.get("EVENT_CONTRACT_BASE_REF", "").strip()
    if revision:
        return revision

    if os.environ.get("CI", "").strip().lower() == "true":
        raise RuntimeError(
            "EVENT_CONTRACT_BASE_REF is required to run the event contract compatibility gate"
        )

    for target in ("origin/main", "main"):
        result = subprocess.run(
            ["git", "merge-base", target, "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()

    raise RuntimeError(
        "EVENT_CONTRACT_BASE_REF is unset and could not resolve "
        "git merge-base with origin/main or main"
    )
