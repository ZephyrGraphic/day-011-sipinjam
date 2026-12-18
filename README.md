# SIPINJAM — Perpustakaan & Sirkulasi

Hari ke-11 Program 365 Aplikasi Enterprise. Aplikasi perpustakaan: katalog buku (ISBN unik) + eksemplar berbarcode dengan kondisi dan status; keanggotaan bertipe MAHASISWA/DOSEN/UMUM dengan kebijakan pinjam berbeda (7 hari maks 3 / 14 hari maks 5 / 7 hari maks 2); sirkulasi pinjam-kembali-perpanjang di meja pustakawan dengan blokir otomatis bila batas tercapai, ada pinjaman terlambat, atau denda belum lunas; denda terlambat Rp1.000/hari (maks Rp50.000), denda hilang Rp150.000, bayar denda sebagian; reservasi berantre FIFO dengan masa tahan 3 hari saat eksemplar kembali; dashboard KPI sirkulasi; ekspor CSV pinjaman & katalog; RBAC empat peran; audit log.

## Screenshot

**Halaman login**

![Halaman login](docs/screenshots/login.png)

**Dashboard KPI dan sirkulasi pinjaman**

![Dashboard KPI dan sirkulasi pinjaman](docs/screenshots/dashboard.png)

**Tabel sirkulasi dengan badge terlambat dan jatuh tempo**

![Tabel sirkulasi dengan badge terlambat dan jatuh tempo](docs/screenshots/sirkulasi.png)

## Menjalankan
```bash
python3 app.py
# buka http://127.0.0.1:8011
```
Port dapat diganti lewat variabel `PORT`, lokasi database lewat `SIPINJAM_DB`. Database SQLite dibuat dan di-seed otomatis pada jalan pertama (12 judul, 23 eksemplar, 8 anggota, sirkulasi contoh bertanggal relatif). Alternatif Docker: `docker build -t sipinjam . && docker run -p 8011:8011 sipinjam`.

## Akun demo (ganti sebelum produksi)
| Username | Password | Peran |
|---|---|---|
| admin | admin123 | admin |
| pustakawan | pustakawan123 | pustakawan |
| anggota | anggota123 | anggota (Dewi Lestari, AGT-001) |
| viewer | viewer123 | viewer |

## Fitur inti
- Katalog & eksemplar: ISBN dan barcode unik, kategori, rak, kondisi; status TERSEDIA/DIPINJAM/DITAHAN/RUSAK/HILANG; pencarian judul/pengarang/ISBN dengan hitungan tersedia per judul.
- Pinjam hanya oleh pustakawan/admin memakai barcode; jatuh tempo otomatis per tipe anggota; blokir bila anggota nonaktif, batas pinjam tercapai, ada yang terlambat, atau denda belum lunas.
- Kembali menghitung denda terlambat (plafon Rp50.000) dan mencatat kondisi; perpanjang maks 1x, ditolak bila terlambat atau ada antrean reservasi; laporan hilang Rp150.000; bayar denda bisa sebagian.
- Reservasi hanya bila stok habis; antrean FIFO; eksemplar yang kembali ditahan 3 hari untuk antrean tertua, lalu diteruskan bila kedaluwarsa.
- Anggota hanya melihat pinjaman/reservasi miliknya dan bisa perpanjang/reservasi sendiri; dashboard KPI dihitung saat dibaca; ekspor CSV; audit log khusus admin; list berpaginasi.

## Pengujian
```bash
python3 -m unittest discover -s tests -v
```
24 unittest aturan bisnis lulus; uji asap HTTP dan audit jujur ada di `docs/06-AUDIT.md`.

## Dokumen
`docs/01-SRS.md` · `docs/02-ANALISIS-SISTEM.md` · `docs/03-ARSITEKTUR-DATABASE.md` · `docs/04-ANALISIS-DATA.md` · `docs/05-UIUX.md` · `docs/06-AUDIT.md` · skema di `schema.sql`.
