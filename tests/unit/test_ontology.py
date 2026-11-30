import copy
from pathlib import Path

import pytest
import yaml

from abx.semantic.ontology import Ontology, check, load_ontology

MIN = {
    "version": 1,
    "company": "Test Co",
    "currency": "GBP",
    "domains": {"sales": "Sales."},
    "data_classes": {"internal": "Internal.", "confidential": "Confidential."},
    "entities": {
        "customer": {
            "table": "customers",
            "kind": "base",
            "domain": "sales",
            "class": "internal",
            "description": "Customers.",
            "primary_key": ["customer_id"],
            "columns": {
                "customer_id": {"type": "STRING", "description": "Id."},
                "name": {"type": "STRING", "description": "Name.", "class": "confidential"},
            },
        },
        "order": {
            "table": "orders",
            "kind": "base",
            "domain": "sales",
            "class": "internal",
            "description": "Orders.",
            "primary_key": ["order_id"],
            "columns": {
                "order_id": {"type": "STRING", "description": "Id."},
                "customer_id": {"type": "STRING", "description": "Customer."},
                "amount": {"type": "DECIMAL(18, 2)", "description": "Amount."},
            },
            "foreign_keys": [{"columns": ["customer_id"], "references": "customer"}],
        },
    },
    "metric_views": {
        "order_metrics": {
            "comment": "Orders.",
            "source": "orders",
            "joins": [
                {
                    "name": "dim_customer",
                    "source": "customers",
                    "on": "source.customer_id = dim_customer.customer_id",
                }
            ],
            "dimensions": [{"name": "Customer", "expr": "dim_customer.name"}],
            "measures": [{"name": "Revenue", "expr": "SUM(source.amount)", "currency": "GBP"}],
        }
    },
}


def _ont(mutate=None) -> Ontology:
    data = copy.deepcopy(MIN)
    if mutate:
        mutate(data)
    return Ontology.model_validate(data)


def test_minimal_ontology_is_clean():
    ont = _ont()
    assert check(ont) == []
    assert ont.entities["customer"].column_class("name") == "confidential"
    assert ont.entities["customer"].column_class("customer_id") == "internal"
    assert ont.tables("base") == ["customers", "orders"]


def test_repo_ontology_is_clean(repo_root: Path):
    ont = load_ontology(repo_root / "packs" / "novaclean" / "ontology.yaml")
    assert check(ont) == []
    assert {"gtn_metrics", "promo_metrics", "plan_metrics"} <= set(ont.metric_views)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda d: d["entities"]["order"]["foreign_keys"][0].update(references="nope"),
            "unknown entity",
        ),
        (lambda d: d["entities"]["order"].update(primary_key=["missing"]), "primary key column"),
        (lambda d: d["entities"]["order"].update(domain="hr"), "unknown domain"),
        (lambda d: d["entities"]["order"].update({"class": "secret"}), "unknown data class"),
        (
            lambda d: d["entities"]["order"]["columns"]["amount"].update(type="MONEY"),
            "unsupported type",
        ),
        (lambda d: d["entities"]["order"].update(table="customers"), "also declared"),
        (
            lambda d: d["metric_views"]["order_metrics"].update(source="nope"),
            "not a declared table",
        ),
        (
            lambda d: d["metric_views"]["order_metrics"]["joins"][0].update(name="customer"),
            "prefixes column",
        ),
        (
            lambda d: d["metric_views"]["order_metrics"]["measures"][0].update(percent=True),
            "both currency and percent",
        ),
        (
            lambda d: d["metric_views"]["order_metrics"]["dimensions"].append(
                {"name": "Revenue", "expr": "x"}
            ),
            "duplicate field names",
        ),
    ],
)
def test_check_reports_each_problem(mutate, message):
    problems = check(_ont(mutate))
    assert any(message in p for p in problems), problems


def test_unknown_keys_are_rejected(tmp_path: Path):
    data = copy.deepcopy(MIN)
    data["entities"]["order"]["columns"]["amount"]["descripton"] = "typo"
    path = tmp_path / "o.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="descripton"):
        load_ontology(path)
