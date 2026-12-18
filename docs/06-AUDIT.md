# 06 — Audit SIPINJAM

Tanggal audit: 18 Desember 2026 (hari ke-11).

## Pengujian
- **24 unittest LULUS** (`python3 -m unittest discover -s tests`): jatuh tempo per tipe anggota, pinjam via barcode, batas pinjam, eksemplar tidak tersedia, anggota nonaktif, blokir terlambat & denda belum lunas (dan boleh lagi setelah lunas), kembali tepat waktu/terlambat/plafon denda, kembali ganda ditolak, perpanjang 1x & penolakannya (terlambat, antrean reservasi), reservasi ditolak saat buku tersedia & duplikat, promosi antrean + eksemplar ditahan khusus pereservasi, kedaluwarsa masa tahan meneruskan antrean, bayar denda sebagian & kelebihan bayar ditolak, laporan hilang, duplikat ISBN/barcode/kode anggota, anggota tidak bisa pinjam langsung & hanya perpanjang miliknya, tandai rusak/pulihkan eksemplar, hitungan dashboard.
- **Uji asap HTTP** ke server nyata (port 8011, DB seed segar): health 200; tanpa login 401; login salah 401; dashboard/books/loans/reservations/members/categories 200 (12 judul, 23 eksemplar, 15 tersedia, 7 dipinjam, 1 terlambat, 2 jatuh tempo ≤3 hari, reservasi 2 menunggu + 1 siap, denda belum lunas Rp2.000); CSV pinjaman 13 baris data, CSV katalog 12 baris data; anggota hanya melihat 3 pinjamannya sendiri, pinjam langsung 403, lihat daftar anggota 403; viewer membuat reservasi 403; reservasi buku yang masih tersedia 400; pinjam untuk anggota berdenda belum lunas 400.
- **Screenshot Playwright Chromium 1440×900** terverifikasi visual: login, dashboard KPI + sirkulasi, dan tabel sirkulasi penuh data seed.

## Keamanan
- Password PBKDF2-HMAC-SHA256 200.000 iterasi + salt acak; sesi cookie HttpOnly SameSite=Lax.
- Semua query parameterized; tidak ada `SELECT *`; list berpaginasi maks 200.
- RBAC ditegakkan di handler dan fungsi bisnis: sirkulasi hanya staf, anggota terikat `member_id` miliknya, viewer baca saja, audit log khusus admin.
- Output UI di-escape (`esc()`) sebelum masuk DOM.

## Sisa risiko (jujur)
- Password demo wajib diganti; server HTTP lokal — jangan expose tanpa TLS/reverse proxy.
- Belum ada CSRF token dan rate limit login; sesi in-memory (hilang saat restart, tidak untuk multi-instance).
- Kebijakan pinjam/denda masih konstanta di kode, belum bisa diatur dari UI.
- Reservasi kedaluwarsa dibersihkan secara lazy saat dashboard/pinjam/reservasi dibuka, bukan oleh scheduler; tanpa notifikasi ke anggota.
- ISBN seed memakai kode demo (`ISBN-DEMO-xxx`), bukan ISBN asli terbitan.
- Data anggota (email/telepon) belum enkripsi at-rest; backup database belum terjadwal.

## Vonis
**LULUS DENGAN CATATAN** — fitur inti sirkulasi berfungsi penuh dan teruji; catatan di atas adalah pekerjaan sebelum produksi nyata.
