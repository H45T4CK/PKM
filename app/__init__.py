from datetime import date, datetime
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask.json.provider import DefaultJSONProvider
from app.config import Config

db = SQLAlchemy()


class CustomJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if hasattr(obj, 'to_dict') and callable(obj.to_dict):
            return obj.to_dict()
        return super().default(obj)


def format_date_dmy(value):
    """Format objek date, datetime, atau string tanggal menjadi DD-MM-YYYY."""
    if not value:
        return '-'
    if isinstance(value, (datetime, date)):
        return value.strftime('%d-%m-%Y')

    text = str(value).strip()
    if not text or text == '-':
        return '-'

    date_part = text.split(' ')[0].split('T')[0]
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(date_part, fmt).strftime('%d-%m-%Y')
        except ValueError:
            continue

    return text


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.json = CustomJSONProvider(app)

    db.init_app(app)

    # Registrasi filter kustom Jinja2
    app.jinja_env.filters['date_dmy'] = format_date_dmy

    # Menyediakan Tahun Ajaran & Semester aktif ke seluruh template HTML
    @app.context_processor
    def inject_tahun_ajaran():
        from app.models.user import AppSetting
        ta, sem = '2026/2027', 'Ganjil'
        try:
            rows = AppSetting.query.filter(
                AppSetting.key.in_(['tahun_ajaran', 'semester'])
            ).all()
            settings = {r.key: r.value for r in rows}
            ta = settings.get('tahun_ajaran', ta)
            sem = settings.get('semester', sem)
        except Exception:
            pass

        return dict(
            tahun_ajaran=ta,
            semester=sem,
            tahun_ajaran_full=f"Tahun Ajaran {ta} – Semester {sem}"
        )

    # Header keamanan HTTP ringan untuk perlindungan browser
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return response

    # Bersihkan transaksi database yang gagal agar tidak mengunci request berikutnya
    @app.errorhandler(500)
    def handle_internal_error(error):
        db.session.rollback()
        return "Terjadi kesalahan internal pada server. Silakan muat ulang halaman.", 500

    # Registrasi seluruh Blueprint
    from app.routes.auth import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.guru import guru_bp
    from app.routes.ortu import ortu_bp
    from app.routes.export import export_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(guru_bp)
    app.register_blueprint(ortu_bp)
    app.register_blueprint(export_bp)

    with app.app_context():
        from app.utils.seeder import init_db_and_seed
        init_db_and_seed()

    return app