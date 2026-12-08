"""Load the documents in contracts/ and validate instances against them.

Every JSON and YAML document is registered under its file URI (and its $id, if any), so relative
$refs between OpenAPI documents, data schemas and event schemas resolve exactly as written.
"""

import json
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = REPO_ROOT / "contracts"
CORE_OPENAPI = CONTRACTS / "openapi" / "core-v1.yaml"
NOTIFICATION_OPENAPI = CONTRACTS / "openapi" / "notification-v1.yaml"
HTTP_METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


class _JsonCompatibleLoader(yaml.SafeLoader):
    """YAML loader that keeps dates and timestamps as strings, as a JSON client would see them."""


_JsonCompatibleLoader.yaml_implicit_resolvers = {
    key: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        return json.loads(text)
    return yaml.load(text, Loader=_JsonCompatibleLoader)  # noqa: S506 - safe loader subclass


def documents() -> list[Path]:
    return sorted(
        path for path in CONTRACTS.rglob("*") if path.suffix in {".json", ".yaml", ".yml"}
    )


def relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def uri(path: Path) -> str:
    return path.resolve().as_uri()


def is_openapi(document: Any) -> bool:
    return isinstance(document, dict) and "openapi" in document


@lru_cache(maxsize=1)
def registry() -> Registry:
    resources = []
    for path in documents():
        contents = load(path)
        resource = Resource(contents=contents, specification=DRAFT202012)
        resources.append((uri(path), resource))
        if isinstance(contents, dict) and isinstance(contents.get("$id"), str):
            resources.append((contents["$id"], resource))
    return Registry().with_resources(resources)


def validator(schema_uri: str) -> Draft202012Validator:
    return Draft202012Validator(
        {"$ref": schema_uri},
        registry=registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def errors(schema_uri: str, instance: Any) -> list[str]:
    return [
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in validator(schema_uri).iter_errors(instance)
    ]


def escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def resolve(reference: str, base_uri: str) -> tuple[str, Any]:
    """Resolve a $ref against a base URI; return the target's absolute URI and contents."""
    resolved = registry().resolver(base_uri=base_uri).lookup(reference)
    return urljoin(base_uri, reference), resolved.contents


def references(node: Any, pointer: str = "") -> Iterator[tuple[str, str]]:
    """Yield (pointer, $ref) for every $ref in a document."""
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield pointer, node["$ref"]
        for key, value in node.items():
            yield from references(value, f"{pointer}/{escape(str(key))}")
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from references(item, f"{pointer}/{index}")


def examples(path: Path) -> Iterator[tuple[str, str, Any]]:
    """Yield (example id, schema URI, instance) for every example in a contract document.

    Schema `examples` lists are validated against the schema that holds them; OpenAPI media type and
    parameter `example`/`examples` against their `schema`.
    """
    base = uri(path)

    def walk(node: Any, pointer: str) -> Iterator[tuple[str, str, Any]]:
        if isinstance(node, dict):
            if isinstance(node.get("examples"), list):
                for index, instance in enumerate(node["examples"]):
                    yield f"{pointer}/examples/{index}", f"{base}#{pointer}", instance
            if isinstance(node.get("schema"), dict):
                if "example" in node:
                    yield f"{pointer}/example", f"{base}#{pointer}/schema", node["example"]
                if isinstance(node.get("examples"), dict):
                    for name, example in node["examples"].items():
                        yield (
                            f"{pointer}/examples/{escape(name)}",
                            f"{base}#{pointer}/schema",
                            example["value"],
                        )
            for key, value in node.items():
                if key in {"examples", "example"}:
                    continue
                yield from walk(value, f"{pointer}/{escape(str(key))}")
        elif isinstance(node, list):
            for index, item in enumerate(node):
                yield from walk(item, f"{pointer}/{index}")

    yield from walk(load(path), "")


def operations(document: dict) -> Iterator[tuple[str, str, dict]]:
    for path, item in document.get("paths", {}).items():
        for method in HTTP_METHODS:
            if method in item:
                yield path, method, item[method]


def response_object(document: dict, response: dict) -> tuple[str, dict]:
    """Follow a response $ref inside the same document; return its pointer and object."""
    if "$ref" in response:
        pointer = response["$ref"].removeprefix("#")
        node: Any = document
        for token in pointer.strip("/").split("/"):
            node = node[token.replace("~1", "/").replace("~0", "~")]
        return pointer, node
    return "", response


def response_schema_uri(
    path: str, method: str, status: int | str, openapi: Path = CORE_OPENAPI
) -> str:
    """URI of the JSON response schema that an OpenAPI document (default core-v1.yaml) declares for
    one operation and status."""
    document = load(openapi)
    response = document["paths"][path][method]["responses"][str(status)]
    pointer, _ = response_object(document, response)
    if not pointer:
        pointer = f"/paths/{escape(path)}/{method}/responses/{status}"
    return f"{uri(openapi)}#{pointer}/content/application~1json/schema"


def validate_response(
    path: str, method: str, status: int, body: Any, openapi: Path = CORE_OPENAPI
) -> list[str]:
    return errors(response_schema_uri(path, method, status, openapi), body)
