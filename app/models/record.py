from sqlalchemy.orm import declared_attr
from app import db


class _BaseRecordMixin:
    """Kolom & helper bersama untuk riwayat setoran Tahsin dan Tahfidz."""
    id = db.Column(db.Integer, primary_key=True)

    @declared_attr
    def siswa_id(cls):
        return db.Column(
            db.String(50),
            db.ForeignKey('siswa.id', ondelete='CASCADE'),
            nullable=False,
            index=True
        )

    tanggal = db.Column(db.String(50), nullable=False)
    catatan = db.Column(db.Text, nullable=True)
    ceklist_guru = db.Column(db.Boolean, default=True)
    ceklist_ortu = db.Column(db.Boolean, default=False)
    catatan_ortu = db.Column(db.Text, nullable=True)
    penilai = db.Column(db.String(100), nullable=True)
    grade = db.Column(db.String(5), nullable=True, default='A')
    nilai = db.Column(db.Integer, nullable=True, default=100)
    status_lulus = db.Column(db.String(20), nullable=True, default='Lulus')

    def _base_dict(self):
        grade_clean = (self.grade or 'A').strip().upper()
        default_status = 'Lulus' if grade_clean in ('A', 'B+', 'B') else 'Tidak Lulus'
        return {
            "id": self.id,
            "siswa_id": self.siswa_id,
            "tanggal": self.tanggal,
            "catatan": self.catatan or "",
            "ceklist_guru": bool(self.ceklist_guru),
            "ceklist_ortu": bool(self.ceklist_ortu),
            "catatan_ortu": self.catatan_ortu or "",
            "penilai": self.penilai or "",
            "grade": grade_clean,
            "nilai": self.nilai if self.nilai is not None else 100,
            "status_lulus": self.status_lulus or default_status
        }

    def __getitem__(self, key):
        return getattr(self, key)


class RecordsPoin(db.Model):
    __tablename__ = 'records_poin'
    id = db.Column(db.Integer, primary_key=True)
    siswa_id = db.Column(
        db.String(50),
        db.ForeignKey('siswa.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    tanggal = db.Column(db.String(50), nullable=False)
    kategori = db.Column(db.String(50), nullable=False)
    deskripsi = db.Column(db.String(255), nullable=False)
    poin = db.Column(db.Integer, nullable=False)
    pencatat = db.Column(db.String(100), nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "siswa_id": self.siswa_id,
            "tanggal": self.tanggal,
            "kategori": self.kategori,
            "deskripsi": self.deskripsi,
            "poin": self.poin,
            "pencatat": self.pencatat or ""
        }

    def __getitem__(self, key):
        return getattr(self, key)


class RecordsTahsin(_BaseRecordMixin, db.Model):
    __tablename__ = 'records_tahsin'
    halaman_akhir = db.Column(db.String(150), nullable=False)

    @property
    def materi(self):
        return self.halaman_akhir

    def to_dict(self):
        data = self._base_dict()
        data["halaman_akhir"] = self.halaman_akhir
        return data


class RecordsTahfidz(_BaseRecordMixin, db.Model):
    __tablename__ = 'records_tahfidz'
    hafalan_terakhir = db.Column(db.String(150), nullable=False)

    @property
    def materi(self):
        return self.hafalan_terakhir

    def to_dict(self):
        data = self._base_dict()
        data["hafalan_terakhir"] = self.hafalan_terakhir
        return data