"""Central PostgreSQL connection handling (Aurora-compatible).

A single place that turns ``DATABASE_URL`` into a psycopg (v3) connection so
every data-access module shares the same configuration. ``DATABASE_URL`` is a
standard libpq URL, e.g.::

    postgresql://user:password@host:5432/dbname

It is loaded from ``backend/.env`` in development (see ``src/__init__``) and is
provided as an environment variable in AWS (App Runner -> Aurora).
"""

import os

import psycopg
from psycopg.rows import dict_row

__all__ = ["connect", "dict_row"]


def connect(*, readonly: bool = False) -> psycopg.Connection:
    """Open a new connection to the database from ``DATABASE_URL``.

    Use as a context manager so the transaction is committed (or rolled back on
    error) and the connection closed on block exit::

        with connect() as conn:
            conn.execute(...)

    ``readonly=True`` marks the session read-only as defence in depth for the
    query paths that must never write (login lookups, NL->SQL search).
    """
    conn = psycopg.connect(os.environ["DATABASE_URL"])
    if readonly:
        # Settable immediately after connect, before any transaction starts.
        conn.read_only = True

    return conn
