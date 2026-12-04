"""
Fertilizer Management API - Pure Python (no external deps)
Uses http.server + sqlite3 + json + hashlib + hmac
"""
import json
import sqlite3
import hashlib
import hmac
import os
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "fertilizer.db")
SECRET_KEY = "your-super-secret-key-change-in-production-min-32-chars"
TOKEN_EXPIRE_DAYS = 7


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    return hmac.compare_digest(hash_password(password), hashed)


def create_token(username: str) -> str:
    payload = json.dumps({"sub": username, "exp": (datetime.utcnow() + timedelta(days=TOKEN_EXPIRE_DAYS)).isoformat()})
    encoded = __import__("base64").urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    sig = hmac.new(SECRET_KEY.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def decode_token(token: str):
    try:
        encoded, sig = token.split(".")
        expected = hmac.new(SECRET_KEY.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padding = 4 - len(encoded) % 4
        if padding != 4:
            encoded += "=" * padding
        payload = json.loads(__import__("base64").urlsafe_b64decode(encoded))
        exp = datetime.fromisoformat(payload["exp"])
        if datetime.utcnow() > exp:
            return None
        return payload.get("sub")
    except Exception:
        return None


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            hashed_password TEXT NOT NULL,
            full_name TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS fertilizers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            code TEXT UNIQUE,
            description TEXT,
            unit TEXT DEFAULT 'kg',
            price_import REAL DEFAULT 0,
            price_export REAL DEFAULT 0,
            quantity_in_stock REAL DEFAULT 0,
            min_stock_alert REAL DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fertilizer_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('import','export')),
            quantity REAL NOT NULL,
            unit_price REAL NOT NULL,
            total_amount REAL NOT NULL,
            supplier_name TEXT,
            customer_name TEXT,
            customer_id_card TEXT,
            customer_address TEXT,
            customer_phone TEXT,
            note TEXT,
            transaction_date TEXT DEFAULT (datetime('now')),
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (fertilizer_id) REFERENCES fertilizers(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    """)
    # Migrate: add supplier_name / customer_name columns if missing
    try:
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(transactions)").fetchall()]
        if "supplier_name" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN supplier_name TEXT")
        if "customer_name" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN customer_name TEXT")
        if "customer_id_card" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN customer_id_card TEXT")
        if "customer_address" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN customer_address TEXT")
        if "customer_phone" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN customer_phone TEXT")
    except Exception:
        pass
    conn.commit()
    conn.close()


class APIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress logs

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        if "application/x-www-form-urlencoded" in ctype:
            from urllib.parse import parse_qs
            parsed = parse_qs(raw.decode("utf-8"))
            return {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def _get_user(self):
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        username = decode_token(auth[7:])
        if not username:
            return None
        conn = get_db()
        row = conn.execute("SELECT * FROM users WHERE username=? AND is_active=1", (username,)).fetchone()
        conn.close()
        return row

    def _require_auth(self):
        user = self._get_user()
        if not user:
            self._send_json({"detail": "Not authenticated"}, 401)
            return None
        return user

    def do_OPTIONS(self):
        self._send_json({}, 200)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/" or path == "/health":
            return self._send_json({"status": "ok", "app": "Fertilizer Management API"})

        if path == "/api/auth/me":
            user = self._require_auth()
            if not user:
                return
            return self._send_json(dict(user))

        if path == "/api/fertilizers":
            user = self._require_auth()
            if not user:
                return
            conn = get_db()
            query = "SELECT * FROM fertilizers"
            params = []
            if qs.get("search"):
                query += " WHERE name LIKE ? OR code LIKE ?"
                s = f"%{qs['search'][0]}%"
                params = [s, s]
            if qs.get("low_stock_only") and qs["low_stock_only"][0] == "true":
                query += " AND quantity_in_stock <= min_stock_alert" if params else " WHERE quantity_in_stock <= min_stock_alert"
            query += " ORDER BY created_at DESC"
            skip = int(qs.get("skip", [0])[0])
            limit = int(qs.get("limit", [100])[0])
            query += f" LIMIT {limit} OFFSET {skip}"
            rows = conn.execute(query, params).fetchall()
            conn.close()
            return self._send_json([dict(r) for r in rows])

        if path == "/api/fertilizers/dashboard":
            user = self._require_auth()
            if not user:
                return
            conn = get_db()
            total = conn.execute("SELECT COUNT(*) as c FROM fertilizers").fetchone()["c"]
            low = conn.execute("SELECT COUNT(*) as c FROM fertilizers WHERE quantity_in_stock <= min_stock_alert").fetchone()["c"]
            month_start = datetime.now().replace(day=1).strftime("%Y-%m-%d 00:00:00")
            imp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE type='import' AND transaction_date >= ?", (month_start,)).fetchone()["s"]
            exp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE type='export' AND transaction_date >= ?", (month_start,)).fetchone()["s"]
            val = conn.execute("SELECT COALESCE(SUM(quantity_in_stock * price_import),0) as v FROM fertilizers").fetchone()["v"]
            conn.close()
            return self._send_json({
                "total_fertilizers": total, "low_stock_count": low,
                "total_import_this_month": imp, "total_export_this_month": exp,
                "total_stock_value": val
            })

        if path == "/api/fertilizers/stock-report":
            user = self._require_auth()
            if not user:
                return
            conn = get_db()
            rows = conn.execute("SELECT * FROM fertilizers").fetchall()
            reports = []
            for f in rows:
                imp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE fertilizer_id=? AND type='import'", (f["id"],)).fetchone()["s"]
                exp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE fertilizer_id=? AND type='export'", (f["id"],)).fetchone()["s"]
                reports.append({
                    "fertilizer_id": f["id"], "fertilizer_name": f["name"], "fertilizer_code": f["code"],
                    "unit": f["unit"], "current_stock": f["quantity_in_stock"], "min_stock_alert": f["min_stock_alert"],
                    "total_imported": imp, "total_exported": exp,
                    "stock_value": f["quantity_in_stock"] * f["price_import"],
                    "is_low_stock": f["quantity_in_stock"] <= f["min_stock_alert"]
                })
            conn.close()
            return self._send_json(reports)

        # /api/fertilizers/{id}
        m = re.match(r"^/api/fertilizers/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            fid = int(m.group(1))
            conn = get_db()
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (fid,)).fetchone()
            if not f:
                conn.close()
                return self._send_json({"detail": "Fertilizer not found"}, 404)
            imp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE fertilizer_id=? AND type='import'", (fid,)).fetchone()["s"]
            exp = conn.execute("SELECT COALESCE(SUM(quantity),0) as s FROM transactions WHERE fertilizer_id=? AND type='export'", (fid,)).fetchone()["s"]
            conn.close()
            d = dict(f)
            d["total_imported"] = imp
            d["total_exported"] = exp
            d["stock_value"] = f["quantity_in_stock"] * f["price_import"]
            return self._send_json(d)

        if path == "/api/transactions":
            user = self._require_auth()
            if not user:
                return
            conn = get_db()
            query = "SELECT t.*, f.name as fertilizer_name, f.code as fertilizer_code, f.unit, u.full_name as user_name, u.username FROM transactions t JOIN fertilizers f ON t.fertilizer_id=f.id JOIN users u ON t.user_id=u.id"
            conditions = []
            params = []
            if qs.get("fertilizer_id"):
                conditions.append("t.fertilizer_id=?")
                params.append(int(qs["fertilizer_id"][0]))
            if qs.get("type"):
                conditions.append("t.type=?")
                params.append(qs["type"][0])
            if qs.get("start_date"):
                conditions.append("t.transaction_date >= ?")
                params.append(qs["start_date"][0])
            if qs.get("end_date"):
                conditions.append("t.transaction_date <= ?")
                params.append(qs["end_date"][0])
            if qs.get("search"):
                kw = f"%{qs['search'][0]}%"
                conditions.append("(t.customer_name LIKE ? OR t.supplier_name LIKE ? OR t.customer_phone LIKE ? OR t.customer_id_card LIKE ?)")
                params.extend([kw, kw, kw, kw])
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY t.transaction_date DESC"
            skip = int(qs.get("skip", [0])[0])
            limit = int(qs.get("limit", [100])[0])
            query += f" LIMIT {limit} OFFSET {skip}"
            rows = conn.execute(query, params).fetchall()
            conn.close()
            result = []
            for r in rows:
                d = dict(r)
                if d.get("user_name") is None:
                    d["user_name"] = d.get("username")
                result.append(d)
            return self._send_json(result)

        if path == "/api/transactions/summary":
            user = self._require_auth()
            if not user:
                return
            conn = get_db()
            conditions = []
            params = []
            if qs.get("fertilizer_id"):
                conditions.append("fertilizer_id=?")
                params.append(int(qs["fertilizer_id"][0]))
            if qs.get("start_date"):
                conditions.append("transaction_date >= ?")
                params.append(qs["start_date"][0])
            if qs.get("end_date"):
                conditions.append("transaction_date <= ?")
                params.append(qs["end_date"][0])
            where = " WHERE " + " AND ".join(conditions) if conditions else ""
            imp = conn.execute(f"SELECT COALESCE(SUM(quantity),0) as q, COALESCE(SUM(total_amount),0) as a FROM transactions{where} AND type='import'", params).fetchone()
            exp = conn.execute(f"SELECT COALESCE(SUM(quantity),0) as q, COALESCE(SUM(total_amount),0) as a FROM transactions{where} AND type='export'", params).fetchone()
            conn.close()
            return self._send_json({
                "import": {"quantity": imp["q"], "amount": imp["a"]},
                "export": {"quantity": exp["q"], "amount": exp["a"]}
            })

        m = re.match(r"^/api/transactions/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            tid = int(m.group(1))
            conn = get_db()
            r = conn.execute("SELECT t.*, f.name as fertilizer_name, f.code as fertilizer_code, f.unit, u.full_name as user_name, u.username FROM transactions t JOIN fertilizers f ON t.fertilizer_id=f.id JOIN users u ON t.user_id=u.id WHERE t.id=?", (tid,)).fetchone()
            conn.close()
            if not r:
                return self._send_json({"detail": "Transaction not found"}, 404)
            d = dict(r)
            if d.get("user_name") is None:
                d["user_name"] = d.get("username")
            return self._send_json(d)

        return self._send_json({"detail": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/register":
            data = self._read_body()
            username = data.get("username", "").strip()
            email = data.get("email", "").strip()
            password = data.get("password", "")
            full_name = data.get("full_name")
            if not username or not email or not password:
                return self._send_json({"detail": "Missing required fields"}, 400)
            conn = get_db()
            if conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
                conn.close()
                return self._send_json({"detail": "Username already registered"}, 400)
            if conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
                conn.close()
                return self._send_json({"detail": "Email already registered"}, 400)
            cur = conn.execute("INSERT INTO users (username, email, hashed_password, full_name) VALUES (?,?,?,?)",
                               (username, email, hash_password(password), full_name))
            conn.commit()
            uid = cur.lastrowid
            row = conn.execute("SELECT id, username, email, full_name, is_active, created_at FROM users WHERE id=?", (uid,)).fetchone()
            conn.close()
            return self._send_json(dict(row), 201)

        if path == "/api/auth/login":
            data = self._read_body()
            username = data.get("username", "")
            password = data.get("password", "")
            conn = get_db()
            user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            conn.close()
            if not user or not verify_password(password, user["hashed_password"]):
                return self._send_json({"detail": "Incorrect username or password"}, 401)
            token = create_token(username)
            return self._send_json({"access_token": token, "token_type": "bearer"})

        if path == "/api/fertilizers":
            user = self._require_auth()
            if not user:
                return
            data = self._read_body()
            code = data.get("code")
            if code:
                conn = get_db()
                if conn.execute("SELECT id FROM fertilizers WHERE code=?", (code,)).fetchone():
                    conn.close()
                    return self._send_json({"detail": "Fertilizer code already exists"}, 400)
                conn.close()
            conn = get_db()
            cur = conn.execute("INSERT INTO fertilizers (name, code, description, unit, price_import, price_export, min_stock_alert) VALUES (?,?,?,?,?,?,?)",
                               (data.get("name"), code, data.get("description"), data.get("unit", "kg"),
                                data.get("price_import", 0), data.get("price_export", 0), data.get("min_stock_alert", 0)))
            conn.commit()
            row = conn.execute("SELECT * FROM fertilizers WHERE id=?", (cur.lastrowid,)).fetchone()
            conn.close()
            return self._send_json(dict(row), 201)

        if path == "/api/transactions":
            user = self._require_auth()
            if not user:
                return
            data = self._read_body()
            fid = data.get("fertilizer_id")
            ttype = data.get("type")
            qty = data.get("quantity", 0)
            price = data.get("unit_price", 0)
            conn = get_db()
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (fid,)).fetchone()
            if not f:
                conn.close()
                return self._send_json({"detail": "Fertilizer not found"}, 404)
            if ttype == "export" and f["quantity_in_stock"] < qty:
                conn.close()
                return self._send_json({"detail": f"Insufficient stock. Available: {f['quantity_in_stock']} {f['unit']}"}, 400)
            total = qty * price
            cur = conn.execute("INSERT INTO transactions (fertilizer_id, user_id, type, quantity, unit_price, total_amount, supplier_name, customer_name, customer_id_card, customer_address, customer_phone, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                               (fid, user["id"], ttype, qty, price, total, data.get("supplier_name"), data.get("customer_name"), data.get("customer_id_card"), data.get("customer_address"), data.get("customer_phone"), data.get("note")))
            if ttype == "import":
                conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock + ? WHERE id=?", (qty, fid))
            else:
                conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock - ? WHERE id=?", (qty, fid))
            conn.commit()
            row = conn.execute("SELECT t.*, f.name as fertilizer_name, f.code as fertilizer_code, f.unit, u.full_name as user_name, u.username FROM transactions t JOIN fertilizers f ON t.fertilizer_id=f.id JOIN users u ON t.user_id=u.id WHERE t.id=?", (cur.lastrowid,)).fetchone()
            conn.close()
            d = dict(row)
            if d.get("user_name") is None:
                d["user_name"] = d.get("username")
            return self._send_json(d, 201)

        return self._send_json({"detail": "Not found"}, 404)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/me":
            user = self._require_auth()
            if not user:
                return
            data = self._read_body()
            conn = get_db()
            for field in ["email", "full_name"]:
                if field in data:
                    conn.execute(f"UPDATE users SET {field}=? WHERE id=?", (data[field], user["id"]))
            conn.commit()
            row = conn.execute("SELECT id, username, email, full_name, is_active, created_at FROM users WHERE id=?", (user["id"],)).fetchone()
            conn.close()
            return self._send_json(dict(row))

        m = re.match(r"^/api/fertilizers/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            fid = int(m.group(1))
            data = self._read_body()
            conn = get_db()
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (fid,)).fetchone()
            if not f:
                conn.close()
                return self._send_json({"detail": "Fertilizer not found"}, 404)
            fields = []
            params = []
            for k in ["name", "code", "description", "unit", "price_import", "price_export", "min_stock_alert"]:
                if k in data:
                    fields.append(f"{k}=?")
                    params.append(data[k])
            if fields:
                params.append(fid)
                conn.execute(f"UPDATE fertilizers SET {','.join(fields)}, updated_at=datetime('now') WHERE id=?", params)
                conn.commit()
            row = conn.execute("SELECT * FROM fertilizers WHERE id=?", (fid,)).fetchone()
            conn.close()
            return self._send_json(dict(row))

        m = re.match(r"^/api/transactions/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            tid = int(m.group(1))
            data = self._read_body()
            conn = get_db()
            t = conn.execute("SELECT * FROM transactions WHERE id=?", (tid,)).fetchone()
            if not t:
                conn.close()
                return self._send_json({"detail": "Transaction not found"}, 404)
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (t["fertilizer_id"],)).fetchone()
            if "quantity" in data and data["quantity"] != t["quantity"]:
                diff = data["quantity"] - t["quantity"]
                if t["type"] == "export":
                    if f["quantity_in_stock"] < diff:
                        conn.close()
                        return self._send_json({"detail": "Insufficient stock for this change"}, 400)
                    conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock - ? WHERE id=?", (diff, f["id"]))
                else:
                    conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock + ? WHERE id=?", (diff, f["id"]))
            qty = data.get("quantity", t["quantity"])
            price = data.get("unit_price", t["unit_price"])
            total = qty * price
            note = data.get("note", t["note"])
            supplier = data.get("supplier_name", t["supplier_name"] if "supplier_name" in t.keys() else None)
            customer = data.get("customer_name", t["customer_name"] if "customer_name" in t.keys() else None)
            id_card = data.get("customer_id_card", t["customer_id_card"] if "customer_id_card" in t.keys() else None)
            address = data.get("customer_address", t["customer_address"] if "customer_address" in t.keys() else None)
            phone = data.get("customer_phone", t["customer_phone"] if "customer_phone" in t.keys() else None)
            conn.execute("UPDATE transactions SET quantity=?, unit_price=?, total_amount=?, supplier_name=?, customer_name=?, customer_id_card=?, customer_address=?, customer_phone=?, note=? WHERE id=?", (qty, price, total, supplier, customer, id_card, address, phone, note, tid))
            conn.commit()
            row = conn.execute("SELECT t.*, f.name as fertilizer_name, f.code as fertilizer_code, f.unit, u.full_name as user_name, u.username FROM transactions t JOIN fertilizers f ON t.fertilizer_id=f.id JOIN users u ON t.user_id=u.id WHERE t.id=?", (tid,)).fetchone()
            conn.close()
            d = dict(row)
            if d.get("user_name") is None:
                d["user_name"] = d.get("username")
            return self._send_json(d)

        return self._send_json({"detail": "Not found"}, 404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        m = re.match(r"^/api/fertilizers/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            fid = int(m.group(1))
            conn = get_db()
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (fid,)).fetchone()
            if not f:
                conn.close()
                return self._send_json({"detail": "Fertilizer not found"}, 404)
            if conn.execute("SELECT id FROM transactions WHERE fertilizer_id=?", (fid,)).fetchone():
                conn.close()
                return self._send_json({"detail": "Cannot delete fertilizer with existing transactions"}, 400)
            conn.execute("DELETE FROM fertilizers WHERE id=?", (fid,))
            conn.commit()
            conn.close()
            return self._send_json({"message": "Fertilizer deleted successfully"})

        m = re.match(r"^/api/transactions/(\d+)$", path)
        if m:
            user = self._require_auth()
            if not user:
                return
            tid = int(m.group(1))
            conn = get_db()
            t = conn.execute("SELECT * FROM transactions WHERE id=?", (tid,)).fetchone()
            if not t:
                conn.close()
                return self._send_json({"detail": "Transaction not found"}, 404)
            f = conn.execute("SELECT * FROM fertilizers WHERE id=?", (t["fertilizer_id"],)).fetchone()
            if t["type"] == "import":
                if f["quantity_in_stock"] < t["quantity"]:
                    conn.close()
                    return self._send_json({"detail": "Cannot delete: would result in negative stock"}, 400)
                conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock - ? WHERE id=?", (t["quantity"], f["id"]))
            else:
                conn.execute("UPDATE fertilizers SET quantity_in_stock = quantity_in_stock + ? WHERE id=?", (t["quantity"], f["id"]))
            conn.execute("DELETE FROM transactions WHERE id=?", (tid,))
            conn.commit()
            conn.close()
            return self._send_json({"message": "Transaction deleted successfully"})

        return self._send_json({"detail": "Not found"}, 404)


def run():
    init_db()
    port = int(os.environ.get("PORT", "8000"))
    server = HTTPServer(("0.0.0.0", port), APIHandler)
    print(f"Fertilizer Management API running on http://0.0.0.0:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()