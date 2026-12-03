"""Generate a realistic sample SQLite database for demos and screenshots.

The database is ordinary SQLite with foreign keys, indexes and a few hundred rows.
It is clearly labelled as sample data in the UI; NEXUS never presents it as a
user's own dataset.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE customers (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    country     TEXT NOT NULL,
    segment     TEXT NOT NULL,
    signup_date TEXT NOT NULL
);

CREATE TABLE products (
    id          INTEGER PRIMARY KEY,
    sku         TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,
    unit_price  REAL NOT NULL,
    stock       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date  TEXT NOT NULL,
    status      TEXT NOT NULL,
    channel     TEXT NOT NULL,
    total       REAL NOT NULL
);

CREATE TABLE order_items (
    id         INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL,
    unit_price REAL NOT NULL
);

CREATE TABLE employees (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    role      TEXT NOT NULL,
    hired_on  TEXT NOT NULL,
    salary    REAL NOT NULL
);

CREATE INDEX idx_orders_customer ON orders (customer_id);
CREATE INDEX idx_orders_date ON orders (order_date);
CREATE INDEX idx_items_order ON order_items (order_id);
CREATE INDEX idx_products_category ON products (category);
"""

FIRST = ["Ada", "Grace", "Alan", "Barbara", "Edsger", "Margaret", "Linus", "Katherine", "Dennis", "Radia",
         "Ken", "Frances", "Tim", "Anita", "Guido", "Sophie", "Yann", "Mei", "Omar", "Lena"]
LAST = ["Lovelace", "Hopper", "Turing", "Liskov", "Dijkstra", "Hamilton", "Torvalds", "Johnson", "Ritchie",
        "Perlman", "Thompson", "Allen", "Berners-Lee", "Borg", "van Rossum", "Wilson", "LeCun", "Chen",
        "Haddad", "Novak"]
COUNTRIES = ["United Kingdom", "Germany", "Netherlands", "France", "Spain", "Poland", "Sweden", "Ireland"]
SEGMENTS = ["enterprise", "mid-market", "small business", "individual"]
CHANNELS = ["web", "mobile", "partner", "phone"]
STATUSES = ["completed", "completed", "completed", "pending", "refunded", "cancelled"]
CATEGORIES = {
    "Hardware": [("Rack server 2U", 2450.0), ("NVMe drive 2TB", 189.0), ("Network switch 24p", 420.0),
                 ("UPS 1500VA", 260.0), ("KVM console", 340.0)],
    "Software": [("Monitoring licence", 890.0), ("Backup suite", 640.0), ("Analytics add-on", 320.0),
                 ("Support plan", 1200.0)],
    "Services": [("Onsite installation", 780.0), ("Migration workshop", 1500.0),
                 ("Performance audit", 2100.0), ("Training day", 950.0)],
    "Accessories": [("Cable kit", 45.0), ("Rack rails", 89.0), ("Label printer", 210.0), ("Tool kit", 65.0)],
}
ROLES = ["Support engineer", "Solutions architect", "Account manager", "Data analyst", "QA engineer"]


def create_sample_database(path: Path | str, *, overwrite: bool = False) -> Path:
    """Create (or return) the sample database at ``path``."""

    target = Path(path)
    if target.exists() and not overwrite:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    rng = random.Random(20260101)
    connection = sqlite3.connect(str(target))
    try:
        connection.executescript(SCHEMA)
        customers = []
        for index in range(1, 241):
            first = rng.choice(FIRST)
            last = rng.choice(LAST)
            name = f"{first} {last}"
            email = f"{first.lower()}.{last.lower()}{index}@example.com"
            country = rng.choice(COUNTRIES)
            segment = rng.choices(SEGMENTS, weights=[2, 3, 4, 3], k=1)[0]
            signup = date(2022, 1, 1) + timedelta(days=rng.randint(0, 1200))
            customers.append((index, name, email, country, segment, signup.isoformat()))
        connection.executemany(
            "INSERT INTO customers (id, name, email, country, segment, signup_date) VALUES (?,?,?,?,?,?)",
            customers,
        )

        products = []
        product_id = 1
        for category, items in CATEGORIES.items():
            for item_name, price in items:
                sku = f"{category[:3].upper()}-{product_id:04d}"
                products.append((product_id, sku, item_name, category, round(price, 2), rng.randint(0, 400)))
                product_id += 1
        connection.executemany(
            "INSERT INTO products (id, sku, name, category, unit_price, stock) VALUES (?,?,?,?,?,?)",
            products,
        )

        orders = []
        items_rows = []
        item_id = 1
        price_by_product = {row[0]: row[4] for row in products}
        for order_id in range(1, 901):
            customer_id = rng.randint(1, len(customers))
            order_date = date(2024, 1, 1) + timedelta(days=rng.randint(0, 700))
            status = rng.choice(STATUSES)
            channel = rng.choices(CHANNELS, weights=[5, 3, 2, 1], k=1)[0]
            total = 0.0
            for _ in range(rng.randint(1, 4)):
                product_id = rng.randint(1, len(products))
                quantity = rng.randint(1, 5)
                unit_price = price_by_product[product_id]
                total += quantity * unit_price
                items_rows.append((item_id, order_id, product_id, quantity, unit_price))
                item_id += 1
            orders.append((order_id, customer_id, order_date.isoformat(), status, channel, round(total, 2)))
        connection.executemany(
            "INSERT INTO orders (id, customer_id, order_date, status, channel, total) VALUES (?,?,?,?,?,?)",
            orders,
        )
        connection.executemany(
            "INSERT INTO order_items (id, order_id, product_id, quantity, unit_price) VALUES (?,?,?,?,?)",
            items_rows,
        )

        employees = []
        for index, role in enumerate(ROLES, start=1):
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            hired = date(2019, 1, 1) + timedelta(days=rng.randint(0, 2000))
            employees.append((index, name, role, hired.isoformat(), round(rng.uniform(38_000, 92_000), 2)))
        connection.executemany(
            "INSERT INTO employees (id, name, role, hired_on, salary) VALUES (?,?,?,?,?)", employees
        )
        connection.commit()
        connection.execute("ANALYZE")
        connection.commit()
    finally:
        connection.close()
    return target


def sample_queries() -> list[tuple[str, str]]:
    """Curated example queries shown in the query studio."""

    return [
        (
            "Revenue by channel",
            "SELECT channel,\n       COUNT(*) AS orders,\n       ROUND(SUM(total), 2) AS revenue\n"
            "FROM orders\nWHERE status = 'completed'\nGROUP BY channel\nORDER BY revenue DESC;",
        ),
        (
            "Top customers by spend",
            "SELECT c.name,\n       c.country,\n       ROUND(SUM(o.total), 2) AS lifetime_value,\n"
            "       COUNT(o.id) AS orders\nFROM customers AS c\nJOIN orders AS o ON o.customer_id = c.id\n"
            "WHERE o.status = 'completed'\nGROUP BY c.id\nORDER BY lifetime_value DESC\nLIMIT 15;",
        ),
        (
            "Monthly order trend",
            "SELECT substr(order_date, 1, 7) AS month,\n       COUNT(*) AS orders,\n"
            "       ROUND(SUM(total), 2) AS revenue\nFROM orders\nGROUP BY month\nORDER BY month;",
        ),
        (
            "Low stock products",
            "SELECT name, category, stock, unit_price\nFROM products\nWHERE stock < 25\n"
            "ORDER BY stock ASC;",
        ),
        (
            "Category performance",
            "SELECT p.category,\n       SUM(i.quantity) AS units_sold,\n"
            "       ROUND(SUM(i.quantity * i.unit_price), 2) AS gross\n"
            "FROM order_items AS i\nJOIN products AS p ON p.id = i.product_id\n"
            "GROUP BY p.category\nORDER BY gross DESC;",
        ),
    ]
