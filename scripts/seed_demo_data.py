import hashlib
import json
import sqlite3
from pathlib import Path

DB_PATH = Path("instance/customer_orders.db")


def hash_password(password: str, salt: str = "demo-salt-change-later") -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def seed(db_path: Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")

    try:
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO departments (name, code, is_active) VALUES (?, ?, ?)",
                [
                    ("Management", "MANAGEMENT", 1),
                    ("Packaging", "PACKAGING", 1),
                    ("Operations", "OPERATIONS", 1),
                ],
            )
            conn.executemany(
                "INSERT OR IGNORE INTO roles (name) VALUES (?)",
                [("EMPLOYEE",), ("LEAD",), ("ADMIN",)],
            )
            conn.executemany(
                """
                INSERT OR IGNORE INTO users (full_name, email, password_hash, is_active)
                VALUES (?, ?, ?, ?)
                """,
                [
                    ("Demo Employee", "demo.employee@example.test", hash_password("DemoPass123!"), 1),
                    ("Demo Management Lead", "demo.mgmt@example.test", hash_password("DemoPass123!"), 1),
                    ("Demo Packaging Lead", "demo.packaging@example.test", hash_password("DemoPass123!"), 1),
                    ("Demo Administrator", "demo.admin@example.test", hash_password("DemoPass123!"), 1),
                ],
            )

            dept_ids = dict(conn.execute("SELECT code, id FROM departments").fetchall())
            role_ids = dict(conn.execute("SELECT name, id FROM roles").fetchall())
            user_ids = dict(conn.execute("SELECT email, id FROM users").fetchall())

            existing_assignments = set(
                conn.execute(
                    """
                    SELECT user_id, role_id, COALESCE(department_id, -1), COALESCE(approval_scope, '')
                    FROM user_role_assignments
                    """
                ).fetchall()
            )
            desired_assignments = [
                (user_ids["demo.employee@example.test"], role_ids["EMPLOYEE"], dept_ids["OPERATIONS"], None, 1),
                (user_ids["demo.mgmt@example.test"], role_ids["LEAD"], dept_ids["MANAGEMENT"], "FIRST_APPROVAL", 1),
                (user_ids["demo.packaging@example.test"], role_ids["LEAD"], dept_ids["PACKAGING"], "PACKAGING_APPROVAL", 1),
                (user_ids["demo.admin@example.test"], role_ids["ADMIN"], None, None, 1),
            ]
            new_assignments = [
                row
                for row in desired_assignments
                if (row[0], row[1], row[2] if row[2] is not None else -1, row[3] or "")
                not in existing_assignments
            ]
            if new_assignments:
                conn.executemany(
                    """
                    INSERT INTO user_role_assignments
                        (user_id, role_id, department_id, approval_scope, is_active)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    new_assignments,
                )

            conn.executemany(
                """
                INSERT OR IGNORE INTO customers
                    (customer_code, name, contact_email, contact_phone, address, is_active)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    ("CUST-DEMO-01", "Example Wholesale Company", "orders@wholesale.example.test", "+92-300-0000001", "Demo Industrial Area", 1),
                    ("CUST-DEMO-02", "Sample Textile Mills", "procurement@textile.example.test", "+92-300-0000002", "Demo Plot 14", 1),
                ],
            )
            conn.executemany(
                """
                INSERT OR IGNORE INTO products
                    (product_code, name, description, unit_of_measure, default_unit_price, currency, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("PRD-A", "Product A", "Placeholder demo item A", "kg", 120.00, "USD", 1),
                    ("PRD-B", "Product B", "Placeholder demo item B", "drum", 450.00, "USD", 1),
                    ("PRD-C", "Product C", "Placeholder demo item C", "units", 25.00, "USD", 1),
                ],
            )

            cust_id = conn.execute(
                "SELECT id FROM customers WHERE customer_code = ?", ("CUST-DEMO-01",)
            ).fetchone()[0]
            emp_id = user_ids["demo.employee@example.test"]

            conn.execute(
                """
                INSERT OR IGNORE INTO orders
                    (order_number, customer_id, created_by_user_id, status, customer_reference, notes, currency, subtotal, total_amount, version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "ORD-DEMO-0001",
                    cust_id,
                    emp_id,
                    "DRAFT",
                    "REF-DEMO-101",
                    "Seeded dummy order for local development",
                    "USD",
                    49000.00,
                    49000.00,
                    1,
                ),
            )

            order_row = conn.execute(
                "SELECT id FROM orders WHERE order_number = ?", ("ORD-DEMO-0001",)
            ).fetchone()
            if order_row:
                order_id = order_row[0]
                existing_items = conn.execute(
                    "SELECT COUNT(*) FROM order_items WHERE order_id = ?", (order_id,)
                ).fetchone()[0]
                if existing_items == 0:
                    prod_rows = {
                        r[0]: r
                        for r in conn.execute(
                            "SELECT product_code, id, name, description, unit_of_measure, default_unit_price FROM products"
                        ).fetchall()
                    }
                    conn.executemany(
                        """
                        INSERT INTO order_items
                            (order_id, product_id, product_code_snapshot, product_name_snapshot,
                             description_snapshot, quantity, unit_of_measure_snapshot,
                             unit_price_snapshot, line_total)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (order_id, prod_rows["PRD-A"][1], "PRD-A", prod_rows["PRD-A"][2], prod_rows["PRD-A"][3], 200, "kg", 120.00, 24000.00),
                            (order_id, prod_rows["PRD-B"][1], "PRD-B", prod_rows["PRD-B"][2], prod_rows["PRD-B"][3], 50, "drum", 450.00, 22500.00),
                            (order_id, prod_rows["PRD-C"][1], "PRD-C", prod_rows["PRD-C"][2], prod_rows["PRD-C"][3], 100, "units", 25.00, 2500.00),
                        ],
                    )

            existing_audit = conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE action = 'SEED_DEMO_DATA'"
            ).fetchone()[0]
            if existing_audit == 0:
                conn.execute(
                    """
                    INSERT INTO audit_logs
                        (actor_user_id, action, entity_type, entity_id, after_json, channel)
                    VALUES (?, 'SEED_DEMO_DATA', 'database', 'instance/customer_orders.db', ?, 'CLI')
                    """,
                    (emp_id, json.dumps({"order_number": "ORD-DEMO-0001", "status": "DRAFT"})),
                )
        print("Seeded SQLite database successfully.")
    finally:
        conn.close()


if __name__ == "__main__":
    seed()