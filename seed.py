"""Seed demo SIPINJAM — tanggal relatif terhadap hari ini agar KPI sirkulasi selalu hidup."""
from datetime import date, timedelta
from app import (hash_password, create_category, create_book, add_copy, create_member,
                 borrow, return_loan, renew_loan, pay_fine, create_reservation)

def d(offset_days):
    return date.today() + timedelta(days=offset_days)

def seed(conn):
    if conn.execute("SELECT id FROM users LIMIT 1").fetchone():
        return
    cats = {}
    for code, name, desc in [
            ("FIKSI", "Fiksi & Sastra", "Novel dan karya sastra Indonesia/dunia"),
            ("SAINTEK", "Sains & Teknologi", "Komputer, data, kecerdasan buatan"),
            ("SEJARAH", "Sejarah", "Sejarah Indonesia dan dunia"),
            ("EKOBIS", "Ekonomi & Bisnis", "Ekonomi, manajemen, pemasaran"),
            ("PENDIDIKAN", "Pendidikan", "Metodologi dan ilmu pendidikan")]:
        cats[code] = create_category(conn, {"code": code, "name": name, "description": desc})

    # (judul, pengarang, penerbit, tahun, kategori, rak, jumlah eksemplar)
    catalog = [
        ("Laskar Pelangi", "Andrea Hirata", "Bentang Pustaka", 2005, "FIKSI", "F-01", 3),
        ("Bumi Manusia", "Pramoedya Ananta Toer", "Lentera Dipantara", 2005, "FIKSI", "F-01", 2),
        ("Cantik Itu Luka", "Eka Kurniawan", "Gramedia Pustaka Utama", 2015, "FIKSI", "F-02", 1),
        ("Negeri 5 Menara", "Ahmad Fuadi", "Gramedia Pustaka Utama", 2009, "FIKSI", "F-02", 2),
        ("Sapiens: Riwayat Singkat Umat Manusia", "Yuval Noah Harari", "KPG", 2017,
         "SEJARAH", "S-01", 2),
        ("Sejarah Indonesia Modern", "M.C. Ricklefs", "Serambi", 2008, "SEJARAH", "S-01", 1),
        ("Algoritma dan Pemrograman", "Rinaldi Munir", "Informatika", 2016,
         "SAINTEK", "T-01", 3),
        ("Basis Data", "Fathansyah", "Informatika", 2018, "SAINTEK", "T-01", 2),
        ("Kecerdasan Buatan", "Sri Kusumadewi", "Graha Ilmu", 2003, "SAINTEK", "T-02", 2),
        ("Pengantar Teori Ekonomi Mikro", "Sadono Sukirno", "Rajawali Pers", 2016,
         "EKOBIS", "E-01", 2),
        ("Manajemen Pemasaran", "Philip Kotler", "Erlangga", 2009, "EKOBIS", "E-01", 1),
        ("Metode Penelitian Pendidikan", "Sugiyono", "Alfabeta", 2019,
         "PENDIDIKAN", "P-01", 2),
    ]
    books, copies = {}, {}
    n = 0
    for i, (title, author, publisher, year, cat, shelf, qty) in enumerate(catalog, 1):
        bid = create_book(conn, {"isbn": f"ISBN-DEMO-{i:03d}", "title": title,
                                 "author": author, "publisher": publisher, "pub_year": year,
                                 "category_id": cats[cat], "shelf": shelf})
        books[title] = bid
        copies[title] = []
        for _ in range(qty):
            n += 1
            copies[title].append(add_copy(conn, bid, f"EKS-{n:04d}"))

    members = {}
    for code, name, mtype, email in [
            ("AGT-001", "Dewi Lestari", "MAHASISWA", "dewi@student.nusaputra.ac.id"),
            ("AGT-002", "Andi Saputra", "MAHASISWA", "andi@student.nusaputra.ac.id"),
            ("AGT-003", "Rina Amelia", "MAHASISWA", "rina@student.nusaputra.ac.id"),
            ("AGT-004", "Dr. Budi Hartono", "DOSEN", "budi.hartono@nusaputra.ac.id"),
            ("AGT-005", "Prof. Maya Kusuma", "DOSEN", "maya.kusuma@nusaputra.ac.id"),
            ("AGT-006", "Joko Prasetyo", "UMUM", "joko.prasetyo@example.id"),
            ("AGT-007", "Sari Wulandari", "UMUM", "sari.wulandari@example.id"),
            ("AGT-008", "Fajar Nugroho", "MAHASISWA", "fajar@student.nusaputra.ac.id")]:
        members[code] = create_member(conn, {"code": code, "full_name": name,
                                             "member_type": mtype, "email": email})
    conn.execute("UPDATE members SET is_active=0 WHERE code='AGT-008'")
    conn.commit()

    staff = {"id": None, "role": "pustakawan"}
    def loan(code, member, title, copy_idx, loan_offset):
        return borrow(conn, members[member], copies[title][copy_idx],
                      actor=staff, now=d(loan_offset), code=code)["id"]

    # Riwayat kembali tepat waktu
    l1 = loan("PJM-1001", "AGT-001", "Laskar Pelangi", 0, -20)
    return_loan(conn, l1, actor=staff, now=d(-14))
    # Kembali terlambat 3 hari, denda lunas
    l2 = loan("PJM-1002", "AGT-002", "Algoritma dan Pemrograman", 0, -18)
    return_loan(conn, l2, actor=staff, now=d(-8))
    pay_fine(conn, l2, 3000, actor=staff)
    # Kembali terlambat 3 hari, denda baru dibayar sebagian (sisa Rp2.000)
    l3 = loan("PJM-1003", "AGT-003", "Basis Data", 0, -16)
    return_loan(conn, l3, actor=staff, now=d(-6))
    pay_fine(conn, l3, 1000, actor=staff)
    # Dosen kembali tepat waktu (masa pinjam 14 hari)
    l10 = loan("PJM-1010", "AGT-004", "Algoritma dan Pemrograman", 1, -25)
    return_loan(conn, l10, actor=staff, now=d(-12))
    # Umum kembali terlambat, denda lunas
    l11 = loan("PJM-1011", "AGT-006", "Sapiens: Riwayat Singkat Umat Manusia", 1, -30)
    return_loan(conn, l11, actor=staff, now=d(-20))
    pay_fine(conn, l11, 3000, actor=staff)

    # Aktif: dosen, jatuh tempo 2 hari lagi
    loan("PJM-1004", "AGT-004", "Sapiens: Riwayat Singkat Umat Manusia", 0, -12)
    # Aktif: satu-satunya eksemplar Cantik Itu Luka -> antrean reservasi
    loan("PJM-1005", "AGT-001", "Cantik Itu Luka", 0, -5)
    create_reservation(conn, members["AGT-002"], books["Cantik Itu Luka"],
                       actor=staff, now=d(-3))
    create_reservation(conn, members["AGT-007"], books["Cantik Itu Luka"],
                       actor=staff, now=d(-2))
    # Aktif terlambat 5 hari (umum, masa pinjam 7 hari)
    loan("PJM-1006", "AGT-006", "Negeri 5 Menara", 0, -12)
    # Aktif dan sudah diperpanjang 1x
    l7 = loan("PJM-1007", "AGT-002", "Laskar Pelangi", 1, -3)
    renew_loan(conn, l7, actor=staff, now=d(-2))
    # Aktif lain-lain
    loan("PJM-1008", "AGT-007", "Manajemen Pemasaran", 0, -2)
    loan("PJM-1009", "AGT-001", "Metode Penelitian Pendidikan", 0, -1)
    loan("PJM-1012", "AGT-005", "Kecerdasan Buatan", 0, -6)
    # Reservasi SIAP: buku dikembalikan kemarin, eksemplar ditahan untuk Andi
    l13 = loan("PJM-1013", "AGT-005", "Sejarah Indonesia Modern", 0, -8)
    create_reservation(conn, members["AGT-002"], books["Sejarah Indonesia Modern"],
                       actor=staff, now=d(-3))
    return_loan(conn, l13, actor=staff, now=d(-1))

    for username, pw, name, role, member_code in [
            ("admin", "admin123", "Admin Perpustakaan", "admin", None),
            ("pustakawan", "pustakawan123", "Sinta Dewi (Pustakawan)", "pustakawan", None),
            ("anggota", "anggota123", "Dewi Lestari", "anggota", "AGT-001"),
            ("viewer", "viewer123", "Pengamat", "viewer", None)]:
        conn.execute(
            "INSERT INTO users(username,password_hash,full_name,role,member_id)"
            " VALUES(?,?,?,?,?)",
            (username, hash_password(pw), name, role,
             members[member_code] if member_code else None))
    conn.commit()
