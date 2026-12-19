"""Catalogue seeding upgrades only untouched legacy descriptions."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from importlib.resources import files

from fastapi.testclient import TestClient

from splitlab.api import create_app
from splitlab.bnpl_api import LEGACY_CATALOGUE_DESCRIPTION

AUTH_SECRET = "test-only-auth-secret-that-is-long-enough-1234567890"


def _catalogue() -> dict[str, dict[str, object]]:
    source = files("splitlab").joinpath("data", "products.json")
    return {item["id"]: item for item in json.loads(source.read_text(encoding="utf-8"))}


def _rows(path) -> dict[str, tuple[object, ...]]:
    with closing(sqlite3.connect(path)) as connection:
        return {
            row[0]: row[1:]
            for row in connection.execute(
                "SELECT product_id, description, name, price_minor, is_active "
                "FROM products"
            )
        }


def test_seed_refreshes_only_untouched_legacy_descriptions(tmp_path) -> None:
    db = tmp_path / "catalogue.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)):
        pass

    catalogue = _catalogue()
    with closing(sqlite3.connect(db)) as connection:
        connection.execute(
            "UPDATE products SET description=?, is_active=0 WHERE product_id='headphones'",
            (LEGACY_CATALOGUE_DESCRIPTION,),
        )
        connection.execute(
            "UPDATE products SET description=NULL WHERE product_id='keyboard'"
        )
        connection.execute(
            "UPDATE products SET description='' WHERE product_id='books'"
        )
        connection.execute(
            "UPDATE products SET description='Админское описание' "
            "WHERE product_id='monitor'"
        )
        connection.execute(
            "UPDATE products SET name='Изменённое имя', price_minor=123456 "
            "WHERE product_id='backpack'"
        )
        connection.execute(
            "INSERT INTO products "
            "(product_id, name, description, category, price_minor, is_active, "
            "created_at, updated_at, version) "
            "VALUES ('custom-user-demo-1', 'Свой товар', ?, 'Свои товары', "
            "100, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1)",
            (LEGACY_CATALOGUE_DESCRIPTION,),
        )
        connection.commit()

    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)):
        pass
    first = _rows(db)

    for product_id in ("headphones", "keyboard", "books"):
        assert first[product_id][0] == catalogue[product_id]["description"]
    assert first["headphones"][3] == 0
    assert first["monitor"][0] == "Админское описание"
    assert first["backpack"][0] == catalogue["backpack"]["description"]
    assert first["backpack"][1:3] == ("Изменённое имя", 123456)
    assert first["custom-user-demo-1"][0] == LEGACY_CATALOGUE_DESCRIPTION

    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)):
        pass
    assert _rows(db) == first
