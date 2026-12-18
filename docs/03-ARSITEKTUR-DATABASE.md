# 03 — Arsitektur Database SIPINJAM

Mengikuti skill `database-architecture`: pola query dulu, skema 3NF, index berbasis query nyata, parameterized query, tanpa `SELECT *`, list berpaginasi (LIMIT/OFFSET, maks 200).

## Pola query utama
1. Katalog + ketersediaan per judul (JOIN categories, LEFT JOIN copies, GROUP BY buku, filter judul/pengarang/ISBN) → `idx_books_title`, `idx_books_category_title`, `idx_copies_book_status`.
2. Antrean sirkulasi per status, urut jatuh tempo; anggota hanya miliknya → `idx_loans_status_due`, `idx_loans_member_status`.
3. Cek blokir pinjam: pinjaman aktif + terlambat + sisa denda per anggota → `idx_loans_member_status`.
4. Antrean reservasi FIFO per buku → `idx_reservations_book_status (book_id,status,created_at)`.
5. KPI dashboard: hitungan per status/tanggal → `idx_loans_loan_date`, `idx_copies_book_status`, `idx_members_type_active`.

## Skema (schema.sql)
`members`, `users` (role + tautan opsional ke members), `categories`, `books` (ISBN unik), `copies` (barcode unik, kondisi, status TERSEDIA/DIPINJAM/DITAHAN/RUSAK/HILANG), `loans` (kode unik, tanggal pinjam/jatuh tempo/kembali, perpanjang, denda & terbayar), `reservations` (MENUNGGU/SIAP/SELESAI/BATAL + masa tahan), `audit_log`. Foreign key aktif, CHECK untuk enum dan nilai non-negatif, UNIQUE untuk ISBN/barcode/kode anggota/kode pinjaman.

Keputusan: judul dan eksemplar dipisah (satu judul banyak eksemplar berbarcode) karena sirkulasi bekerja di level eksemplar, reservasi di level judul. Status terlambat tidak disimpan — dihitung dari `due_date` vs hari ini agar tidak basi. Uang disimpan sebagai integer rupiah (tanpa float).
