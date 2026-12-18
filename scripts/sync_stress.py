"""Bounded load check for the disposable CI server. No remote target or redirects."""

import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from time import perf_counter


def call(path, token=None, data=None, key=None):
    connection = HTTPConnection("127.0.0.1", 8011, timeout=15)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    try:
        connection.request("POST" if data is not None else "GET", "/api/v1/" + path,
                           None if data is None else json.dumps(data), headers)
        response = connection.getresponse()
        payload = response.read()
        if response.status not in (200, 201):
            raise RuntimeError(f"{path.split('/')[0]} returned {response.status}")
        return json.loads(payload)
    finally:
        connection.close()


def main():
    users = []
    for _ in range(3):
        login = {"username": "load_" + secrets.token_hex(5), "password": secrets.token_hex(12)}
        call("auth/register", data=login)
        users.append(call("auth/login", data=login)["access_token"])
    owner = users[0]
    body = {"product_id": "headphones", "profile": {
        "income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "10000.00",
    }}
    credit = {"amount": "8000.00", "idempotency_key": "sync-credit"}
    with ThreadPoolExecutor(max_workers=16) as pool:
        def burst(path, data, key):
            return list(pool.map(lambda _: call(path, owner, data, key), range(16)))

        topups = burst("wallets/me/topup", credit, None)
        assert sum(not row["already_processed"] for row in topups) == 1
        orders = burst("underwriting/applications", body, "sync-order")
        assert len({row["order"]["order_id"] for row in orders}) == 1
        first = orders[0]["order"]["payment_plan"]["installments"][0]["installment_id"]
        paid = burst(f"installments/{first}/pay", {}, "sync-pay")
        assert sum(not row["already_processed"] for row in paid) == 1

        routes = ["products", "wallets/me", "orders", "installments", "wallets/me/transactions",
                  "reminders", "users/me/summary", "payments"]

        def read(i):
            path = routes[i % len(routes)]
            user = users[(i // len(routes)) % len(users)]
            start = perf_counter()
            result = call(path, user)
            if path == "products":
                assert any(p["product_id"] == "headphones" and p["price"] == "8000.00" for p in result["items"])
            elif path == "wallets/me":
                assert result["balance"] == ("6000.00" if user == owner else "0.00")
            elif path == "users/me/summary":
                assert result["paid"] == int(user == owner)
            else:
                counts = {"orders": 1, "installments": 4, "wallets/me/transactions": 2, "payments": 1, "reminders": 0}
                assert result["total"] == (counts[path] if user == owner else 0)
            return (perf_counter() - start) * 1000

        elapsed = sorted(pool.map(read, range(384)))
        def mixed(i):
            if i % 6 == 0:
                return call("wallets/me/topup", users[1], {"amount": "1.00", "idempotency_key": "mixed"})
            index = i % 3
            expected = ({"6000.00"}, {"0.00", "1.00"}, {"0.00"})
            assert call("wallets/me", users[index])["balance"] in expected[index]

        writes = [row for row in pool.map(mixed, range(96)) if row is not None]
        assert len(writes) == 16 and sum(not row["already_processed"] for row in writes) == 1
        assert call("wallets/me", users[1])["balance"] == "1.00"
        assert call("wallets/me/transactions", users[1])["total"] == 1
        print("Mixed sync: 16 concurrent retries, 80 reads, 1 credit")
        print(f"Sync stress: 48 writes, 384 reads, 16 workers, 3 accounts; "
              f"read p95={elapsed[364]:.1f}ms max={elapsed[-1]:.1f}ms; no duplicate or cross-account data")


if __name__ == "__main__":
    main()
