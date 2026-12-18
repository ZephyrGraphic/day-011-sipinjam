# 01 — SRS SIPINJAM (Perpustakaan & Sirkulasi)

Hari ke-11 Program 365 Aplikasi Enterprise (18 Desember 2026).

## Masalah bisnis
Perpustakaan kampus/umum skala kecil-menengah masih mencatat sirkulasi di buku tulis atau spreadsheet: tidak tahu eksemplar mana sedang di tangan siapa, denda terlambat dihitung manual dan sering lolos, antrean reservasi buku populer tidak adil (siapa cepat dia dapat tanpa catatan), dan anggota dengan tunggakan tetap bisa meminjam. SIPINJAM mendigitalkan katalog, eksemplar berbarcode, keanggotaan bertipe, sirkulasi pinjam/kembali/perpanjang, denda, dan reservasi berantre dalam satu aplikasi.

## Aktor
- **Admin** — semua akses + audit log.
- **Pustakawan** — meja sirkulasi: pinjam, kembali, denda, laporan hilang, kelola katalog/anggota.
- **Anggota** — lihat katalog, pinjaman & reservasi miliknya, perpanjang pinjamannya, buat/batal reservasi sendiri.
- **Viewer** — baca saja (katalog, sirkulasi, dashboard).

## Kebutuhan fungsional
1. Katalog: buku (ISBN unik, judul, pengarang, penerbit, tahun, kategori, rak) + eksemplar berbarcode unik dengan kondisi dan status.
2. Keanggotaan bertipe MAHASISWA/DOSEN/UMUM dengan kebijakan pinjam berbeda; anggota nonaktif tidak bisa meminjam/mereservasi.
3. Pinjam hanya di meja sirkulasi (pustakawan/admin), memakai barcode eksemplar; tanggal jatuh tempo otomatis per tipe anggota.
4. Aturan blokir pinjam: batas jumlah bersamaan tercapai, masih ada pinjaman terlambat, masih ada denda belum lunas, eksemplar tidak TERSEDIA (termasuk DITAHAN untuk pereservasi lain).
5. Kembali: denda keterlambatan Rp1.000/hari, maksimum Rp50.000 per pinjaman; kondisi eksemplar bisa dicatat; RUSAK_BERAT keluar dari sirkulasi.
6. Perpanjang maksimal 1x, tidak boleh bila sudah terlambat atau ada antrean reservasi anggota lain.
7. Reservasi hanya bila tidak ada eksemplar tersedia; antrean FIFO; saat eksemplar kembali, antrean tertua menjadi SIAP dan eksemplar DITAHAN 3 hari; lewat masa tahan reservasi batal dan eksemplar diteruskan ke antrean berikutnya.
8. Denda bisa dibayar sebagian; laporan buku hilang mengenakan denda penggantian Rp150.000.
9. Dashboard KPI sirkulasi, ekspor CSV pinjaman & katalog, audit log, RBAC, list berpaginasi.

## Di luar cakupan (jujur)
OPAC publik tanpa login, pembayaran denda online, notifikasi email/WA jatuh tempo, barcode scanner fisik (input barcode diketik), denda per kategori buku, dan multi-cabang.
