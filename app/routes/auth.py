from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from app.models.user import User
from app.models.siswa import Siswa
from app import db

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/')
def index():
    role = session.get('role')
    if role == 'admin':
        return redirect(url_for('admin.dashboard_admin'))
    elif role == 'guru':
        return redirect(url_for('guru.dashboard'))
    elif role == 'ortu':
        return redirect(url_for('ortu.dashboard'))
    return redirect(url_for('auth.login'))


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        if not username or not password:
            flash('Username dan Password wajib diisi!', 'danger')
            return render_template('auth/login.html')

        # 1. Login langsung via tabel User (Admin, Guru, atau Wali yang sudah punya akun)
        user = User.query.filter(db.func.lower(User.username) == username.lower()).first()

        if user and user.check_password(password):
            if user.status == 'Tidak Aktif':
                flash('Akun Anda telah dinonaktifkan! Hubungi Administrator.', 'danger')
                return render_template('auth/login.html')

            session.clear()
            session.permanent = True
            session['user_id'] = user.id
            session['user'] = user.nama or user.username
            session['username'] = user.username
            session['role'] = user.role
            session['kelas'] = user.kelas or '-'

            flash(f'Ahlan wa Sahlan, {session["user"]}!', 'success')

            if user.role == 'admin':
                return redirect(url_for('admin.dashboard_admin'))
            elif user.role == 'guru':
                return redirect(url_for('guru.dashboard'))
            elif user.role == 'ortu':
                siswa = Siswa.query.filter(
                    (Siswa.user_id_ortu == user.id) |
                    (db.func.lower(Siswa.nama) == user.username.lower())
                ).first()
                if siswa:
                    session['siswa_id'] = siswa.id
                    session['kelas'] = siswa.kelas
                return redirect(url_for('ortu.dashboard'))

        # 2. Fallback login Wali via nama lengkap atau kombinasi 2 kata nama siswa
        from app.routes.guru import extract_username_siswa, generate_unique_ortu_username

        siswa = Siswa.query.filter(
            db.func.lower(Siswa.nama) == username.lower()
        ).first()

        if not siswa:
            for s_cand in Siswa.query.all():
                if extract_username_siswa(s_cand.nama) == username.lower():
                    siswa = s_cand
                    break

        if siswa:
            ortu = User.query.get(siswa.user_id_ortu) if siswa.user_id_ortu else None
            if not ortu:
                ortu = User.query.filter(
                    (db.func.lower(User.username) == username.lower()) &
                    (User.role == 'ortu')
                ).first()

            # Hanya izinkan default NISN jika akun wali belum pernah dibuat
            if ortu:
                valid_pass = ortu.check_password(password)
            else:
                valid_pass = (password == siswa.id)

            if valid_pass:
                # Buat akun wali otomatis saat pertama kali login memakai NISN
                if not ortu:
                    uname_baru = generate_unique_ortu_username(siswa.nama, siswa.id)
                    ortu = User(
                        username=uname_baru,
                        role='ortu',
                        nama=f"Wali {siswa.nama}",
                        kelas=siswa.kelas,
                        status='Aktif'
                    )
                    ortu.set_password(password)
                    db.session.add(ortu)
                    db.session.flush()
                    siswa.user_id_ortu = ortu.id
                    db.session.commit()

                if ortu.status == 'Tidak Aktif':
                    flash('Akun murid/wali ini telah dinonaktifkan!', 'danger')
                    return render_template('auth/login.html')

                session.clear()
                session.permanent = True
                session['user_id'] = ortu.id
                session['user'] = ortu.nama
                session['username'] = ortu.username
                session['role'] = 'ortu'
                session['kelas'] = siswa.kelas
                session['siswa_id'] = siswa.id

                flash(f'Ahlan wa Sahlan, {session["user"]}!', 'success')
                return redirect(url_for('ortu.dashboard'))

        flash('Username atau Password yang Anda masukkan salah!', 'danger')
    return render_template('auth/login.html')


@auth_bp.route('/logout')
def logout():
    session.clear()
    flash('Anda telah berhasil keluar dari sistem.', 'info')
    return redirect(url_for('auth.login'))