from functools import wraps
from flask import session, redirect, url_for, flash, request, jsonify
from app import db

ROLE_DASHBOARDS = {
    'admin': 'admin.dashboard',
    'guru': 'guru.dashboard',
    'ortu': 'ortu.dashboard',
}


def _is_api_request():
    """Mendeteksi apakah request berasal dari endpoint API atau panggilan AJAX/fetch."""
    return (
        request.path.startswith('/api/')
        or request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or request.accept_mimetypes.best == 'application/json'
    )


def _validate_session_user():
    """Memastikan sesi valid dan akun pengguna masih terdaftar serta berstatus Aktif."""
    from app.models.user import User

    user_id = session.get('user_id')
    if not user_id or not session.get('role'):
        session.clear()
        return None, 'Silakan login terlebih dahulu.'

    user = db.session.get(User, user_id)
    if not user or (user.status or 'Aktif') != 'Aktif':
        session.clear()
        return None, 'Sesi berakhir atau akun Anda sedang dinonaktifkan.'

    # Sinkronkan role jika ada perubahan hak akses oleh admin
    if session.get('role') != user.role:
        session['role'] = user.role

    return user, None


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user, err_msg = _validate_session_user()
        if not user:
            if _is_api_request():
                return jsonify({'status': 'error', 'message': err_msg}), 401
            flash(err_msg, 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user, err_msg = _validate_session_user()
            if not user:
                if _is_api_request():
                    return jsonify({'status': 'error', 'message': err_msg}), 401
                flash(err_msg, 'warning')
                return redirect(url_for('auth.login'))

            if user.role not in roles:
                deny_msg = 'Akses ditolak! Anda tidak memiliki wewenang untuk halaman ini.'
                if _is_api_request():
                    return jsonify({'status': 'error', 'message': deny_msg}), 403

                flash(deny_msg, 'danger')
                target_endpoint = ROLE_DASHBOARDS.get(user.role)
                if target_endpoint:
                    return redirect(url_for(target_endpoint))

                session.clear()
                return redirect(url_for('auth.login'))

            return f(*args, **kwargs)
        return decorated_function
    return decorator