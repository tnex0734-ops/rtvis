#!/usr/bin/env python3
"""Run a command (usually the test suite) against a throwaway MySQL / TiDB schema.

    RTVIS_CI_MYSQL_URL='mysql://user:pass@host:4000/anything' \
        backend/.venv/bin/python scripts/run_against_mysql.py -- \
        backend/.venv/bin/python -m pytest -q backend/tests

    # or keep the URL in a file (mode 600) instead of the environment:
    ... scripts/run_against_mysql.py --url-file /path/to/dsn -- <command>

A schema named ``rtvis_ci_<random>`` is created on the server, the child process gets
``DATABASE_URL`` / ``RTVIS_TEST_DATABASE_URL`` pointing at it (plus
``ALLOW_EXTERNAL_DATABASE=true``), and the schema is dropped afterwards whatever the outcome.
The database named in the URL is never used, so the URL of a live deployment can be given
without touching its data. Credentials are never printed.
"""
from __future__ import annotations

import argparse
import os
import secrets
import signal
import ssl
import subprocess
import sys
import urllib.parse

import certifi
import pymysql

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url-file", help="file containing the server URL (default: $RTVIS_CI_MYSQL_URL)")
    parser.add_argument("--keep", action="store_true", help="do not drop the schema afterwards (debugging)")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command to run (prefix with --)")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("no command given")
    raw = open(args.url_file).read().strip() if args.url_file else os.environ.get("RTVIS_CI_MYSQL_URL", "")
    if not raw:
        parser.error("set RTVIS_CI_MYSQL_URL or pass --url-file")
    parts = urllib.parse.urlsplit(raw)
    if not parts.scheme.startswith(("mysql", "mariadb")):
        parser.error("the URL must be a mysql:// URL")
    named = parts.path.lstrip("/")
    schema = f"rtvis_ci_{secrets.token_hex(4)}"
    assert schema != named

    def connect():
        options: dict[str, object] = dict(
            host=parts.hostname,
            port=parts.port or 3306,
            user=urllib.parse.unquote(parts.username or ""),
            password=urllib.parse.unquote(parts.password or ""),
            autocommit=True,
            connect_timeout=15,
        )
        if (parts.hostname or "") not in LOCAL_HOSTS:
            options["ssl"] = ssl.create_default_context(cafile=certifi.where())
        return pymysql.connect(**options)

    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE `{schema}`")
        cur.execute("SELECT VERSION()")
        version = cur.fetchone()[0]
    print(f"[mysql-ci] server {version}; created schema {schema}", flush=True)
    url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/" + schema, parts.query, ""))
    env = dict(os.environ)
    env.pop("RTVIS_CI_MYSQL_URL", None)
    env.update({"DATABASE_URL": url, "RTVIS_TEST_DATABASE_URL": url, "ALLOW_EXTERNAL_DATABASE": "true"})
    code = 1

    def terminate(signum, _frame):
        # SIGTERM/SIGHUP (job killed, terminal closed): still drop the schema in the finally block.
        raise KeyboardInterrupt(f"signal {signum}")

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, terminate)
    child: subprocess.Popen | None = None
    try:
        child = subprocess.Popen(command, env=env)
        code = child.wait()
    except KeyboardInterrupt as exc:
        print(f"[mysql-ci] interrupted ({exc}); stopping the command", flush=True)
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        code = 130
    finally:
        if args.keep:
            print(f"[mysql-ci] kept schema {schema}", flush=True)
        else:
            with connect() as conn, conn.cursor() as cur:
                cur.execute(f"DROP DATABASE IF EXISTS `{schema}`")
            print(f"[mysql-ci] dropped schema {schema}", flush=True)
    print(f"[mysql-ci] command exit code {code}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
