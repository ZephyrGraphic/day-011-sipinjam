# 05 — UI/UX SIPINJAM

Mengikuti skill `enterprise-ui` dan `ui-ux-audit`: UI tenang dan padat untuk kerja harian pustakawan, satu palet konsisten (ungu perpustakaan), tanpa dekorasi.

## Persona & tugas utama
Pustakawan di meja sirkulasi (pinjam/kembali cepat via barcode), anggota (cek pinjaman & reservasi), admin (pantau KPI & tunggakan).

## Hierarki layar
1. Header nama perpustakaan + identitas pengguna.
2. Kartu KPI (ketersediaan, dipinjam, terlambat, jatuh tempo, denda) — angka besar, label kecil.
3. Sirkulasi: tabel pinjaman dengan badge TERLAMBAT n hari dan sisa denda; form pinjam baru (anggota + barcode) tepat di bawahnya; ekspor CSV.
4. Katalog: pencarian judul/pengarang/ISBN, badge tersedia/total, tombol Reservasi hanya muncul bila stok habis.
5. Reservasi: status antrean dan masa tahan.

## Keadaan & aksesibilitas
Keadaan kosong punya teks manusiawi ("Tidak ada pinjaman pada filter ini"), error server ditampilkan apa adanya di area `role=alert`, KPI `aria-live`, fokus keyboard terlihat (`:focus-visible`), status tidak hanya dibedakan warna (badge teks), tabel menyusut di layar kecil. Aksi yang tidak berhak untuk peran pengguna tidak dirender, dan tetap ditolak server bila dipaksakan lewat API.
