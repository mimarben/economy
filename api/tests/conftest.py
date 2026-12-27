"""Shared pytest fixtures for the Economy API test suite.

This file is ADDITIVE: existing test modules keep their own local fixtures
(pytest resolves module-level fixtures before conftest, so there is no collision).
New test modules can rely on the shared fixtures here instead of redefining them.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY


# SQLite has no native JSONB or ARRAY. Compile them as JSON/TEXT when building
# the in-memory schema (Base.metadata contains every model, including these).
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


from models import Base  # noqa: E402  (shim must register before create_all)


@pytest.fixture
def db_session():
    """Fresh in-memory SQLite session, isolated per test (recreated, not rolled back)."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
