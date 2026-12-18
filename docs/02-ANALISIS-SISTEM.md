# 02 — Analisis Sistem SIPINJAM

## Proses saat ini vs usulan
| Aspek | Manual/spreadsheet | SIPINJAM |
|---|---|---|
| Ketersediaan | Cek rak fisik | Katalog menampilkan tersedia/total per judul |
| Jatuh tempo | Dihitung & ditulis tangan | Otomatis per tipe anggota |
| Denda | Sering tidak tertagih | Terhitung saat kembali, memblokir pinjam baru sampai lunas |
| Reservasi | Catatan lisan/kertas | Antrean FIFO + masa tahan 3 hari |
| Tunggakan | Tidak terlihat | KPI denda belum lunas di dashboard |

## Surface-area scan
- **Sumber data**: input pustakawan (katalog, anggota, sirkulasi), aksi anggota (reservasi, perpanjang), seed demo bertanggal relatif.
- **Komponen bersama**: autentikasi sesi + RBAC, audit log, ekspor CSV, pola dashboard KPI — sama dengan aplikasi hari-hari sebelumnya.
- **Kesegaran data**: KPI dan status terlambat dihitung saat dibaca dari tanggal hari ini; reservasi SIAP yang kedaluwarsa dibersihkan malas (lazy) saat dashboard/pinjam/reservasi dibuka.
- **Privasi**: anggota hanya melihat pinjaman/reservasi miliknya; daftar anggota hanya untuk staf; email/telepon anggota tidak ditampilkan ke viewer/anggota lain.
- **Edge state**: katalog kosong, hasil cari kosong, anggota tanpa pinjaman, buku tanpa eksemplar tersedia, denda nol, reservasi kedaluwarsa, eksemplar rusak/hilang — semua punya pesan/status eksplisit, bukan error mentah.

## Aturan bisnis inti (tervalidasi server + unittest)
Kebijakan pinjam: MAHASISWA 7 hari/maks 3, DOSEN 14 hari/maks 5, UMUM 7 hari/maks 2. Denda terlambat Rp1.000/hari maks Rp50.000; hilang Rp150.000; perpanjang maks 1x; masa tahan reservasi 3 hari.
