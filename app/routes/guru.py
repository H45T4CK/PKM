from flask import Blueprint, render_template, request, redirect, url_for, session, flash, send_file
from app.models.siswa import Siswa, PREDIKAT_LABELS
from app.models.user import User, AppSetting
from app.models.record import RecordsTahsin, RecordsTahfidz
from app import db
from app.utils.decorators import role_required
from datetime import datetime, timezone, timedelta
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.worksheet.datavalidation import DataValidation
import io, os, re

try:
    from zoneinfo import ZoneInfo
    WIB = ZoneInfo("Asia/Jakarta")
except Exception:
    WIB = timezone(timedelta(hours=7))

guru_bp = Blueprint('guru', __name__)

GRADE_MAP = {
    'A': (100, 'Lulus'),
    'B+': (88, 'Lulus'),
    'B': (78, 'Lulus'),
    'C': (60, 'Tidak Lulus')
}


def _now_wib():
    return datetime.now(WIB)


def _get_guru_classes():
    """Mengambil daftar kelas binaan guru yang sedang login dalam huruf kapital."""
    guru_kelas_str = session.get('kelas', '').strip()
    return [
        c.strip().upper()
        for c in guru_kelas_str.replace('/', ',').replace(';', ',').split(',')
        if c.strip() and c.strip() != '-'
    ]


def _is_kelas_allowed(kelas):
    """Memastikan murid berada di dalam kelas binaan guru yang sedang login."""
    guru_classes = _get_guru_classes()
    if not guru_classes:
        return True
    return (kelas or '').strip().upper() in guru_classes


def extract_username_siswa(nama):
    """Mengambil gabungan kata pertama dan kedua (huruf kecil tanpa spasi).
    Contoh: 'Ahmad Rasyid' -> 'ahmadrasyid', 'Azzam' -> 'azzam'.
    """
    if not nama:
        return 'murid'
    words = [
        re.sub(r'[^a-zA-Z0-9]', '', w).lower()
        for w in str(nama).split()
        if re.sub(r'[^a-zA-Z0-9]', '', w)
    ]
    if len(words) >= 2:
        return f"{words[0]}{words[1]}"
    if len(words) == 1:
        return words[0]
    return 'murid'


def generate_unique_ortu_username(nama, custom_id=''):
    words = [
        re.sub(r'[^a-zA-Z0-9]', '', w).lower()
        for w in str(nama or '').split()
        if re.sub(r'[^a-zA-Z0-9]', '', w)
    ]
    base_username = extract_username_siswa(nama)

    # Bersihkan akun 'ortu' yatim (tidak punya data siswa) yang memakai base_username atau turunannya
    orphan_candidates = User.query.filter(
        User.role == 'ortu',
        (db.func.lower(User.username) == base_username) |
        (db.func.lower(User.username).like(f"{base_username}_%"))
    ).all()
    for u in orphan_candidates:
        if len(u.siswa_binaan) == 0:
            db.session.delete(u)
    db.session.flush()

    if not User.query.filter(db.func.lower(User.username) == base_username).first():
        return base_username

    if len(words) >= 3:
        three_words = f"{words[0]}{words[1]}{words[2]}"
        if not User.query.filter(db.func.lower(User.username) == three_words).first():
            return three_words

    clean_id_suffix = re.sub(r'[^a-zA-Z0-9]', '', str(custom_id)).lower()
    if clean_id_suffix:
        suffix = clean_id_suffix[-3:] if len(clean_id_suffix) >= 3 else clean_id_suffix
        cand = f"{base_username}_{suffix}"
        if not User.query.filter(db.func.lower(User.username) == cand).first():
            return cand

    counter = 1
    while True:
        cand = f"{base_username}_{counter}"
        if not User.query.filter(db.func.lower(User.username) == cand).first():
            return cand
        counter += 1


def calc_class_avg_grade(grade_list):
    weights_map = {'A': 4.0, 'B+': 3.0, 'B': 2.0, 'C': 1.0}
    valid = [weights_map[g] for g in grade_list if g in weights_map]
    if not valid:
        return '-', 'Belum Ada Penilaian'
    avg = sum(valid) / len(valid)
    if avg >= 3.5:
        g = 'A'
    elif avg >= 2.5:
        g = 'B+'
    elif avg >= 1.5:
        g = 'B'
    else:
        g = 'C'
    return g, PREDIKAT_LABELS.get(g, '-')


def _build_penilaian_data(form_data, field_materi):
    """Menyeragamkan parsing form penilaian Tahsin dan Tahfidz."""
    juz_pilihan = form_data.get('juz', '').strip()
    materi_raw = form_data.get(field_materi, '-').strip() or '-'
    if juz_pilihan and not materi_raw.lower().startswith(juz_pilihan.lower()):
        materi_final = f"{juz_pilihan} - {materi_raw}"
    else:
        materi_final = materi_raw

    grade_raw = form_data.get('grade', 'A').strip()
    grade = 'B+' if grade_raw.upper() == 'B+' else grade_raw.upper()
    default_nilai, _ = GRADE_MAP.get(grade, (100, 'Lulus'))
    status_lulus = 'Lulus' if grade in ['A', 'B+', 'B'] else 'Tidak Lulus'

    tgl_raw = form_data.get('tanggal') or ''
    if len(tgl_raw) >= 10 and tgl_raw[4] == '-' and tgl_raw[7] == '-':
        tgl_simpan = f"{tgl_raw[8:10]}/{tgl_raw[5:7]}/{tgl_raw[0:4]}"
    elif tgl_raw:
        tgl_simpan = tgl_raw
    else:
        tgl_simpan = _now_wib().strftime("%d/%m/%Y")

    return {
        'materi': materi_final,
        'grade': grade,
        'nilai': default_nilai,
        'status_lulus': status_lulus,
        'tanggal': tgl_simpan,
        'catatan': form_data.get('catatan', '').strip(),
        'ceklist_ortu': bool(form_data.get('ceklist_ortu')),
        'penilai': session.get('user', 'Musyrif')
    }


@guru_bp.route('/dashboard_guru')
@role_required('guru')
def dashboard():
    q = request.args.get('q', '').strip().lower()
    kelas_filter = request.args.get('kelas_filter', '').strip()
    status_filter = request.args.get('status_filter', '').strip()

    query = Siswa.query
    guru_classes = _get_guru_classes()

    if kelas_filter and kelas_filter.lower() != 'all':
        query = query.filter(db.func.upper(Siswa.kelas) == kelas_filter.upper())
    elif guru_classes:
        query = query.filter(db.func.upper(Siswa.kelas).in_(guru_classes))

    if status_filter and status_filter.lower() != 'all':
        query = query.filter(db.func.lower(Siswa.status) == status_filter.lower())

    if q:
        query = query.filter(
            (db.func.lower(Siswa.nama).contains(q)) |
            (db.func.lower(Siswa.id).contains(q)) |
            (db.func.lower(Siswa.kelas).contains(q))
        )

    siswa_list = query.all()

    all_classes = guru_classes if guru_classes else [c[0].upper() for c in db.session.query(Siswa.kelas).distinct().all() if c[0]]
    all_classes = sorted(list(set(all_classes)))

    siswa_ids = [s.id for s in siswa_list]
    if siswa_ids:
        tahfidz_records = RecordsTahfidz.query.filter(RecordsTahfidz.siswa_id.in_(siswa_ids)).all()
        tahsin_records = RecordsTahsin.query.filter(RecordsTahsin.siswa_id.in_(siswa_ids)).all()
    else:
        tahfidz_records = []
        tahsin_records = []

    grade_distribution = {'A': 0, 'B+': 0, 'B': 0, 'C': 0}
    tahsin_grades = []
    tahfidz_grades = []
    overall_grades = []
    lulus_cnt = 0
    belum_cnt = 0

    for s in siswa_list:
        if s.grade_tahsin != '-':
            tahsin_grades.append(s.grade_tahsin)
        if s.grade_tahfidz != '-':
            tahfidz_grades.append(s.grade_tahfidz)

        g = s.grade_rata_rata
        if g != '-':
            overall_grades.append(g)
            if s.status_kelulusan_rata_rata == 'Lulus':
                lulus_cnt += 1
            else:
                belum_cnt += 1

        if g in grade_distribution:
            grade_distribution[g] += 1
        elif g in ['D', 'E']:
            grade_distribution['C'] += 1

    class_grade_tahsin, class_desc_tahsin = calc_class_avg_grade(tahsin_grades)
    class_grade_tahfidz, class_desc_tahfidz = calc_class_avg_grade(tahfidz_grades)
    class_grade_overall, class_desc_overall = calc_class_avg_grade(overall_grades)

    return render_template(
        'guru/dashboard_guru.html',
        siswa_list=siswa_list,
        now_date=_now_wib().strftime("%Y-%m-%d"),
        total_tahfidz_rec=len(tahfidz_records),
        total_tahsin_rec=len(tahsin_records),
        tahsin_assessed_cnt=len(tahsin_grades),
        tahfidz_assessed_cnt=len(tahfidz_grades),
        class_grade_tahsin=class_grade_tahsin,
        class_desc_tahsin=class_desc_tahsin,
        class_grade_tahfidz=class_grade_tahfidz,
        class_desc_tahfidz=class_desc_tahfidz,
        class_grade_overall=class_grade_overall,
        class_desc_overall=class_desc_overall,
        lulus_cnt=lulus_cnt,
        belum_cnt=belum_cnt,
        guru_classes=guru_classes,
        all_classes=all_classes,
        active_kelas_filter=kelas_filter,
        active_status_filter=status_filter,
        grade_dist=grade_distribution
    )


# =========================================================================
# MANAJEMEN DATA MURID OLEH GURU / MUSYRIF
# =========================================================================

@guru_bp.route('/tambah_siswa', methods=['POST'])
@role_required('guru')
def tambah_siswa():
    nama = request.form.get('nama', '').strip()
    custom_id = request.form.get('nisn', '').strip()
    status = request.form.get('status', 'Aktif')

    if not nama:
        flash('Nama murid wajib diisi!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    guru_classes = _get_guru_classes()
    kelas_pilihan = request.form.get('kelas', '').strip().upper()
    if not kelas_pilihan:
        kelas_pilihan = guru_classes[0] if guru_classes else '1A'

    if not _is_kelas_allowed(kelas_pilihan):
        flash(f'Anda tidak memiliki akses menambahkan murid pada kelas {kelas_pilihan}!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    if not custom_id:
        idx = Siswa.query.count() + 1
        custom_id = f"S{idx:03d}"
        while Siswa.query.get(custom_id):
            idx += 1
            custom_id = f"S{idx:03d}"
    elif Siswa.query.get(custom_id):
        flash(f'NISN / ID "{custom_id}" sudah terdaftar pada murid lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    try:
        user_cand = generate_unique_ortu_username(nama, custom_id)

        ortu = User(username=user_cand, role='ortu', nama=f"Wali {nama}", kelas=kelas_pilihan, status=status)
        ortu.set_password(custom_id)
        db.session.add(ortu)
        db.session.flush()

        new_siswa = Siswa(id=custom_id, nama=nama, kelas=kelas_pilihan, poin=0, status=status, user_id_ortu=ortu.id)
        db.session.add(new_siswa)
        db.session.commit()

        flash(f'Data murid {nama} berhasil ditambahkan! (Username login: {user_cand}, Password: {custom_id})', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal menambahkan data murid: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/edit_siswa/<id_siswa>', methods=['POST'])
@role_required('guru')
def edit_siswa(id_siswa):
    siswa = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin mengubah data murid dari kelas lain!', 'danger')
        return redirect(url_for('guru.dashboard'))

    nama = request.form.get('nama', '').strip()
    username = request.form.get('username', '').strip()
    kelas = request.form.get('kelas', '').strip().upper()
    status = request.form.get('status', 'Aktif')

    if not nama or not username:
        flash('Nama dan Username murid tidak boleh kosong!', 'danger')
        return redirect(url_for('guru.dashboard'))

    if not _is_kelas_allowed(kelas):
        flash(f'Kelas tujuan "{kelas}" berada di luar kelas binaan Anda!', 'danger')
        return redirect(url_for('guru.dashboard'))

    ortu = User.query.get(siswa.user_id_ortu) if siswa.user_id_ortu else None
    if not ortu:
        ortu = User.query.filter_by(username=siswa.nama, role='ortu').first()

    conflict_user = User.query.filter(
        (db.func.lower(User.username) == username.lower()) &
        (User.id != (ortu.id if ortu else 0))
    ).first()
    if conflict_user:
        flash(f'Username "{username}" sudah digunakan akun lain!', 'danger')
        return redirect(url_for('guru.dashboard'))

    siswa.nama = nama
    siswa.kelas = kelas
    siswa.status = status

    if not ortu:
        ortu = User(username=username, role='ortu', nama=f"Wali {nama}", kelas=kelas, status=status)
        ortu.set_password(siswa.id)
        db.session.add(ortu)
        db.session.flush()
        siswa.user_id_ortu = ortu.id
    else:
        ortu.username = username
        ortu.nama = f"Wali {nama}"
        ortu.kelas = kelas
        ortu.status = status

    db.session.commit()
    flash(f'Data murid {nama} berhasil diperbarui!', 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/reset_password_siswa/<id_siswa>', methods=['POST'])
@role_required('guru')
def reset_password_siswa(id_siswa):
    siswa = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin mereset password murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    try:
        ortu = User.query.get(siswa.user_id_ortu) if siswa.user_id_ortu else None
        if not ortu:
            ortu = User.query.filter(
                (db.func.lower(User.username) == siswa.nama.lower()) &
                (User.role == 'ortu')
            ).first()

        if not ortu:
            user_cand = generate_unique_ortu_username(siswa.nama, siswa.id)
            ortu = User(
                username=user_cand,
                role='ortu',
                nama=f"Wali {siswa.nama}",
                kelas=siswa.kelas,
                status=siswa.status_clean
            )
            ortu.set_password(siswa.id)
            db.session.add(ortu)
            db.session.flush()
            siswa.user_id_ortu = ortu.id
        else:
            ortu.set_password(siswa.id)

        db.session.commit()
        flash(f'Password akun wali {siswa.nama} (Username: {ortu.username}) berhasil di-reset ke NISN ({siswa.id})!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal mereset password akun wali: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/hapus_siswa/<id_siswa>', methods=['POST'])
@role_required('guru')
def hapus_siswa(id_siswa):
    siswa = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin menghapus data murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    nama = siswa.nama
    ortu = siswa.ortu if siswa.user_id_ortu else None

    try:
        db.session.delete(siswa)
        db.session.flush()

        if ortu and ortu.role == 'ortu' and len(ortu.siswa_binaan) == 0:
            db.session.delete(ortu)

        db.session.commit()
        flash(f'Data murid {nama} beserta akun loginnya berhasil dihapus dari sistem!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal menghapus data murid: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/hapus_semua_siswa', methods=['POST'])
@role_required('guru')
def hapus_semua_siswa():
    konfirmasi = request.form.get('konfirmasi', '').strip().upper()
    kelas_target = request.form.get('kelas_target', 'ALL').strip().upper()

    if konfirmasi != 'HAPUS':
        flash('Konfirmasi tidak valid! Harap ketik kata "HAPUS" untuk menghapus data murid.', 'danger')
        return redirect(url_for('guru.dashboard'))

    guru_classes = _get_guru_classes()
    query = Siswa.query

    if kelas_target != 'ALL':
        if guru_classes and kelas_target not in guru_classes:
            flash(f'Anda tidak memiliki akses menghapus murid pada kelas {kelas_target}!', 'danger')
            return redirect(url_for('guru.dashboard'))
        query = query.filter(db.func.upper(Siswa.kelas) == kelas_target)
    elif guru_classes:
        query = query.filter(db.func.upper(Siswa.kelas).in_(guru_classes))

    target_siswa_list = query.all()
    if not target_siswa_list:
        flash('Tidak ada data murid yang dapat dihapus pada pilihan kelas tersebut.', 'warning')
        return redirect(url_for('guru.dashboard'))

    try:
        deleted_count = len(target_siswa_list)
        ortu_candidates = [s.ortu for s in target_siswa_list if s.user_id_ortu and s.ortu]

        for s in target_siswa_list:
            db.session.delete(s)
        db.session.flush()

        seen_ortu_ids = set()
        for ortu in ortu_candidates:
            if ortu.id not in seen_ortu_ids:
                seen_ortu_ids.add(ortu.id)
                if ortu.role == 'ortu' and len(ortu.siswa_binaan) == 0:
                    db.session.delete(ortu)

        db.session.commit()
        label_kelas = f"Kelas {kelas_target}" if kelas_target != 'ALL' else "semua kelas binaan"
        flash(f'Berhasil menghapus {deleted_count} data murid ({label_kelas}) beserta riwayat setorannya!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal menghapus data murid: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/toggle_status_siswa/<id_siswa>', methods=['POST'])
@role_required('guru')
def toggle_status_siswa(id_siswa):
    siswa = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin mengubah status murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    status_req = request.form.get('status')
    if status_req:
        siswa.status = status_req
    else:
        siswa.status = 'Tidak Aktif' if siswa.status_clean == 'Aktif' else 'Aktif'

    db.session.commit()
    flash(f'Status murid {siswa.nama} berhasil diubah menjadi {siswa.status}!', 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


# =========================================================================
# PENCATATAN & PENGHAPUSAN SETORAN TAHSIN & TAHFIDZ
# =========================================================================

@guru_bp.route('/catat_tahsin/<id_siswa>', methods=['POST'])
@role_required('guru')
def catat_tahsin(id_siswa):
    s = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(s.kelas):
        flash('Anda tidak memiliki izin menilai murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    data = _build_penilaian_data(request.form, 'halaman_akhir')
    rec = RecordsTahsin(
        siswa_id=s.id,
        tanggal=data['tanggal'],
        halaman_akhir=data['materi'],
        catatan=data['catatan'],
        grade=data['grade'],
        nilai=data['nilai'],
        status_lulus=data['status_lulus'],
        ceklist_guru=True,
        ceklist_ortu=data['ceklist_ortu'],
        penilai=data['penilai']
    )
    db.session.add(rec)
    db.session.flush()

    if s.rata_rata_nilai is not None:
        s.poin = int(s.rata_rata_nilai)
    db.session.commit()

    flash(f"Penilaian Tahsin {s.nama} berhasil disimpan! Grade {data['grade']} ({data['status_lulus']})", 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/catat_tahfidz/<id_siswa>', methods=['POST'])
@role_required('guru')
def catat_tahfidz(id_siswa):
    s = Siswa.query.get_or_404(id_siswa)
    if not _is_kelas_allowed(s.kelas):
        flash('Anda tidak memiliki izin menilai murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    data = _build_penilaian_data(request.form, 'hafalan_terakhir')
    rec = RecordsTahfidz(
        siswa_id=s.id,
        tanggal=data['tanggal'],
        hafalan_terakhir=data['materi'],
        catatan=data['catatan'],
        grade=data['grade'],
        nilai=data['nilai'],
        status_lulus=data['status_lulus'],
        ceklist_guru=True,
        ceklist_ortu=data['ceklist_ortu'],
        penilai=data['penilai']
    )
    db.session.add(rec)
    db.session.flush()

    if s.rata_rata_nilai is not None:
        s.poin = int(s.rata_rata_nilai)
    db.session.commit()

    flash(f"Setoran Tahfidz {s.nama} berhasil disimpan! Grade {data['grade']} ({data['status_lulus']})", 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/hapus_tahsin/<int:rec_id>', methods=['POST'])
@role_required('guru')
def hapus_tahsin(rec_id):
    rec = RecordsTahsin.query.get_or_404(rec_id)
    siswa = rec.siswa
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin menghapus catatan murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    db.session.delete(rec)
    db.session.flush()
    siswa.poin = int(siswa.rata_rata_nilai) if siswa.rata_rata_nilai is not None else 0
    db.session.commit()
    flash('Catatan Tahsin berhasil dihapus dari histori!', 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


@guru_bp.route('/hapus_tahfidz/<int:rec_id>', methods=['POST'])
@role_required('guru')
def hapus_tahfidz(rec_id):
    rec = RecordsTahfidz.query.get_or_404(rec_id)
    siswa = rec.siswa
    if not _is_kelas_allowed(siswa.kelas):
        flash('Anda tidak memiliki izin menghapus setoran murid dari kelas lain!', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    db.session.delete(rec)
    db.session.flush()
    siswa.poin = int(siswa.rata_rata_nilai) if siswa.rata_rata_nilai is not None else 0
    db.session.commit()
    flash('Setoran Tahfidz berhasil dihapus dari histori!', 'success')
    return redirect(request.referrer or url_for('guru.dashboard'))


# =========================================================================
# TEMPLATE & IMPORT DATA MURID VIA EXCEL
# =========================================================================

@guru_bp.route('/template_murid')
@role_required('guru')
def template_murid():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Template_Murid_SDIT"

    ta_str = AppSetting.get_val('tahun_ajaran', '2026/2027')
    sem_str = AppSetting.get_val('semester', 'Ganjil')

    first_kelas = _get_guru_classes()
    default_kelas = first_kelas[0] if first_kelas else '1A'

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    logo_path = os.path.join(base_dir, 'static', 'img', 'logo-sdit.png')
    if os.path.exists(logo_path):
        try:
            img = ExcelImage(logo_path)
            img.width = 46
            img.height = 46
            ws.add_image(img, 'A1')
        except Exception:
            pass

    title_font = Font(name="Arial", size=13, bold=True, color="059669")
    subtitle_font = Font(name="Arial", size=10, bold=True, color="1E293B")
    info_font = Font(name="Arial", size=9, italic=True, color="64748B")
    header_fill = PatternFill(start_color="059669", end_color="059669", fill_type="solid")
    header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    data_font = Font(name="Arial", size=10)
    center_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")
    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    ws['B1'] = "SDIT BINA MULIA"
    ws['B1'].font = title_font
    ws['B2'] = "FORMAT RESMI IMPORT DATA MURID / SISWA"
    ws['B2'].font = subtitle_font
    ws['B3'] = f"Tahun Ajaran: {ta_str} (Semester {sem_str})  |  Kelas Binaan: {default_kelas}"
    ws['B3'].font = info_font
    ws['B4'] = "Catatan: Password siswa defaultnya adalah NISN dan usernamenya adalah gabungan nama pertama & kedua siswa (huruf kecil tanpa spasi). Jangan mengubah nama kolom di baris 6!"
    ws['B4'].font = Font(name="Arial", size=9, italic=True, color="DC2626")

    ws.row_dimensions[1].height = 20
    ws.row_dimensions[2].height = 18

    headers = ["No", "NISN", "Nama Murid", "Kelas", "Jenis Kelamin", "Status"]
    for col_idx, header_text in enumerate(headers, start=1):
        cell = ws.cell(row=6, column=col_idx, value=header_text)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center_align
        cell.border = thin_border
    ws.row_dimensions[6].height = 28

    for row_idx in range(7, 57):
        ws.row_dimensions[row_idx].height = 22
        ws.cell(row=row_idx, column=1, value=row_idx - 6).alignment = center_align
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = data_font
            cell.border = thin_border
            if col_idx in [1, 2, 4, 5, 6]:
                cell.alignment = center_align
            else:
                cell.alignment = left_align

    kelas_opsi = ",".join(first_kelas) if first_kelas else "1A,1B,1C,1D,2A,2B,2C,2D,3A,3B,3C,3D,4A,4B,4C,4D,5A,5B,5C,5D,6A,6B,6C,6D"
    dv_kelas = DataValidation(type="list", formula1=f'"{kelas_opsi}"', allow_blank=True)
    dv_kelas.error = "Pilih kelas yang tersedia pada daftar dropdown."
    dv_kelas.errorTitle = "Kelas Tidak Valid"
    ws.add_data_validation(dv_kelas)
    dv_kelas.add("D7:D56")

    dv_jk = DataValidation(type="list", formula1='"Laki-laki,Perempuan"', allow_blank=True)
    dv_jk.error = "Pilih Laki-laki atau Perempuan dari daftar."
    dv_jk.errorTitle = "Pilihan Tidak Valid"
    ws.add_data_validation(dv_jk)
    dv_jk.add("E7:E56")

    dv_status = DataValidation(type="list", formula1='"Aktif,Tidak Aktif"', allow_blank=True)
    dv_status.error = "Pilih Aktif atau Tidak Aktif dari daftar."
    dv_status.errorTitle = "Status Tidak Valid"
    ws.add_data_validation(dv_status)
    dv_status.add("F7:F56")

    for i, w in enumerate([8, 20, 36, 14, 18, 16], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="Template_Resmi_Import_Murid_SDIT_Bina_Mulia.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


@guru_bp.route('/import_excel', methods=['POST'])
@role_required('guru')
def import_excel():
    file = request.files.get('file_excel')
    if not file or not file.filename.lower().endswith(('.xlsx', '.xls')):
        flash('File tidak valid! Mohon unggah spreadsheet format .xlsx atau .xls', 'danger')
        return redirect(request.referrer or url_for('guru.dashboard'))

    try:
        file_bytes = io.BytesIO(file.read())
        df_raw = pd.read_excel(file_bytes, header=None, dtype=str)

        header_idx = None
        is_guru_template = False

        for idx, r in df_raw.iterrows():
            row_vals = [str(v).strip().lower() for v in r.values if pd.notna(v)]
            if any(v in ['password initial', 'kelas binaan', 'nama guru', 'nama musyrif'] for v in row_vals):
                is_guru_template = True
            has_nama_col = any(v in ['nama murid', 'nama lengkap', 'nama siswa', 'nama'] for v in row_vals)
            has_id_or_kelas = any(v in ['nisn', 'nis', 'kelas', 'rombel'] for v in row_vals)
            if has_nama_col and has_id_or_kelas:
                header_idx = idx
                break

        if header_idx is None:
            if is_guru_template:
                flash('File yang diunggah adalah Template Guru, bukan Template Murid! Silakan unduh Template Murid terlebih dahulu.', 'danger')
            else:
                flash('Header kolom tidak dikenali! Pastikan file sesuai Template Murid SDIT Bina Mulia.', 'danger')
            return redirect(request.referrer or url_for('guru.dashboard'))

        file_bytes.seek(0)
        df = pd.read_excel(file_bytes, skiprows=header_idx, dtype=str)
        imported_count = 0
        skipped_kelas = []

        first_kelas = _get_guru_classes()
        default_kelas = first_kelas[0] if first_kelas else '1A'
        col_map = {str(col).strip().lower(): col for col in df.columns}

        def find_val(row, candidates, fallback=''):
            for c in candidates:
                for clean_k, real_col in col_map.items():
                    if c == clean_k or c in clean_k:
                        val = str(row.get(real_col, '')).strip()
                        if val and val.lower() not in ['nan', 'none']:
                            return val
            return fallback

        for _, row in df.iterrows():
            nama = find_val(row, ['nama murid', 'nama lengkap', 'nama siswa', 'nama', 'student'])
            if not nama:
                continue

            raw_kelas = find_val(row, ['kelas', 'rombel', 'class'], default_kelas)
            kelas = re.sub(r'\s+', '', raw_kelas).upper() if raw_kelas else default_kelas

            if not _is_kelas_allowed(kelas):
                skipped_kelas.append(f"{nama} ({kelas})")
                continue

            raw_custom_id = find_val(row, ['nisn', 'nis', 'id murid', 'id siswa', 'id'])
            if raw_custom_id:
                custom_id = re.sub(r'\.0$', '', raw_custom_id)
            else:
                count = Siswa.query.count() + imported_count + 1
                custom_id = f"S{count:03d}"
                while Siswa.query.get(custom_id):
                    count += 1
                    custom_id = f"S{count:03d}"

            raw_status = find_val(row, ['status', 'keaktifan'], 'Aktif')
            status = 'Tidak Aktif' if 'tidak' in raw_status.lower() else 'Aktif'
            password_siswa = custom_id

            existing_siswa = Siswa.query.get(custom_id)
            if existing_siswa:
                if not _is_kelas_allowed(existing_siswa.kelas):
                    skipped_kelas.append(f"{nama} (NISN {custom_id} terdaftar di {existing_siswa.kelas})")
                    continue
                existing_siswa.nama = nama
                existing_siswa.kelas = kelas
                existing_siswa.status = status
                if existing_siswa.ortu:
                    existing_siswa.ortu.nama = f"Wali {nama}"
                    existing_siswa.ortu.kelas = kelas
                    existing_siswa.ortu.status = status
                    existing_siswa.ortu.set_password(password_siswa)
            else:
                user_cand = generate_unique_ortu_username(nama, custom_id)
                ortu = User(username=user_cand, role='ortu', nama=f"Wali {nama}", kelas=kelas, status=status)
                ortu.set_password(password_siswa)
                db.session.add(ortu)
                db.session.flush()

                new_siswa = Siswa(id=custom_id, nama=nama, kelas=kelas, poin=0, status=status, user_id_ortu=ortu.id)
                db.session.add(new_siswa)
            imported_count += 1

        db.session.commit()

        if imported_count > 0:
            msg = f'Alhamdulillah, berhasil mengimpor {imported_count} data murid! (Username login: gabungan nama pertama & kedua murid, Password: NISN)'
            if skipped_kelas:
                msg += f' Dilewati (di luar kelas binaan): {", ".join(skipped_kelas)}'
            flash(msg, 'success')
        elif skipped_kelas:
            flash(f'Tidak ada murid yang diimpor karena kelas berada di luar kelas binaan Anda: {", ".join(skipped_kelas)}', 'warning')
        else:
            flash('Tidak ada baris data murid yang terisi pada file Excel.', 'warning')

    except Exception as e:
        db.session.rollback()
        flash(f'Gagal memproses file Excel: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('guru.dashboard'))