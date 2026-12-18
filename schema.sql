-- SIPINJAM schema (SQLite, 3NF). Pola query dulu: lihat docs/03-ARSITEKTUR-DATABASE.md
CREATE TABLE IF NOT EXISTS members(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL,
  member_type TEXT NOT NULL CHECK(member_type IN ('MAHASISWA','DOSEN','UMUM')),
  email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
  joined_at TEXT NOT NULL DEFAULT (date('now','localtime')));
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','pustakawan','anggota','viewer')),
  member_id INTEGER REFERENCES members(id),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)));
CREATE TABLE IF NOT EXISTS categories(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS books(
  id INTEGER PRIMARY KEY, isbn TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
  author TEXT NOT NULL, publisher TEXT NOT NULL DEFAULT '',
  pub_year INTEGER CHECK(pub_year BETWEEN 1000 AND 2100),
  category_id INTEGER NOT NULL REFERENCES categories(id),
  shelf TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS copies(
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id),
  barcode TEXT NOT NULL UNIQUE,
  condition TEXT NOT NULL DEFAULT 'BAIK'
    CHECK(condition IN ('BAIK','RUSAK_RINGAN','RUSAK_BERAT')),
  status TEXT NOT NULL DEFAULT 'TERSEDIA'
    CHECK(status IN ('TERSEDIA','DIPINJAM','DITAHAN','RUSAK','HILANG')));
CREATE TABLE IF NOT EXISTS loans(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
  member_id INTEGER NOT NULL REFERENCES members(id),
  copy_id INTEGER NOT NULL REFERENCES copies(id),
  loan_date TEXT NOT NULL, due_date TEXT NOT NULL, return_date TEXT,
  renew_count INTEGER NOT NULL DEFAULT 0 CHECK(renew_count>=0),
  fine_amount INTEGER NOT NULL DEFAULT 0 CHECK(fine_amount>=0),
  fine_paid INTEGER NOT NULL DEFAULT 0 CHECK(fine_paid>=0),
  status TEXT NOT NULL DEFAULT 'DIPINJAM'
    CHECK(status IN ('DIPINJAM','KEMBALI','HILANG')));
CREATE TABLE IF NOT EXISTS reservations(
  id INTEGER PRIMARY KEY,
  member_id INTEGER NOT NULL REFERENCES members(id),
  book_id INTEGER NOT NULL REFERENCES books(id),
  status TEXT NOT NULL DEFAULT 'MENUNGGU'
    CHECK(status IN ('MENUNGGU','SIAP','SELESAI','BATAL')),
  created_at TEXT NOT NULL, ready_at TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
  entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
-- Index hanya untuk kolom WHERE/JOIN/ORDER BY nyata
CREATE INDEX IF NOT EXISTS idx_books_category_title ON books(category_id,title);
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_copies_book_status ON copies(book_id,status);
CREATE INDEX IF NOT EXISTS idx_loans_member_status ON loans(member_id,status);
CREATE INDEX IF NOT EXISTS idx_loans_status_due ON loans(status,due_date);
CREATE INDEX IF NOT EXISTS idx_loans_copy_status ON loans(copy_id,status);
CREATE INDEX IF NOT EXISTS idx_loans_loan_date ON loans(loan_date);
CREATE INDEX IF NOT EXISTS idx_reservations_book_status ON reservations(book_id,status,created_at);
CREATE INDEX IF NOT EXISTS idx_reservations_member_status ON reservations(member_id,status);
CREATE INDEX IF NOT EXISTS idx_members_type_active ON members(member_type,is_active);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
