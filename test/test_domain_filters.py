"""Odoo domains select the right registrants with the DB connector."""

import importlib
import pathlib
import sys
import types
from datetime import date

import pytest
from sqlalchemy import Date, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Session, mapped_column

PACKAGE = "openg2p_bg_task_registry_adapters"
ADAPTERS = (
    pathlib.Path(__file__).resolve().parent.parent
    / "extensions"
    / "registry-adapters"
    / "src"
)
sys.path.insert(0, str(ADAPTERS))

domain = importlib.import_module(f"{PACKAGE}.domain")


class _Base(DeclarativeBase):
    pass


class _Person(_Base):
    __tablename__ = "person"

    internal_record_id = mapped_column(String, primary_key=True)
    name = mapped_column(String)
    birth_date = mapped_column(Date)


@pytest.fixture(scope="module")
def session():
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                _Person(
                    internal_record_id="1", name="Maria", birth_date=date(1990, 1, 1)
                ),
                _Person(
                    internal_record_id="2", name="Jose", birth_date=date(2000, 1, 1)
                ),
                _Person(internal_record_id="3"),
            ]
        )
        db.commit()
        yield db


@pytest.fixture
def transport(monkeypatch):
    # _transport needs one model from the platform package, which CI lacks.
    platform = types.ModuleType("openg2p_bg_task_models.models")
    platform.BeneficiaryListDetails = object
    package = types.ModuleType(f"{PACKAGE}.computations")
    package.__path__ = [str(ADAPTERS / PACKAGE / "computations")]
    monkeypatch.setitem(sys.modules, "openg2p_bg_task_models.models", platform)
    monkeypatch.setitem(sys.modules, package.__name__, package)
    monkeypatch.delitem(sys.modules, f"{package.__name__}._transport", raising=False)
    return importlib.import_module(f"{package.__name__}._transport")


@pytest.mark.parametrize(
    "leaf, expected",
    [
        ("('name', 'like', 'ar')", ["1"]),
        ("('name', 'ilike', 'MAR')", ["1"]),
        ("('name', 'not like', 'ar')", ["2", "3"]),
        ("('name', 'not ilike', 'MAR')", ["2", "3"]),
        ("('name', '=', False)", ["3"]),
        ("('name', '!=', False)", ["1", "2"]),
        ("('birth_date', '<', '1995-01-01')", ["1"]),
        ("('birth_date', 'in', ['2000-01-01'])", ["2"]),
    ],
)
def test_domain_selects_rows(session, leaf, expected):
    clause = domain.sqlalchemy_clause(f"[{leaf}]", _Person)
    statement = select(_Person.internal_record_id).where(clause)
    assert sorted(session.scalars(statement)) == expected


def test_invalid_date_is_a_domain_error():
    with pytest.raises(domain.DomainError):
        domain.sqlalchemy_clause("[('birth_date', '<', 'soon')]", _Person)


@pytest.mark.parametrize("operator", ["UNION", "INTERSECT", "EXCEPT"])
def test_more_than_two_rules_combine(transport, operator):
    rules = [("[]", "UNION"), ("[]", "UNION"), ("[]", operator)]
    statement = transport._combine_db(_Person, rules, allowed=None)
    assert f" {operator} " in str(statement)
