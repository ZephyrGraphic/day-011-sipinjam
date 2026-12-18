import sys, unittest
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app

TODAY = date(2026, 12, 18)
STAFF = {"id": None, "role": "pustakawan", "member_id": None}

class SipinjamTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.init_db(":memory:")
        self.cat = app.create_category(self.conn, {"code": "FIKSI", "name": "Fiksi"})
        self.book = app.create_book(self.conn, {
            "isbn": "ISBN-1", "title": "Laskar Pelangi", "author": "Andrea Hirata",
            "category_id": self.cat})
        self.book2 = app.create_book(self.conn, {
            "isbn": "ISBN-2", "title": "Bumi Manusia", "author": "Pramoedya Ananta Toer",
            "category_id": self.cat})
        self.copies = [app.add_copy(self.conn, self.book, f"EKS-{i:04d}") for i in range(1, 6)]
        self.copy2 = app.add_copy(self.conn, self.book2, "EKS-1001")
        self.mhs = app.create_member(self.conn, {
            "code": "AGT-001", "full_name": "Dewi", "member_type": "MAHASISWA"})
        self.dosen = app.create_member(self.conn, {
            "code": "AGT-002", "full_name": "Budi", "member_type": "DOSEN"})
        self.umum = app.create_member(self.conn, {
            "code": "AGT-003", "full_name": "Joko", "member_type": "UMUM"})

    def tearDown(self):
        self.conn.close()

    def borrow(self, member, copy_id, offset=0):
        return app.borrow(self.conn, member, copy_id, actor=STAFF,
                          now=TODAY + timedelta(days=offset))

    def test_due_date_per_member_type(self):
        self.assertEqual(self.borrow(self.mhs, self.copies[0])["due_date"],
                         (TODAY + timedelta(days=7)).isoformat())
        self.assertEqual(self.borrow(self.dosen, self.copies[1])["due_date"],
                         (TODAY + timedelta(days=14)).isoformat())

    def test_borrow_by_barcode(self):
        r = app.borrow(self.conn, self.mhs, "eks-0001", actor=STAFF, now=TODAY)
        self.assertTrue(r["code"].startswith("PJM-"))

    def test_member_limit(self):
        for c in self.copies[:3]:
            self.borrow(self.mhs, c)
        with self.assertRaises(ValueError):
            self.borrow(self.mhs, self.copies[3])

    def test_copy_unavailable(self):
        self.borrow(self.mhs, self.copies[0])
        with self.assertRaises(ValueError):
            self.borrow(self.dosen, self.copies[0])

    def test_inactive_member_blocked(self):
        self.conn.execute("UPDATE members SET is_active=0 WHERE id=?", (self.mhs,))
        self.conn.commit()
        with self.assertRaises(ValueError):
            self.borrow(self.mhs, self.copies[0])

    def test_overdue_blocks_new_loan(self):
        self.borrow(self.umum, self.copies[0], offset=-10)  # jatuh tempo 3 hari lalu
        with self.assertRaises(ValueError):
            self.borrow(self.umum, self.copies[1])

    def test_unpaid_fine_blocks_new_loan(self):
        loan = self.borrow(self.mhs, self.copies[0], offset=-10)
        app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)  # terlambat 3 hari
        with self.assertRaises(ValueError):
            self.borrow(self.mhs, self.copies[1])
        app.pay_fine(self.conn, loan["id"], 3000, actor=STAFF)
        self.borrow(self.mhs, self.copies[1])  # setelah lunas boleh lagi

    def test_return_on_time_no_fine(self):
        loan = self.borrow(self.mhs, self.copies[0])
        r = app.return_loan(self.conn, loan["id"], actor=STAFF,
                            now=TODAY + timedelta(days=7))
        self.assertEqual((r["late_days"], r["fine_amount"]), (0, 0))

    def test_return_late_fine_and_cap(self):
        loan = self.borrow(self.mhs, self.copies[0], offset=-100)
        r = app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        self.assertEqual(r["late_days"], 93)
        self.assertEqual(r["fine_amount"], app.FINE_CAP)

    def test_double_return_rejected(self):
        loan = self.borrow(self.mhs, self.copies[0])
        app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        with self.assertRaises(ValueError):
            app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)

    def test_renew_extends_once(self):
        loan = self.borrow(self.mhs, self.copies[0])
        r = app.renew_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        self.assertEqual(r["due_date"], (TODAY + timedelta(days=14)).isoformat())
        with self.assertRaises(ValueError):
            app.renew_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)

    def test_renew_overdue_rejected(self):
        loan = self.borrow(self.mhs, self.copies[0], offset=-8)
        with self.assertRaises(ValueError):
            app.renew_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)

    def test_renew_blocked_by_reservation_queue(self):
        loan = app.borrow(self.conn, self.mhs, self.copy2, actor=STAFF, now=TODAY)
        app.create_reservation(self.conn, self.dosen, self.book2, actor=STAFF, now=TODAY)
        with self.assertRaises(ValueError):
            app.renew_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)

    def test_reservation_when_available_rejected(self):
        with self.assertRaises(ValueError):
            app.create_reservation(self.conn, self.mhs, self.book, actor=STAFF, now=TODAY)

    def test_reservation_duplicate_rejected(self):
        app.borrow(self.conn, self.mhs, self.copy2, actor=STAFF, now=TODAY)
        app.create_reservation(self.conn, self.dosen, self.book2, actor=STAFF, now=TODAY)
        with self.assertRaises(ValueError):
            app.create_reservation(self.conn, self.dosen, self.book2, actor=STAFF, now=TODAY)

    def test_return_promotes_reservation_and_holds_copy(self):
        loan = app.borrow(self.conn, self.mhs, self.copy2, actor=STAFF, now=TODAY)
        app.create_reservation(self.conn, self.dosen, self.book2, actor=STAFF, now=TODAY)
        r = app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        self.assertIsNotNone(r["reservation_ready"])
        status = self.conn.execute("SELECT status FROM copies WHERE id=?",
                                   (self.copy2,)).fetchone()["status"]
        self.assertEqual(status, "DITAHAN")
        with self.assertRaises(ValueError):  # ditahan untuk dosen, bukan umum
            self.borrow(self.umum, self.copy2)
        self.borrow(self.dosen, self.copy2)  # pereservasi boleh mengambil
        res = self.conn.execute("SELECT status FROM reservations").fetchone()["status"]
        self.assertEqual(res, "SELESAI")

    def test_expired_hold_promotes_next_in_queue(self):
        loan = app.borrow(self.conn, self.mhs, self.copy2, actor=STAFF, now=TODAY)
        app.create_reservation(self.conn, self.dosen, self.book2, actor=STAFF, now=TODAY)
        app.create_reservation(self.conn, self.umum, self.book2, actor=STAFF, now=TODAY)
        app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        expired = app.expire_reservations(self.conn, TODAY + timedelta(days=4))
        self.assertEqual(expired, 1)
        rows = self.conn.execute(
            "SELECT member_id,status FROM reservations ORDER BY id").fetchall()
        self.assertEqual([(r["member_id"], r["status"]) for r in rows],
                         [(self.dosen, "BATAL"), (self.umum, "SIAP")])

    def test_pay_fine_partial_and_overpay(self):
        loan = self.borrow(self.mhs, self.copies[0], offset=-10)
        app.return_loan(self.conn, loan["id"], actor=STAFF, now=TODAY)
        r = app.pay_fine(self.conn, loan["id"], 1000, actor=STAFF)
        self.assertEqual(r["outstanding"], 2000)
        with self.assertRaises(ValueError):
            app.pay_fine(self.conn, loan["id"], 2001, actor=STAFF)

    def test_report_lost(self):
        loan = self.borrow(self.mhs, self.copies[0])
        r = app.report_lost(self.conn, loan["id"], actor=STAFF, now=TODAY)
        self.assertEqual(r["fine_amount"], app.LOST_FINE)
        status = self.conn.execute("SELECT status FROM copies WHERE id=?",
                                   (self.copies[0],)).fetchone()["status"]
        self.assertEqual(status, "HILANG")

    def test_duplicate_isbn_barcode_member_code(self):
        with self.assertRaises(ValueError):
            app.create_book(self.conn, {"isbn": "ISBN-1", "title": "X", "author": "Y",
                                        "category_id": self.cat})
        with self.assertRaises(ValueError):
            app.add_copy(self.conn, self.book, "EKS-0001")
        with self.assertRaises(ValueError):
            app.create_member(self.conn, {"code": "AGT-001", "full_name": "Lain",
                                          "member_type": "UMUM"})

    def test_anggota_cannot_borrow_directly(self):
        actor = {"id": None, "role": "anggota", "member_id": self.mhs}
        with self.assertRaises(ValueError):
            app.borrow(self.conn, self.mhs, self.copies[0], actor=actor, now=TODAY)

    def test_anggota_renew_own_only(self):
        loan = self.borrow(self.mhs, self.copies[0])
        other = {"id": None, "role": "anggota", "member_id": self.dosen}
        with self.assertRaises(ValueError):
            app.renew_loan(self.conn, loan["id"], actor=other, now=TODAY)
        own = {"id": None, "role": "anggota", "member_id": self.mhs}
        app.renew_loan(self.conn, loan["id"], actor=own, now=TODAY)

    def test_mark_copy_rusak_and_restore(self):
        app.mark_copy(self.conn, self.copies[0], "RUSAK", actor=STAFF, now=TODAY)
        with self.assertRaises(ValueError):
            self.borrow(self.mhs, self.copies[0])
        app.mark_copy(self.conn, self.copies[0], "TERSEDIA", actor=STAFF, now=TODAY)
        self.borrow(self.mhs, self.copies[0])

    def test_dashboard_counts(self):
        self.borrow(self.mhs, self.copies[0], offset=-10)   # terlambat
        loan = self.borrow(self.dosen, self.copies[1], offset=-20)
        app.return_loan(self.conn, loan["id"], actor=STAFF,
                        now=TODAY - timedelta(days=10))     # tepat waktu (14 hari)
        d = app.dashboard(self.conn, now=TODAY)
        self.assertEqual(d["total_judul"], 2)
        self.assertEqual(d["total_eksemplar"], 6)
        self.assertEqual(d["sedang_dipinjam"], 1)
        self.assertEqual(d["terlambat"], 1)
        self.assertEqual(d["tepat_waktu_persen"], 100.0)
        self.assertEqual(d["anggota_aktif"], 3)

if __name__ == "__main__":
    unittest.main()
