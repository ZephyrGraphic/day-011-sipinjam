# 04 — Analisis Data SIPINJAM

## KPI dashboard & definisi
| KPI | Definisi |
|---|---|
| Total judul / eksemplar | COUNT books / copies |
| Tersedia (%) | eksemplar TERSEDIA ÷ total eksemplar |
| Sedang dipinjam | loans DIPINJAM |
| Terlambat | loans DIPINJAM dengan due_date < hari ini |
| Jatuh tempo ≤3 hari | loans DIPINJAM, due_date hari ini s.d. +3 hari |
| Pinjam 7/30 hari | loans dengan loan_date dalam rentang |
| Anggota aktif | members is_active=1 |
| Reservasi menunggu/siap | reservations MENUNGGU / SIAP |
| Denda belum lunas | SUM(fine_amount − fine_paid) yang masih > 0 |
| Denda terkumpul | SUM(fine_paid) |
| Kembali tepat waktu % | loans KEMBALI dengan return_date ≤ due_date ÷ semua KEMBALI |
| Per kategori | judul, eksemplar, tersedia per kategori |
| Buku terpopuler | judul dengan pinjaman terbanyak (top 5) |
| Terlambat teratas | pinjaman terlambat terlama (top 10) |

## Insight dari data seed
Seed demo (12 judul, 23 eksemplar, 8 anggota) sengaja memuat: 1 pinjaman terlambat, 2 jatuh tempo ≤3 hari, 1 denda sisa Rp2.000 yang memblokir anggota, antrean reservasi 2 orang untuk satu judul populer, dan 1 reservasi SIAP yang eksemplarnya ditahan — sehingga setiap KPI dan badge UI terlihat hidup pada jalan pertama, bukan nol semua.
