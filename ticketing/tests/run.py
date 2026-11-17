"""Reproducible isolated verification; unresolved auth never becomes a green full run."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "ticketing/tests/docker-compose.yml"
AUTH_BLOCKER = (
    "DEFERRED: full authentication/management acceptance requires the Core-owner-approved "
    "JWT profile and production integration (tasks 1.1, 4.2). Independent checks do not "
    "prove staff JWT verification. No auth-dependent test has been marked passed."
)


def require_dependencies(database_url, base_url):
    if not database_url or not base_url:
        raise ValueError("Real PostgreSQL and deployed HTTP URLs are required")
    with psycopg.connect(database_url, connect_timeout=2) as connection:
        connection.execute("SELECT 1")
    with urllib.request.urlopen(base_url + "/health", timeout=2) as response:
        if response.status != 200 or json.load(response).get("component") != "ticketing":
            raise ValueError("Deployed Ticketing health probe failed")


def execute(arguments, **kwargs):
    return subprocess.run(arguments, check=True, cwd=ROOT, timeout=180, **kwargs)


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return str(listener.getsockname()[1])


def build_previous_image(project, reports, previous_ref):
    source = reports / "previous-source"
    source.mkdir()
    archive = reports / "previous-source.tar"
    execute(
        [
            "git",
            "archive",
            "--format=tar",
            "--output=" + str(archive),
            previous_ref,
            "shared",
            "ticketing",
        ]
    )
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            target = (source / member.name).resolve()
            if (
                not target.is_relative_to(source.resolve())
                or member.issym()
                or member.islnk()
                or not (member.isfile() or member.isdir())
            ):
                raise ValueError("Unsafe previous-source archive member")
        bundle.extractall(source, filter="data")
    tag = project + "-previous:local"
    execute(["docker", "build", "-f", str(source / "ticketing/Dockerfile"), "-t", tag, str(source)])
    previous_sha = execute(
        ["git", "rev-parse", previous_ref], capture_output=True, text=True
    ).stdout.strip()
    return tag, previous_sha


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--all", action="store_true", help="Run all available checks; fail on auth blocker"
    )
    mode.add_argument(
        "--independent",
        action="store_true",
        help="Explicitly verify only JWT-independent functionality",
    )
    parser.add_argument(
        "--previous-ref",
        default="HEAD^",
        help="Previous release source; CI passes the pull request base commit SHA",
    )
    args = parser.parse_args(argv)
    project = "ticket-types-test-" + uuid4().hex[:12]
    command = ["docker", "compose", "-p", project, "-f", str(COMPOSE)]
    reports = ROOT / "reports/ticketing" / project
    reports.mkdir(parents=True)
    environment = os.environ.copy()
    # Fix host bindings for this project: Docker can reassign a random binding on restart.
    environment["TICKETING_TEST_DB_PORT"] = free_port()
    environment["TICKETING_TEST_API_PORT"] = free_port()
    try:
        previous_image, previous_sha = build_previous_image(project, reports, args.previous_ref)
        execute(
            command + ["up", "--build", "-d", "--wait", "--wait-timeout", "60"], env=environment
        )
        database_port = (
            execute(
                command + ["port", "db", "5432"], capture_output=True, text=True, env=environment
            )
            .stdout.strip()
            .split(":")[-1]
        )
        api_port = (
            execute(
                command + ["port", "api", "8001"], capture_output=True, text=True, env=environment
            )
            .stdout.strip()
            .split(":")[-1]
        )
        database_url = (
            "postgresql://ticketing_test:isolated_test_password@127.0.0.1:"
            + database_port
            + "/ticketing_test"
        )
        base_url = "http://127.0.0.1:" + api_port
        require_dependencies(database_url, base_url)
        environment.update(
            TICKETING_TEST_DATABASE_URL=database_url,
            TICKETING_TEST_BASE_URL=base_url,
            TICKETING_TEST_COMPOSE_PROJECT=project,
            TICKETING_TEST_PREVIOUS_IMAGE=previous_image,
            TICKETING_TEST_REPORTS=str(reports),
        )
        image_data = {}
        for name, tag in [("previous", previous_image), ("current", project + "-api")]:
            image_data[name] = execute(
                ["docker", "image", "inspect", tag, "--format", "{{.Id}}"],
                capture_output=True,
                text=True,
            ).stdout.strip()
        image_data["previous_source_commit"] = previous_sha
        image_data["current_source"] = "uncommitted working tree; no new commit created"
        (reports / "images.json").write_text(json.dumps(image_data, indent=2), encoding="utf-8")
        execute(
            [
                sys.executable,
                "-m",
                "pytest",
                "ticketing/tests",
                "--ticketing-external",
                "-q",
                "-p",
                "no:cacheprovider",
                "--junitxml=" + str(reports / "results.xml"),
            ],
            env=environment,
        )
        if args.all:
            print(AUTH_BLOCKER, file=sys.stderr)
            return 2
        print(
            "PASS: explicitly scoped independent suite; JWT and staff acceptance remain DEFERRED."
        )
        return 0
    except (subprocess.SubprocessError, OSError, ValueError, psycopg.Error) as error:
        print(
            f"Verification failed: {type(error).__name__}; inspect preserved reports/logs",
            file=sys.stderr,
        )
        return 1
    finally:
        logs = subprocess.run(
            command + ["logs", "--no-color"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        (reports / "containers.log").write_text(logs.stdout + logs.stderr, encoding="utf-8")
        subprocess.run(
            command + ["down", "-v", "--remove-orphans"], cwd=ROOT, timeout=60, check=True
        )


if __name__ == "__main__":
    raise SystemExit(main())
