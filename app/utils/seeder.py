import os
from app import db


def init_db_and_seed():
    # Pastikan seluruh model terimpor sebelum pembuatan tabel
    from app.models.user import User, AppSetting
    from app.models.siswa import Siswa  # noqa: F401
    from app.models.record import RecordsPoin, RecordsTahsin, RecordsTahfidz  # noqa: F401

    db.create_all()

    try:
        # Buat akun admin awal hanya jika belum ada akun dengan role 'admin'
        if not User.query.filter_by(role='admin').first():
            default_username = os.getenv('ADMIN_USERNAME', 'admin').strip() or 'admin'
            default_password = os.getenv('ADMIN_PASSWORD', 'admin').strip() or 'admin'

            admin_user = User(
                username=default_username,
                role='admin',
                nama='Administrator SDIT',
                kelas='-',
                status='Aktif'
            )
            admin_user.set_password(default_password)
            db.session.add(admin_user)

        # Inisialisasi pengaturan akademik awal jika belum tersedia
        default_settings = {
            'tahun_ajaran': '2026/2027',
            'semester': 'Ganjil',
        }
        for key, val in default_settings.items():
            if not AppSetting.query.filter_by(key=key).first():
                db.session.add(AppSetting(key=key, value=val))

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise