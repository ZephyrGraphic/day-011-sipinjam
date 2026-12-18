#!/usr/bin/env python3
"""SIPINJAM — Perpustakaan & Sirkulasi. Python 3.12 stdlib + SQLite."""
import csv, hashlib, hmac, io, json, os, re, secrets, sqlite3
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SIPINJAM_DB", BASE / "sipinjam.db"))
SESSIONS = {}
STAFF = {"admin", "pustakawan"}
# Kebijakan sirkulasi: tipe anggota -> (lama pinjam hari, maks buku bersamaan)
LOAN_POLICY = {"MAHASISWA": (7, 3), "DOSEN": (14, 5), "UMUM": (7, 2)}
FINE_PER_DAY = 1000          # rupiah per hari terlambat
FINE_CAP = 50000             # denda keterlambatan maksimum per pinjaman
LOST_FINE = 150000           # denda penggantian buku hilang
MAX_RENEW = 1
HOLD_DAYS = 3                # masa tahan eksemplar untuk reservasi SIAP

def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"

def verify_password(pw, stored):
    try:
        salt, _ = stored.split("$", 1)
        return hmac.compare_digest(hash_password(pw, salt), stored)
    except Exception:
        return False

def connect(db_path=None):
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db(db_path=None):
    conn = connect(db_path)
    conn.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
    conn.commit(); return conn

def audit(conn, user_id, action, entity, entity_id=None, detail=""):
    conn.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
                 (user_id, action, entity, entity_id, detail))

def _day(value=None):
    if value is None: return date.today()
    if isinstance(value, datetime): return value.date()
    if isinstance(value, date): return value
    return date.fromisoformat(str(value)[:10])

def _member(conn, member_id):
    r = conn.execute("SELECT id,code,full_name,member_type,email,phone,is_active"
                     " FROM members WHERE id=?", (int(member_id),)).fetchone()
    if not r: raise ValueError("Anggota tidak ditemukan")
    return r

def _copy(conn, copy_ref):
    if isinstance(copy_ref, str) and not copy_ref.isdigit():
        r = conn.execute("SELECT id,book_id,barcode,condition,status FROM copies"
                         " WHERE barcode=?", (copy_ref.strip().upper(),)).fetchone()
    else:
        r = conn.execute("SELECT id,book_id,barcode,condition,status FROM copies"
                         " WHERE id=?", (int(copy_ref),)).fetchone()
    if not r: raise ValueError("Eksemplar tidak ditemukan")
    return r

def _loan(conn, loan_id):
    r = conn.execute("SELECT id,code,member_id,copy_id,loan_date,due_date,return_date,"
                     "renew_count,fine_amount,fine_paid,status FROM loans WHERE id=?",
                     (int(loan_id),)).fetchone()
    if not r: raise ValueError("Pinjaman tidak ditemukan")
    return r

def create_category(conn, data, user_id=None):
    code = str(data.get("code", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    if not code or not name: raise ValueError("Kode dan nama kategori wajib diisi")
    if conn.execute("SELECT id FROM categories WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode kategori sudah dipakai")
    cur = conn.execute("INSERT INTO categories(code,name,description) VALUES(?,?,?)",
                       (code, name, str(data.get("description", ""))))
    audit(conn, user_id, "CREATE", "categories", cur.lastrowid, code); conn.commit()
    return cur.lastrowid

def create_book(conn, data, user_id=None):
    isbn = str(data.get("isbn", "")).strip()
    title = str(data.get("title", "")).strip()
    author = str(data.get("author", "")).strip()
    if not isbn or not title or not author:
        raise ValueError("ISBN, judul, dan pengarang wajib diisi")
    if conn.execute("SELECT id FROM books WHERE isbn=?", (isbn,)).fetchone():
        raise ValueError("ISBN sudah terdaftar")
    cat = conn.execute("SELECT id FROM categories WHERE id=? AND is_active=1",
                       (int(data["category_id"]),)).fetchone()
    if not cat: raise ValueError("Kategori tidak ditemukan / tidak aktif")
    year = data.get("pub_year")
    cur = conn.execute(
        "INSERT INTO books(isbn,title,author,publisher,pub_year,category_id,shelf,description)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (isbn, title, author, str(data.get("publisher", "")),
         int(year) if year else None, cat["id"], str(data.get("shelf", "")),
         str(data.get("description", ""))))
    audit(conn, user_id, "CREATE", "books", cur.lastrowid, title); conn.commit()
    return cur.lastrowid

def add_copy(conn, book_id, barcode, condition="BAIK", user_id=None):
    barcode = str(barcode).strip().upper()
    if not barcode: raise ValueError("Barcode eksemplar wajib diisi")
    if condition not in ("BAIK", "RUSAK_RINGAN", "RUSAK_BERAT"):
        raise ValueError("Kondisi eksemplar tidak valid")
    if not conn.execute("SELECT id FROM books WHERE id=?", (int(book_id),)).fetchone():
        raise ValueError("Buku tidak ditemukan")
    if conn.execute("SELECT id FROM copies WHERE barcode=?", (barcode,)).fetchone():
        raise ValueError("Barcode eksemplar sudah dipakai")
    status = "RUSAK" if condition == "RUSAK_BERAT" else "TERSEDIA"
    cur = conn.execute("INSERT INTO copies(book_id,barcode,condition,status) VALUES(?,?,?,?)",
                       (int(book_id), barcode, condition, status))
    audit(conn, user_id, "CREATE", "copies", cur.lastrowid, barcode); conn.commit()
    return cur.lastrowid

def create_member(conn, data, user_id=None):
    code = str(data.get("code", "")).strip().upper()
    name = str(data.get("full_name", "")).strip()
    mtype = str(data.get("member_type") or "UMUM").upper()
    if not code or not name: raise ValueError("Kode dan nama anggota wajib diisi")
    if mtype not in LOAN_POLICY: raise ValueError("Tipe anggota tidak valid")
    if conn.execute("SELECT id FROM members WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode anggota sudah dipakai")
    cur = conn.execute(
        "INSERT INTO members(code,full_name,member_type,email,phone) VALUES(?,?,?,?,?)",
        (code, name, mtype, str(data.get("email", "")), str(data.get("phone", ""))))
    audit(conn, user_id, "CREATE", "members", cur.lastrowid, code); conn.commit()
    return cur.lastrowid

def _promote_reservation(conn, book_id, copy_id, today):
    """Eksemplar bebas: tawarkan ke antrean reservasi tertua, atau jadikan TERSEDIA."""
    nxt = conn.execute(
        "SELECT id,member_id FROM reservations WHERE book_id=? AND status='MENUNGGU'"
        " ORDER BY created_at,id LIMIT 1", (book_id,)).fetchone()
    if nxt:
        conn.execute("UPDATE reservations SET status='SIAP',ready_at=?,expires_at=? WHERE id=?",
                     (today.isoformat(), (today + timedelta(days=HOLD_DAYS)).isoformat(),
                      nxt["id"]))
        conn.execute("UPDATE copies SET status='DITAHAN' WHERE id=?", (copy_id,))
        return nxt["id"]
    conn.execute("UPDATE copies SET status='TERSEDIA' WHERE id=?", (copy_id,))
    return None

def expire_reservations(conn, today=None):
    """Reservasi SIAP yang lewat masa tahan dibatalkan; eksemplar ke antrean berikut."""
    today = _day(today)
    rows = conn.execute(
        "SELECT r.id,r.book_id FROM reservations r WHERE r.status='SIAP' AND r.expires_at<?"
        " ORDER BY r.id LIMIT 100", (today.isoformat(),)).fetchall()
    for r in rows:
        conn.execute("UPDATE reservations SET status='BATAL' WHERE id=?", (r["id"],))
        held = conn.execute(
            "SELECT id FROM copies WHERE book_id=? AND status='DITAHAN' ORDER BY id LIMIT 1",
            (r["book_id"],)).fetchone()
        if held:
            _promote_reservation(conn, r["book_id"], held["id"], today)
    if rows: conn.commit()
    return len(rows)

def borrow(conn, member_id, copy_ref, actor=None, now=None, code=None):
    """Sirkulasi pinjam: hanya staf. Semua aturan dicek di server."""
    if actor and actor["role"] not in STAFF:
        raise ValueError("Peminjaman hanya dilayani pustakawan/admin di meja sirkulasi")
    today = _day(now)
    expire_reservations(conn, today)
    m = _member(conn, member_id)
    if not m["is_active"]: raise ValueError("Keanggotaan tidak aktif")
    c = _copy(conn, copy_ref)
    days, limit = LOAN_POLICY[m["member_type"]]
    active = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(due_date<?),0) overdue FROM loans"
        " WHERE member_id=? AND status='DIPINJAM'",
        (today.isoformat(), m["id"])).fetchone()
    if active["overdue"]:
        raise ValueError("Anggota masih punya pinjaman terlambat; kembalikan dulu")
    if active["n"] >= limit:
        raise ValueError(f"Batas pinjam {m['member_type']} adalah {limit} buku bersamaan")
    unpaid = conn.execute(
        "SELECT COALESCE(SUM(fine_amount-fine_paid),0) n FROM loans"
        " WHERE member_id=? AND fine_amount>fine_paid", (m["id"],)).fetchone()["n"]
    if unpaid > 0:
        raise ValueError(f"Anggota masih punya denda belum lunas Rp{unpaid:,}".replace(",", "."))
    reservation_id = None
    if c["status"] == "DITAHAN":
        r = conn.execute(
            "SELECT id FROM reservations WHERE book_id=? AND member_id=? AND status='SIAP'"
            " ORDER BY id LIMIT 1", (c["book_id"], m["id"])).fetchone()
        if not r:
            raise ValueError("Eksemplar sedang ditahan untuk anggota lain yang mereservasi")
        reservation_id = r["id"]
    elif c["status"] != "TERSEDIA":
        raise ValueError(f"Eksemplar berstatus {c['status']}, tidak bisa dipinjam")
    due = today + timedelta(days=days)
    code = str(code or "").strip().upper() or \
        "PJM-" + today.strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()
    if conn.execute("SELECT id FROM loans WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode pinjaman sudah dipakai")
    cur = conn.execute(
        "INSERT INTO loans(code,member_id,copy_id,loan_date,due_date) VALUES(?,?,?,?,?)",
        (code, m["id"], c["id"], today.isoformat(), due.isoformat()))
    conn.execute("UPDATE copies SET status='DIPINJAM' WHERE id=?", (c["id"],))
    if reservation_id:
        conn.execute("UPDATE reservations SET status='SELESAI' WHERE id=?", (reservation_id,))
    audit(conn, actor["id"] if actor else None, "BORROW", "loans", cur.lastrowid,
          f"{code} {m['code']} {c['barcode']}")
    conn.commit()
    return {"id": cur.lastrowid, "code": code, "due_date": due.isoformat()}

def return_loan(conn, loan_id, actor=None, now=None, condition=None):
    if actor and actor["role"] not in STAFF:
        raise ValueError("Pengembalian hanya dilayani pustakawan/admin")
    today = _day(now)
    loan = _loan(conn, loan_id)
    if loan["status"] != "DIPINJAM":
        raise ValueError(f"Pinjaman berstatus {loan['status']}, tidak bisa dikembalikan")
    late = max((today - _day(loan["due_date"])).days, 0)
    fine = min(late * FINE_PER_DAY, FINE_CAP)
    conn.execute("UPDATE loans SET status='KEMBALI',return_date=?,fine_amount=? WHERE id=?",
                 (today.isoformat(), fine, loan["id"]))
    c = _copy(conn, loan["copy_id"])
    if condition in ("BAIK", "RUSAK_RINGAN", "RUSAK_BERAT"):
        conn.execute("UPDATE copies SET condition=? WHERE id=?", (condition, c["id"]))
    if condition == "RUSAK_BERAT":
        conn.execute("UPDATE copies SET status='RUSAK' WHERE id=?", (c["id"],))
        promoted = None
    else:
        promoted = _promote_reservation(conn, c["book_id"], c["id"], today)
    audit(conn, actor["id"] if actor else None, "RETURN", "loans", loan["id"],
          f"terlambat {late} hari, denda Rp{fine}")
    conn.commit()
    return {"late_days": late, "fine_amount": fine, "reservation_ready": promoted}

def renew_loan(conn, loan_id, actor=None, now=None):
    today = _day(now)
    loan = _loan(conn, loan_id)
    if actor and actor["role"] == "anggota" and actor.get("member_id") != loan["member_id"]:
        raise ValueError("Anggota hanya bisa memperpanjang pinjamannya sendiri")
    if actor and actor["role"] == "viewer":
        raise ValueError("Viewer tidak bisa memperpanjang pinjaman")
    if loan["status"] != "DIPINJAM":
        raise ValueError("Hanya pinjaman aktif yang bisa diperpanjang")
    if loan["renew_count"] >= MAX_RENEW:
        raise ValueError(f"Pinjaman sudah diperpanjang {MAX_RENEW}x, tidak bisa lagi")
    if today > _day(loan["due_date"]):
        raise ValueError("Pinjaman sudah terlambat; kembalikan, tidak bisa diperpanjang")
    c = _copy(conn, loan["copy_id"])
    queue = conn.execute(
        "SELECT id FROM reservations WHERE book_id=? AND member_id<>?"
        " AND status IN ('MENUNGGU','SIAP') LIMIT 1",
        (c["book_id"], loan["member_id"])).fetchone()
    if queue:
        raise ValueError("Ada anggota lain mengantre reservasi buku ini; tidak bisa diperpanjang")
    m = _member(conn, loan["member_id"])
    days, _ = LOAN_POLICY[m["member_type"]]
    new_due = _day(loan["due_date"]) + timedelta(days=days)
    conn.execute("UPDATE loans SET due_date=?,renew_count=renew_count+1 WHERE id=?",
                 (new_due.isoformat(), loan["id"]))
    audit(conn, actor["id"] if actor else None, "RENEW", "loans", loan["id"],
          new_due.isoformat())
    conn.commit()
    return {"due_date": new_due.isoformat(), "renew_count": loan["renew_count"] + 1}

def pay_fine(conn, loan_id, amount, actor=None):
    if actor and actor["role"] not in STAFF:
        raise ValueError("Pembayaran denda hanya dilayani pustakawan/admin")
    loan = _loan(conn, loan_id)
    amount = int(amount)
    outstanding = loan["fine_amount"] - loan["fine_paid"]
    if outstanding <= 0: raise ValueError("Pinjaman ini tidak punya denda belum lunas")
    if amount <= 0: raise ValueError("Jumlah bayar harus lebih dari nol")
    if amount > outstanding:
        raise ValueError(f"Jumlah bayar melebihi sisa denda Rp{outstanding:,}".replace(",", "."))
    conn.execute("UPDATE loans SET fine_paid=fine_paid+? WHERE id=?", (amount, loan["id"]))
    audit(conn, actor["id"] if actor else None, "PAY_FINE", "loans", loan["id"], str(amount))
    conn.commit()
    return {"fine_paid": loan["fine_paid"] + amount, "outstanding": outstanding - amount}

def report_lost(conn, loan_id, actor=None, now=None):
    if actor and actor["role"] not in STAFF:
        raise ValueError("Laporan hilang hanya dicatat pustakawan/admin")
    loan = _loan(conn, loan_id)
    if loan["status"] != "DIPINJAM":
        raise ValueError("Hanya pinjaman aktif yang bisa dilaporkan hilang")
    conn.execute("UPDATE loans SET status='HILANG',return_date=?,fine_amount=? WHERE id=?",
                 (_day(now).isoformat(), LOST_FINE, loan["id"]))
    conn.execute("UPDATE copies SET status='HILANG' WHERE id=?", (loan["copy_id"],))
    audit(conn, actor["id"] if actor else None, "LOST", "loans", loan["id"], str(LOST_FINE))
    conn.commit()
    return {"fine_amount": LOST_FINE}

def create_reservation(conn, member_id, book_id, actor=None, now=None):
    today = _day(now)
    expire_reservations(conn, today)
    if actor and actor["role"] == "anggota" and actor.get("member_id") != int(member_id):
        raise ValueError("Anggota hanya bisa mereservasi untuk dirinya sendiri")
    if actor and actor["role"] == "viewer":
        raise ValueError("Viewer tidak bisa membuat reservasi")
    m = _member(conn, member_id)
    if not m["is_active"]: raise ValueError("Keanggotaan tidak aktif")
    book = conn.execute("SELECT id,title FROM books WHERE id=?", (int(book_id),)).fetchone()
    if not book: raise ValueError("Buku tidak ditemukan")
    available = conn.execute(
        "SELECT COUNT(*) n FROM copies WHERE book_id=? AND status='TERSEDIA'",
        (book["id"],)).fetchone()["n"]
    if available > 0:
        raise ValueError("Buku masih tersedia di rak; langsung pinjam, tidak perlu reservasi")
    if conn.execute(
            "SELECT id FROM reservations WHERE member_id=? AND book_id=?"
            " AND status IN ('MENUNGGU','SIAP')", (m["id"], book["id"])).fetchone():
        raise ValueError("Anggota sudah punya reservasi aktif untuk buku ini")
    if conn.execute(
            "SELECT l.id FROM loans l JOIN copies c ON c.id=l.copy_id"
            " WHERE l.member_id=? AND c.book_id=? AND l.status='DIPINJAM'",
            (m["id"], book["id"])).fetchone():
        raise ValueError("Anggota sedang meminjam buku ini")
    cur = conn.execute(
        "INSERT INTO reservations(member_id,book_id,created_at) VALUES(?,?,?)",
        (m["id"], book["id"], today.isoformat()))
    audit(conn, actor["id"] if actor else None, "RESERVE", "reservations",
          cur.lastrowid, book["title"])
    conn.commit()
    return cur.lastrowid

def cancel_reservation(conn, reservation_id, actor=None, now=None):
    today = _day(now)
    r = conn.execute("SELECT id,member_id,book_id,status FROM reservations WHERE id=?",
                     (int(reservation_id),)).fetchone()
    if not r: raise ValueError("Reservasi tidak ditemukan")
    if actor and actor["role"] == "anggota" and actor.get("member_id") != r["member_id"]:
        raise ValueError("Anggota hanya bisa membatalkan reservasinya sendiri")
    if actor and actor["role"] == "viewer":
        raise ValueError("Viewer tidak bisa membatalkan reservasi")
    if r["status"] not in ("MENUNGGU", "SIAP"):
        raise ValueError(f"Reservasi {r['status']} tidak bisa dibatalkan")
    conn.execute("UPDATE reservations SET status='BATAL' WHERE id=?", (r["id"],))
    if r["status"] == "SIAP":
        held = conn.execute(
            "SELECT id FROM copies WHERE book_id=? AND status='DITAHAN' ORDER BY id LIMIT 1",
            (r["book_id"],)).fetchone()
        if held: _promote_reservation(conn, r["book_id"], held["id"], today)
    audit(conn, actor["id"] if actor else None, "CANCEL_RESERVATION", "reservations",
          r["id"], "")
    conn.commit()
    return {"status": "BATAL"}

def mark_copy(conn, copy_id, status, actor=None, now=None):
    """Tandai eksemplar RUSAK/HILANG, atau kembalikan ke TERSEDIA setelah perbaikan."""
    if actor and actor["role"] not in STAFF:
        raise ValueError("Hanya pustakawan/admin yang mengubah status eksemplar")
    if status not in ("RUSAK", "HILANG", "TERSEDIA"):
        raise ValueError("Status eksemplar tidak valid untuk aksi ini")
    c = _copy(conn, copy_id)
    if c["status"] == "DIPINJAM":
        raise ValueError("Eksemplar sedang dipinjam; gunakan laporan hilang pada pinjaman")
    if status == "TERSEDIA" and c["status"] not in ("RUSAK", "HILANG"):
        raise ValueError(f"Eksemplar {c['status']} tidak perlu dikembalikan ke rak")
    if status == "TERSEDIA":
        conn.execute("UPDATE copies SET condition='BAIK' WHERE id=?", (c["id"],))
        _promote_reservation(conn, c["book_id"], c["id"], _day(now))
    else:
        conn.execute("UPDATE copies SET status=? WHERE id=?", (status, c["id"]))
    audit(conn, actor["id"] if actor else None, "COPY_" + status, "copies", c["id"],
          c["barcode"])
    conn.commit()
    return {"status": status}

def dashboard(conn, now=None):
    today = _day(now)
    expire_reservations(conn, today)
    t = today.isoformat()
    soon = (today + timedelta(days=3)).isoformat()
    week = (today - timedelta(days=7)).isoformat()
    month = (today - timedelta(days=30)).isoformat()
    one = lambda sql, p=(): conn.execute(sql, p).fetchone()["n"]
    total_copies = one("SELECT COUNT(*) n FROM copies")
    available = one("SELECT COUNT(*) n FROM copies WHERE status='TERSEDIA'")
    returned = one("SELECT COUNT(*) n FROM loans WHERE status='KEMBALI'")
    on_time = one("SELECT COUNT(*) n FROM loans WHERE status='KEMBALI'"
                  " AND return_date<=due_date")
    return {
        "tanggal": t,
        "total_judul": one("SELECT COUNT(*) n FROM books"),
        "total_eksemplar": total_copies,
        "eksemplar_tersedia": available,
        "ketersediaan_persen": round(100 * available / total_copies, 1) if total_copies else None,
        "sedang_dipinjam": one("SELECT COUNT(*) n FROM loans WHERE status='DIPINJAM'"),
        "terlambat": one("SELECT COUNT(*) n FROM loans WHERE status='DIPINJAM' AND due_date<?",
                         (t,)),
        "jatuh_tempo_3_hari": one(
            "SELECT COUNT(*) n FROM loans WHERE status='DIPINJAM' AND due_date>=? AND due_date<=?",
            (t, soon)),
        "pinjam_7_hari": one("SELECT COUNT(*) n FROM loans WHERE loan_date>=?", (week,)),
        "pinjam_30_hari": one("SELECT COUNT(*) n FROM loans WHERE loan_date>=?", (month,)),
        "anggota_aktif": one("SELECT COUNT(*) n FROM members WHERE is_active=1"),
        "reservasi_menunggu": one(
            "SELECT COUNT(*) n FROM reservations WHERE status='MENUNGGU'"),
        "reservasi_siap": one("SELECT COUNT(*) n FROM reservations WHERE status='SIAP'"),
        "denda_belum_lunas": one(
            "SELECT COALESCE(SUM(fine_amount-fine_paid),0) n FROM loans"
            " WHERE fine_amount>fine_paid"),
        "denda_terkumpul": one("SELECT COALESCE(SUM(fine_paid),0) n FROM loans"),
        "tepat_waktu_persen": round(100 * on_time / returned, 1) if returned else None,
        "eksemplar_rusak_hilang": one(
            "SELECT COUNT(*) n FROM copies WHERE status IN ('RUSAK','HILANG')"),
        "per_kategori": [dict(r) for r in conn.execute(
            "SELECT c.name,COUNT(DISTINCT b.id) judul,COUNT(cp.id) eksemplar,"
            " COALESCE(SUM(cp.status='TERSEDIA'),0) tersedia"
            " FROM categories c LEFT JOIN books b ON b.category_id=c.id"
            " LEFT JOIN copies cp ON cp.book_id=b.id"
            " GROUP BY c.id ORDER BY judul DESC LIMIT 10")],
        "buku_terpopuler": [dict(r) for r in conn.execute(
            "SELECT b.title,b.author,COUNT(l.id) dipinjam FROM books b"
            " JOIN copies cp ON cp.book_id=b.id JOIN loans l ON l.copy_id=cp.id"
            " GROUP BY b.id ORDER BY dipinjam DESC,b.title LIMIT 5")],
        "terlambat_teratas": [dict(r) for r in conn.execute(
            "SELECT l.code,m.full_name AS member_name,b.title,l.due_date,"
            " CAST(julianday(?)-julianday(l.due_date) AS INTEGER) hari_terlambat"
            " FROM loans l JOIN members m ON m.id=l.member_id"
            " JOIN copies cp ON cp.id=l.copy_id JOIN books b ON b.id=cp.book_id"
            " WHERE l.status='DIPINJAM' AND l.due_date<?"
            " ORDER BY l.due_date LIMIT 10", (t, t))],
    }

HTML = r"""<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SIPINJAM — Perpustakaan &amp; Sirkulasi</title>
<style>
:root{--bg:#f4f6f8;--card:#fff;--ink:#17202a;--mut:#5d6d7e;--acc:#7c3aed;--line:#dbe2ea;--bad:#b42318;--ok:#067647}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#4c1d95;color:#fff;padding:14px 20px;display:flex;justify-content:space-between;align-items:center}
main{max-width:1180px;margin:20px auto;padding:0 16px 40px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.kpi b{font-size:26px;display:block}.kpi span{color:var(--mut);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}th{color:var(--mut)}
input,select{padding:9px;border:1px solid var(--line);border-radius:7px;margin:4px 4px 4px 0;font:inherit}
button{background:var(--acc);color:#fff;border:0;border-radius:7px;padding:8px 13px;cursor:pointer;font:inherit}
button.ghost{background:#ede9fe;color:var(--ink)}.err{color:var(--bad)}.mut{color:var(--mut)}.row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;background:#ede9fe;font-size:12px}
.badge.late{background:#fde8e5;color:var(--bad);font-weight:700}.badge.ok{background:#e6f4ea;color:var(--ok)}
:focus-visible{outline:3px solid #c4b5fd;outline-offset:2px}@media(max-width:640px){table{font-size:12px}}
</style></head><body>
<header><strong>SIPINJAM — Perpustakaan Universitas Nusa Putra, Sukabumi</strong><span id="who"></span></header>
<main>
<section class="card" id="loginBox"><h2>Masuk</h2>
<p class="mut">Demo: admin/admin123 · pustakawan/pustakawan123 · anggota/anggota123 · viewer/viewer123</p>
<div class="row"><input id="u" placeholder="Username" autocomplete="username"><input id="p" type="password" placeholder="Password" autocomplete="current-password">
<button onclick="login()">Masuk</button></div><p class="err" id="loginErr" role="alert"></p></section>
<div id="app" hidden>
<section class="grid" id="kpis" aria-live="polite"></section>
<section class="card" id="loansCard"><h2>Sirkulasi — Pinjaman</h2>
<div class="row"><label>Filter <select id="fStatus" onchange="loadLoans()">
<option value="">Semua</option><option value="DIPINJAM" selected>Sedang dipinjam</option>
<option value="KEMBALI">Kembali</option><option value="HILANG">Hilang</option></select></label>
<button class="ghost" onclick="loadAll()">Muat ulang</button>
<a href="/api/export/loans.csv"><button class="ghost" type="button">Ekspor CSV pinjaman</button></a>
<a href="/api/export/books.csv"><button class="ghost" type="button">Ekspor CSV katalog</button></a></div>
<table><thead><tr><th>Kode</th><th>Buku / Barcode</th><th>Anggota</th><th>Pinjam</th><th>Jatuh tempo</th><th>Denda</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody id="loans"></tbody></table><p class="mut" id="loansEmpty"></p>
<h3>Pinjam baru (meja sirkulasi)</h3>
<div class="row"><select id="loanMember" aria-label="Anggota"></select>
<input id="loanBarcode" placeholder="Barcode eksemplar, mis. EKS-0001">
<button onclick="submitBorrow()">Pinjamkan</button></div>
<p class="mut" id="lateInfo"></p></section>
<section class="card" id="catalogCard"><h2>Katalog Buku</h2>
<div class="row"><input id="q" placeholder="Cari judul / pengarang / ISBN" style="min-width:280px">
<button class="ghost" onclick="loadBooks()">Cari</button></div>
<table><thead><tr><th>Judul</th><th>Pengarang</th><th>Kategori</th><th>Rak</th><th>Tersedia</th><th>Aksi</th></tr></thead>
<tbody id="books"></tbody></table><p class="mut" id="booksEmpty"></p></section>
<section class="card"><h2>Reservasi</h2>
<table><thead><tr><th>Buku</th><th>Anggota</th><th>Dibuat</th><th>Status</th><th>Masa tahan s.d.</th><th>Aksi</th></tr></thead>
<tbody id="reservations"></tbody></table><p class="mut" id="resEmpty"></p></section>
<p class="err" id="err" role="alert"></p>
</div></main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const rp=n=>'Rp'+Number(n||0).toLocaleString('id-ID');
let me=null;
async function api(path,opt={}){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opt});
 const d=await r.json().catch(()=>({})); if(!r.ok) throw new Error(d.error||('HTTP '+r.status)); return d;}
async function login(){try{me=await api('/api/login',{method:'POST',body:JSON.stringify({username:$('u').value,password:$('p').value})});
 $('who').textContent=me.full_name+' ('+me.role+')';$('loginBox').hidden=true;$('app').hidden=false;loadAll();}
 catch(e){$('loginErr').textContent=e.message}}
async function loadAll(){try{$('err').textContent='';const d=await api('/api/dashboard');
 const k=[['Total judul',d.total_judul],['Eksemplar',d.total_eksemplar],
 ['Tersedia',d.eksemplar_tersedia+' ('+(d.ketersediaan_persen??'-')+'%)'],
 ['Sedang dipinjam',d.sedang_dipinjam],['Terlambat',d.terlambat],
 ['Jatuh tempo ≤3 hari',d.jatuh_tempo_3_hari],['Pinjam 7 hari',d.pinjam_7_hari],
 ['Anggota aktif',d.anggota_aktif],
 ['Reservasi menunggu / siap',d.reservasi_menunggu+' / '+d.reservasi_siap],
 ['Denda belum lunas',rp(d.denda_belum_lunas)],
 ['Kembali tepat waktu',(d.tepat_waktu_persen??'-')+'%']];
 $('kpis').innerHTML=k.map(x=>`<div class="card kpi"><b>${esc(x[1])}</b><span>${esc(x[0])}</span></div>`).join('');
 $('lateInfo').textContent=d.terlambat_teratas.length?'Terlambat terlama: '+d.terlambat_teratas.slice(0,3)
  .map(x=>x.member_name+' — '+x.title+' ('+x.hari_terlambat+' hari)').join(' · '):'Tidak ada pinjaman terlambat.';
 if(me.role==='admin'||me.role==='pustakawan'){
  const ms=await api('/api/members?limit=100');
  $('loanMember').innerHTML=ms.items.map(m=>`<option value="${m.id}">${esc(m.code)} — ${esc(m.full_name)} (${esc(m.member_type)})</option>`).join('');}
 await Promise.all([loadLoans(),loadBooks(),loadReservations()]);
 }catch(e){$('err').textContent=e.message}}
async function loadLoans(){const s=$('fStatus').value;
 const t=await api('/api/loans?limit=100'+(s?'&status='+s:''));
 $('loans').innerHTML=t.items.map(x=>`<tr><td>${esc(x.code)}</td>
 <td><b>${esc(x.title)}</b><br><span class="mut">${esc(x.barcode)} · ${esc(x.author)}</span></td>
 <td>${esc(x.member_name)}<br><span class="mut">${esc(x.member_code)} · ${esc(x.member_type)}</span></td>
 <td>${esc(x.loan_date)}</td>
 <td>${esc(x.due_date)}${x.hari_terlambat>0?' <span class="badge late">TERLAMBAT '+x.hari_terlambat+' hari</span>':''}</td>
 <td>${x.fine_amount?rp(x.fine_amount)+(x.fine_paid<x.fine_amount?' (sisa '+rp(x.fine_amount-x.fine_paid)+')':' (lunas)'):'-'}</td>
 <td><span class="badge ${x.status==='KEMBALI'?'ok':''}">${esc(x.status)}</span>${x.renew_count?' · perpanjang '+x.renew_count+'x':''}</td>
 <td>${loanActions(x)}</td></tr>`).join('');
 $('loansEmpty').textContent=t.items.length?'':'Tidak ada pinjaman pada filter ini.';}
function loanActions(x){let a='';const staff=me.role==='admin'||me.role==='pustakawan';
 if(x.status==='DIPINJAM'&&staff)a+=`<button onclick="ret(${x.id})">Kembali</button> `;
 if(x.status==='DIPINJAM'&&me.role!=='viewer')a+=`<button class="ghost" onclick="renew(${x.id})">Perpanjang</button> `;
 if(x.fine_amount>x.fine_paid&&staff)a+=`<button class="ghost" onclick="pay(${x.id},${x.fine_amount-x.fine_paid})">Bayar denda</button>`;
 return a||'-'}
async function loadBooks(){const q=encodeURIComponent($('q').value);
 const t=await api('/api/books?limit=100&q='+q);
 $('books').innerHTML=t.items.map(x=>`<tr><td><b>${esc(x.title)}</b><br><span class="mut">ISBN ${esc(x.isbn)} · ${esc(x.publisher)} ${x.pub_year||''}</span></td>
 <td>${esc(x.author)}</td><td>${esc(x.category_name)}</td><td>${esc(x.shelf)||'-'}</td>
 <td><span class="badge ${x.tersedia?'ok':'late'}">${x.tersedia} / ${x.total_eksemplar}</span></td>
 <td>${x.tersedia===0&&me.role!=='viewer'?`<button class="ghost" onclick="reserve(${x.id})">Reservasi</button>`:'-'}</td></tr>`).join('');
 $('booksEmpty').textContent=t.items.length?'':'Tidak ada buku yang cocok.';}
async function loadReservations(){const t=await api('/api/reservations?limit=100');
 $('reservations').innerHTML=t.items.map(x=>`<tr><td><b>${esc(x.title)}</b></td>
 <td>${esc(x.member_name)}</td><td>${esc(x.created_at)}</td>
 <td><span class="badge ${x.status==='SIAP'?'ok':''}">${esc(x.status)}</span></td>
 <td>${esc(x.expires_at)||'-'}</td>
 <td>${['MENUNGGU','SIAP'].includes(x.status)&&me.role!=='viewer'?`<button class="ghost" onclick="cancelRes(${x.id})">Batal</button>`:'-'}</td></tr>`).join('');
 $('resEmpty').textContent=t.items.length?'':'Belum ada reservasi.';}
async function act(fn){try{await fn();await loadAll()}catch(e){$('err').textContent=e.message}}
const submitBorrow=()=>act(()=>api('/api/loans',{method:'POST',body:JSON.stringify(
 {member_id:+$('loanMember').value,barcode:$('loanBarcode').value})}));
const ret=id=>act(()=>api(`/api/loans/${id}/return`,{method:'POST',body:'{}'}));
const renew=id=>act(()=>api(`/api/loans/${id}/renew`,{method:'POST',body:'{}'}));
const pay=(id,amt)=>act(()=>api(`/api/loans/${id}/pay-fine`,{method:'POST',body:JSON.stringify({amount:amt})}));
const reserve=bookId=>act(()=>api('/api/reservations',{method:'POST',body:JSON.stringify(
 {book_id:bookId,member_id:me.member_id||+$('loanMember').value})}));
const cancelRes=id=>act(()=>api(`/api/reservations/${id}/cancel`,{method:'POST',body:'{}'}));
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}
    def current_user(self):
        m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
        return SESSIONS.get(m.group(1)) if m else None
    def require(self, roles=None):
        u = self.current_user()
        if not u: self.send_json({"error": "Belum login"}, 401); return None
        if roles and u["role"] not in roles:
            self.send_json({"error": "Peran Anda tidak berhak melakukan aksi ini"}, 403); return None
        return u
    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path; qs = parse_qs(parsed.query)
        if path == "/":
            body = HTML.encode(); self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if path == "/health": return self.send_json({"status": "ok", "app": "SIPINJAM"})
        u = self.require()
        if not u: return
        conn = connect()
        try:
            limit = min(max(int(qs.get("limit", ["50"])[0]), 1), 200)
            offset = max(int(qs.get("offset", ["0"])[0]), 0)
            if path == "/api/me": return self.send_json(u)
            if path == "/api/dashboard": return self.send_json(dashboard(conn))
            if path == "/api/members":
                if u["role"] not in STAFF:
                    return self.send_json({"error": "Khusus pustakawan/admin"}, 403)
                rows = conn.execute(
                    "SELECT id,code,full_name,member_type,email,phone,is_active FROM members"
                    " ORDER BY full_name LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/categories":
                rows = conn.execute("SELECT id,code,name,description FROM categories"
                                    " WHERE is_active=1 ORDER BY name LIMIT ? OFFSET ?",
                                    (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/books":
                q = qs.get("q", [""])[0]
                rows = conn.execute(
                    "SELECT b.id,b.isbn,b.title,b.author,b.publisher,b.pub_year,b.shelf,"
                    "c.name AS category_name,COUNT(cp.id) AS total_eksemplar,"
                    "COALESCE(SUM(cp.status='TERSEDIA'),0) AS tersedia,"
                    "COALESCE(SUM(cp.status='DIPINJAM'),0) AS dipinjam"
                    " FROM books b JOIN categories c ON c.id=b.category_id"
                    " LEFT JOIN copies cp ON cp.book_id=b.id"
                    " WHERE (?='' OR b.title LIKE '%'||?||'%' OR b.author LIKE '%'||?||'%'"
                    " OR b.isbn LIKE '%'||?||'%')"
                    " GROUP BY b.id ORDER BY b.title LIMIT ? OFFSET ?",
                    (q, q, q, q, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/loans":
                status = qs.get("status", [""])[0]
                mine = u.get("member_id") or 0 if u["role"] == "anggota" else 0
                if u["role"] == "anggota" and not mine:
                    return self.send_json({"items": []})
                rows = conn.execute(
                    "SELECT l.id,l.code,l.loan_date,l.due_date,l.return_date,l.renew_count,"
                    "l.fine_amount,l.fine_paid,l.status,b.title,b.author,cp.barcode,"
                    "m.code AS member_code,m.full_name AS member_name,m.member_type,"
                    "CASE WHEN l.status='DIPINJAM' AND l.due_date<date('now','localtime')"
                    " THEN CAST(julianday(date('now','localtime'))-julianday(l.due_date)"
                    " AS INTEGER) ELSE 0 END AS hari_terlambat"
                    " FROM loans l JOIN members m ON m.id=l.member_id"
                    " JOIN copies cp ON cp.id=l.copy_id JOIN books b ON b.id=cp.book_id"
                    " WHERE (?='' OR l.status=?) AND (?=0 OR l.member_id=?)"
                    " ORDER BY l.status='DIPINJAM' DESC,l.due_date,l.id LIMIT ? OFFSET ?",
                    (status, status, mine, mine, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/reservations":
                mine = u.get("member_id") or 0 if u["role"] == "anggota" else 0
                if u["role"] == "anggota" and not mine:
                    return self.send_json({"items": []})
                rows = conn.execute(
                    "SELECT r.id,r.status,r.created_at,r.ready_at,r.expires_at,"
                    "b.title,m.full_name AS member_name,m.code AS member_code"
                    " FROM reservations r JOIN books b ON b.id=r.book_id"
                    " JOIN members m ON m.id=r.member_id"
                    " WHERE (?=0 OR r.member_id=?)"
                    " ORDER BY r.status IN ('MENUNGGU','SIAP') DESC,r.created_at,r.id"
                    " LIMIT ? OFFSET ?", (mine, mine, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/audit":
                if u["role"] != "admin": return self.send_json({"error": "Khusus admin"}, 403)
                rows = conn.execute("SELECT a.id,a.action,a.entity,a.entity_id,a.detail,"
                    "a.created_at,usr.username FROM audit_log a"
                    " LEFT JOIN users usr ON usr.id=a.user_id"
                    " ORDER BY a.id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path in ("/api/export/loans.csv", "/api/export/books.csv"):
                out = io.StringIO(); w = csv.writer(out)
                if path.endswith("loans.csv"):
                    w.writerow(["kode", "anggota", "tipe", "judul", "barcode", "pinjam",
                                "jatuh_tempo", "kembali", "perpanjang", "denda",
                                "denda_dibayar", "status"])
                    mine = u.get("member_id") or 0 if u["role"] == "anggota" else 0
                    rows = conn.execute(
                        "SELECT l.code,m.full_name,m.member_type,b.title,cp.barcode,"
                        "l.loan_date,l.due_date,COALESCE(l.return_date,''),l.renew_count,"
                        "l.fine_amount,l.fine_paid,l.status"
                        " FROM loans l JOIN members m ON m.id=l.member_id"
                        " JOIN copies cp ON cp.id=l.copy_id JOIN books b ON b.id=cp.book_id"
                        " WHERE (?=0 OR l.member_id=?) ORDER BY l.id LIMIT 5000",
                        (mine, mine)).fetchall()
                    fname = "pinjaman-sipinjam.csv"
                else:
                    w.writerow(["isbn", "judul", "pengarang", "penerbit", "tahun",
                                "kategori", "rak", "eksemplar", "tersedia"])
                    rows = conn.execute(
                        "SELECT b.isbn,b.title,b.author,b.publisher,COALESCE(b.pub_year,''),"
                        "c.name,b.shelf,COUNT(cp.id),"
                        "COALESCE(SUM(cp.status='TERSEDIA'),0)"
                        " FROM books b JOIN categories c ON c.id=b.category_id"
                        " LEFT JOIN copies cp ON cp.book_id=b.id"
                        " GROUP BY b.id ORDER BY b.title LIMIT 5000").fetchall()
                    fname = "katalog-sipinjam.csv"
                w.writerows([tuple(r) for r in rows])
                body = out.getvalue().encode()
                self.send_response(200); self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename={fname}")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        finally: conn.close()
    def do_POST(self):
        path = urlparse(self.path).path
        try: data = self.body_json()
        except Exception: return self.send_json({"error": "JSON tidak valid"}, 400)
        conn = connect()
        try:
            if path == "/api/login":
                row = conn.execute(
                    "SELECT id,username,password_hash,full_name,role,member_id FROM users"
                    " WHERE username=? AND is_active=1",
                    (str(data.get("username", "")),)).fetchone()
                if not row or not verify_password(str(data.get("password", "")), row["password_hash"]):
                    return self.send_json({"error": "Username atau password salah"}, 401)
                token = secrets.token_urlsafe(32)
                user = {"id": row["id"], "username": row["username"],
                        "full_name": row["full_name"], "role": row["role"],
                        "member_id": row["member_id"]}
                SESSIONS[token] = user
                return self.send_json(user, headers={
                    "Set-Cookie": f"session={token}; HttpOnly; Path=/; SameSite=Lax"})
            u = self.require()
            if not u: return
            if path == "/api/logout":
                m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
                if m: SESSIONS.pop(m.group(1), None)
                return self.send_json({"ok": True})
            staff_only = ("/api/categories", "/api/books", "/api/members", "/api/loans")
            if path in staff_only or re.fullmatch(r"/api/books/\d+/copies", path or ""):
                if u["role"] not in STAFF:
                    return self.send_json(
                        {"error": "Hanya pustakawan/admin yang mengelola data & sirkulasi"}, 403)
            if path == "/api/categories":
                return self.send_json({"id": create_category(conn, data, u["id"])}, 201)
            if path == "/api/books":
                return self.send_json({"id": create_book(conn, data, u["id"])}, 201)
            if path == "/api/members":
                return self.send_json({"id": create_member(conn, data, u["id"])}, 201)
            m = re.fullmatch(r"/api/books/(\d+)/copies", path)
            if m:
                return self.send_json({"id": add_copy(
                    conn, int(m.group(1)), data.get("barcode", ""),
                    str(data.get("condition") or "BAIK").upper(), u["id"])}, 201)
            if path == "/api/loans":
                ref = data.get("barcode") or data.get("copy_id")
                return self.send_json(borrow(conn, data["member_id"], ref, actor=u), 201)
            if path == "/api/reservations":
                if u["role"] == "viewer":
                    return self.send_json({"error": "Viewer hanya bisa membaca"}, 403)
                member_id = data.get("member_id") or u.get("member_id")
                return self.send_json({"id": create_reservation(
                    conn, member_id, data["book_id"], actor=u)}, 201)
            m = re.fullmatch(r"/api/loans/(\d+)/(return|renew|pay-fine|lost)", path)
            if m:
                lid, action = int(m.group(1)), m.group(2)
                if action in ("return", "pay-fine", "lost") and u["role"] not in STAFF:
                    return self.send_json(
                        {"error": "Hanya pustakawan/admin di meja sirkulasi"}, 403)
                if action == "return":
                    return self.send_json(return_loan(
                        conn, lid, actor=u,
                        condition=(str(data["condition"]).upper()
                                   if data.get("condition") else None)))
                if action == "renew":
                    return self.send_json(renew_loan(conn, lid, actor=u))
                if action == "pay-fine":
                    return self.send_json(pay_fine(conn, lid, data["amount"], actor=u))
                return self.send_json(report_lost(conn, lid, actor=u))
            m = re.fullmatch(r"/api/reservations/(\d+)/cancel", path)
            if m:
                return self.send_json(cancel_reservation(conn, int(m.group(1)), actor=u))
            m = re.fullmatch(r"/api/copies/(\d+)/status", path)
            if m:
                if u["role"] not in STAFF:
                    return self.send_json({"error": "Khusus pustakawan/admin"}, 403)
                return self.send_json(mark_copy(
                    conn, int(m.group(1)), str(data.get("status", "")).upper(), actor=u))
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        except (ValueError, KeyError, TypeError) as e:
            conn.rollback(); return self.send_json({"error": str(e)}, 400)
        except sqlite3.IntegrityError as e:
            conn.rollback(); return self.send_json({"error": f"Data melanggar aturan database: {e}"}, 400)
        finally: conn.close()

def main():
    from seed import seed
    conn = init_db(); seed(conn); conn.close()
    port = int(os.environ.get("PORT", "8011"))
    print(f"SIPINJAM berjalan di http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

if __name__ == "__main__":
    main()
