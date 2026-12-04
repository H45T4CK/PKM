from app import db

PREDIKAT_LABELS = {
    'A': 'Sangat Baik (Mumtaz)',
    'B+': 'Baik Sekali (Jayyid Jiddan)',
    'B': 'Baik (Jayyid)',
    'C': 'Perlu Bimbingan (Maqbul)',
    '-': 'Belum Dinilai'
}

GRADE_WEIGHTS = {'A': 4.0, 'B+': 3.0, 'B': 2.0, 'C': 1.0}
GRADE_SCORES = {'A': 100, 'B+': 88, 'B': 78, 'C': 60}


class Siswa(db.Model):
    __tablename__ = 'siswa'
    id = db.Column(db.String(50), primary_key=True)
    nama = db.Column(db.String(150), nullable=False)
    kelas = db.Column(db.String(50), nullable=False)
    poin = db.Column(db.Integer, default=0)
    user_id_ortu = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    status = db.Column(db.String(20), default='Aktif')

    catatan = db.relationship('RecordsPoin', backref='siswa', lazy=True, cascade="all, delete-orphan", order_by="RecordsPoin.id.asc()")
    tahsin = db.relationship('RecordsTahsin', backref='siswa', lazy=True, cascade="all, delete-orphan", order_by="RecordsTahsin.id.asc()")
    tahfidz = db.relationship('RecordsTahfidz', backref='siswa', lazy=True, cascade="all, delete-orphan", order_by="RecordsTahfidz.id.asc()")

    @property
    def status_clean(self):
        return self.status or 'Aktif'

    @property
    def ortu_username(self):
        return self.ortu.username if self.ortu else self.nama

    @staticmethod
    def get_predikat_desc(grade):
        g = str(grade).strip().upper() if grade else '-'
        return PREDIKAT_LABELS.get(g, 'Belum Dinilai')

    @staticmethod
    def _normalize_grade(rec):
        g = getattr(rec, 'grade', None)
        if g:
            return str(g).strip().upper()
        nilai = getattr(rec, 'nilai', None)
        if nilai is not None:
            if nilai >= 90:
                return 'A'
            if nilai >= 80:
                return 'B+'
            if nilai >= 70:
                return 'B'
            return 'C'
        return 'B'

    @classmethod
    def _extract_grades(cls, records):
        return [
            cls._normalize_grade(r)
            for r in records
            if getattr(r, 'grade', None) or getattr(r, 'nilai', None) is not None
        ]

    @classmethod
    def _calc_grade_from_records(cls, records):
        grades = cls._extract_grades(records)
        if not grades:
            return '-'
        # Aturan kelulusan: mendapat grade C sebanyak >= 4 kali otomatis berpredikat C (Tidak Lulus)
        if grades.count('C') >= 4:
            return 'C'
        avg = sum(GRADE_WEIGHTS.get(g, 1.0) for g in grades) / len(grades)
        if avg >= 3.5:
            return 'A'
        if avg >= 2.5:
            return 'B+'
        if avg >= 1.5:
            return 'B'
        return 'C'

    @staticmethod
    def _grade_to_status(grade):
        if grade in ('A', 'B+', 'B'):
            return 'Lulus'
        if grade == 'C':
            return 'Tidak Lulus'
        return 'Belum Dinilai'

    @property
    def jumlah_c_tahsin(self):
        return self._extract_grades(self.tahsin).count('C')

    @property
    def jumlah_c_tahfidz(self):
        return self._extract_grades(self.tahfidz).count('C')

    @property
    def jumlah_c(self):
        return self._extract_grades(list(self.tahsin) + list(self.tahfidz)).count('C')

    @property
    def grade_tahsin(self):
        return self._calc_grade_from_records(self.tahsin)

    @property
    def predikat_tahsin_desc(self):
        return self.get_predikat_desc(self.grade_tahsin)

    @property
    def status_lulus_tahsin(self):
        return self._grade_to_status(self.grade_tahsin)

    @property
    def rata_rata_tahsin(self):
        return GRADE_SCORES.get(self.grade_tahsin)

    @property
    def grade_tahfidz(self):
        return self._calc_grade_from_records(self.tahfidz)

    @property
    def predikat_tahfidz_desc(self):
        return self.get_predikat_desc(self.grade_tahfidz)

    @property
    def status_lulus_tahfidz(self):
        return self._grade_to_status(self.grade_tahfidz)

    @property
    def rata_rata_tahfidz(self):
        return GRADE_SCORES.get(self.grade_tahfidz)

    @property
    def grade_rata_rata(self):
        return self._calc_grade_from_records(list(self.tahsin) + list(self.tahfidz))

    @property
    def predikat_rata_rata_desc(self):
        return self.get_predikat_desc(self.grade_rata_rata)

    @property
    def status_kelulusan_rata_rata(self):
        return self._grade_to_status(self.grade_rata_rata)

    @property
    def rata_rata_nilai(self):
        return GRADE_SCORES.get(self.grade_rata_rata)

    @staticmethod
    def _format_date(d_str):
        if not d_str:
            return "-"
        s = str(d_str).strip()
        if len(s) >= 10 and s[4] == '-' and s[7] == '-':
            return f"{s[8:10]}/{s[5:7]}/{s[0:4]}"
        return s

    @staticmethod
    def _date_sort_key(d_str):
        """Mengubah tanggal DD/MM/YYYY atau YYYY-MM-DD menjadi tuple (YYYY, MM, DD) untuk pengurutan."""
        s = str(d_str or '').strip()
        try:
            if len(s) >= 10 and s[2] == '/' and s[5] == '/':
                return (int(s[6:10]), int(s[3:5]), int(s[0:2]))
            if len(s) >= 10 and s[4] == '-' and s[7] == '-':
                return (int(s[0:4]), int(s[5:7]), int(s[8:10]))
        except ValueError:
            pass
        return (0, 0, 0)

    def _serialize_record(self, rec, jenis, default_catatan=""):
        g = self._normalize_grade(rec)
        materi = rec.halaman_akhir if jenis == "Tahsin" else rec.hafalan_terakhir
        return {
            "id": rec.id,
            "jenis": jenis,
            "tanggal": self._format_date(rec.tanggal),
            "materi": materi,
            "grade": g,
            "predikat": self.get_predikat_desc(g),
            "nilai": rec.nilai if rec.nilai is not None else 100,
            "status_lulus": 'Lulus' if g in ('A', 'B+', 'B') else 'Tidak Lulus',
            "catatan": rec.catatan or default_catatan,
            "penilai": rec.penilai or ("Musyrif" if default_catatan else ""),
            "ceklist_ortu": bool(rec.ceklist_ortu),
            "catatan_ortu": rec.catatan_ortu or ""
        }

    @property
    def latest_tahsin(self):
        return self._serialize_record(self.tahsin[-1], "Tahsin") if self.tahsin else None

    @property
    def latest_tahfidz(self):
        return self._serialize_record(self.tahfidz[-1], "Tahfidz") if self.tahfidz else None

    @property
    def latest_setoran(self):
        t_latest = self.latest_tahsin
        f_latest = self.latest_tahfidz
        if not t_latest:
            return f_latest
        if not f_latest:
            return t_latest
        f_key = (self._date_sort_key(f_latest['tanggal']), f_latest['id'])
        t_key = (self._date_sort_key(t_latest['tanggal']), t_latest['id'])
        return f_latest if f_key >= t_key else t_latest

    @property
    def riwayat_capaian_tahsin(self):
        return [
            self._serialize_record(t, "Tahsin", "Fasih, makharijul huruf & hukum tajwid sangat baik.")
            for t in self.tahsin
        ]

    @property
    def riwayat_capaian_tahfidz(self):
        return [
            self._serialize_record(f, "Tahfidz", "Hafalan lancar, mutqin, dan tartil.")
            for f in self.tahfidz
        ]

    @property
    def riwayat_grade(self):
        items = []
        for t in self.tahsin:
            g = self._normalize_grade(t)
            items.append({
                "jenis": "Tahsin",
                "tanggal": self._format_date(t.tanggal),
                "materi": t.halaman_akhir,
                "grade": g,
                "predikat": self.get_predikat_desc(g),
                "status_lulus": 'Lulus' if g in ('A', 'B+', 'B') else 'Tidak Lulus',
                "id": t.id
            })
        for f in self.tahfidz:
            g = self._normalize_grade(f)
            items.append({
                "jenis": "Tahfidz",
                "tanggal": self._format_date(f.tanggal),
                "materi": f.hafalan_terakhir,
                "grade": g,
                "predikat": self.get_predikat_desc(g),
                "status_lulus": 'Lulus' if g in ('A', 'B+', 'B') else 'Tidak Lulus',
                "id": f.id
            })
        items.sort(key=lambda x: (self._date_sort_key(x['tanggal']), x['id']), reverse=True)
        return items

    @property
    def has_catatan_ortu(self):
        return any(bool(t.catatan_ortu) for t in self.tahsin) or any(bool(f.catatan_ortu) for f in self.tahfidz)

    @property
    def has_paraf_ortu(self):
        return any(bool(t.ceklist_ortu) for t in self.tahsin) or any(bool(f.ceklist_ortu) for f in self.tahfidz)

    @property
    def total_catatan_ortu(self):
        return sum(1 for t in self.tahsin if t.catatan_ortu) + sum(1 for f in self.tahfidz if f.catatan_ortu)

    def to_dict(self):
        return {
            "id": self.id,
            "nama": self.nama,
            "kelas": self.kelas,
            "poin": self.poin,
            "status": self.status_clean,
            "jumlah_c": self.jumlah_c,
            "grade_tahsin": self.grade_tahsin,
            "predikat_tahsin": self.predikat_tahsin_desc,
            "status_lulus_tahsin": self.status_lulus_tahsin,
            "grade_tahfidz": self.grade_tahfidz,
            "predikat_tahfidz": self.predikat_tahfidz_desc,
            "status_lulus_tahfidz": self.status_lulus_tahfidz,
            "grade_rata_rata": self.grade_rata_rata,
            "predikat_rata_rata": self.predikat_rata_rata_desc,
            "status_lulus": self.status_kelulusan_rata_rata,
            "catatan": [c.to_dict() for c in self.catatan],
            "tahsin": [t.to_dict() for t in self.tahsin],
            "tahfidz": [f.to_dict() for f in self.tahfidz]
        }

    def __getitem__(self, key):
        special_map = {
            'catatan': lambda: [c.to_dict() for c in self.catatan],
            'tahsin': lambda: [t.to_dict() for t in self.tahsin],
            'tahfidz': lambda: [f.to_dict() for f in self.tahfidz],
            'status': lambda: self.status_clean,
        }
        if key in special_map:
            return special_map[key]()
        return getattr(self, key)