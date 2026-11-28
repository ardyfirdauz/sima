"""Autentikasi: masuk, daftar akun peserta, keluar."""
from __future__ import annotations

import random
import time
from collections import defaultdict
from urllib.parse import urlparse

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .models import User, db

bp = Blueprint("auth", __name__)

# Pembatas percobaan login sederhana (per IP, di memori): 10 gagal / 10 menit.
_gagal: dict[str, list[float]] = defaultdict(list)


def _terlalu_banyak(ip: str) -> bool:
    batas = time.time() - 600
    _gagal[ip] = [t for t in _gagal[ip] if t > batas]
    return len(_gagal[ip]) >= 10 or session.get("gagal", 0) >= 12


def _url_aman(target: str | None) -> bool:
    return bool(target) and not urlparse(target).netloc and target.startswith("/")


@bp.route("/masuk", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        ip = request.remote_addr or "-"
        if _terlalu_banyak(ip):
            flash("Terlalu banyak percobaan. Coba lagi 10 menit lagi.", "danger")
            return render_template("auth/login.html", tantangan=session.get("tantangan")), 429

        # Honeypot: kolom tersembunyi yang hanya diisi bot.
        if request.form.get("website", "").strip():
            flash("Permintaan tidak valid.", "danger")
            return render_template("auth/login.html", tantangan=session.get("tantangan")), 403

        # Bot yang mengirim form dalam hitungan milidetik ditolak.
        mulai = session.get("waktu_form")
        if mulai and time.time() - mulai < 1.0:
            flash("Form dikirim terlalu cepat. Silakan ulangi.", "danger")
            return render_template("auth/login.html", tantangan=session.get("tantangan")), 429
        session["waktu_form"] = time.time()

        # Setelah 5 kali gagal, wajib menjawab tantangan sederhana.
        if session.get("gagal", 0) >= 5:
            if request.form.get("jawaban", "").strip() != str(session.get("hasil_tantangan", "")):
                _gagal[ip].append(time.time())
                session["gagal"] = session.get("gagal", 0) + 1
                flash("Jawaban keamanan tidak benar.", "danger")
                return render_template("auth/login.html", tantangan=session.get("tantangan")), 403

        email = request.form.get("email", "").strip().lower()
        user = User.query.filter((User.email == email) | (User.nip == email)).first()
        if user and not user.aktif:
            flash("Akun Anda tercatat dari absensi/daftar peserta tetapi belum aktif. Aktifkan dulu dengan membuat kata sandi.", "warning")
            return redirect(url_for("auth.aktivasi", email=user.email, next=request.args.get("next")))
        if user and user.cek_password(request.form.get("password", "")):
            session.clear()  # cegah session fixation
            login_user(user, remember=bool(request.form.get("ingat")))
            nxt = request.args.get("next")
            return redirect(nxt if _url_aman(nxt) else url_for("main.dashboard"))

        _gagal[ip].append(time.time())
        session["gagal"] = session.get("gagal", 0) + 1
        if session["gagal"] == 5:
            a, b = random.randint(2, 9), random.randint(2, 9)
            session["tantangan"] = f"{a} + {b} = ?"
            session["hasil_tantangan"] = str(a + b)
        sisa = max(0, 10 - session["gagal"])
        flash(f"Email/NIP atau kata sandi salah. Sisa percobaan: {sisa}.", "danger")
    else:
        session["waktu_form"] = time.time()
    return render_template("auth/login.html", tantangan=session.get("tantangan"))


@bp.route("/daftar", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        f = request.form
        nama, email = f.get("nama", "").strip(), f.get("email", "").strip().lower()
        nip = "".join(ch for ch in f.get("nip", "") if ch.isdigit()) or None
        pw, pw2 = f.get("password", ""), f.get("password2", "")
        error = None
        if not nama or "@" not in email:
            error = "Nama dan email wajib diisi dengan benar."
        elif nip and len(nip) != 18:
            error = "NIP harus 18 digit."
        elif len(pw) < 8:
            error = "Kata sandi minimal 8 karakter."
        elif pw != pw2:
            error = "Konfirmasi kata sandi tidak sama."
        elif (ada := User.query.filter_by(email=email).first()) and not ada.aktif:
            flash("Email ini sudah tercatat dari absensi. Silakan aktivasi akun.", "info")
            return redirect(url_for("auth.aktivasi", email=email))
        elif ada:
            error = "Email sudah terdaftar."
        elif nip and User.query.filter_by(nip=nip).first():
            error = "NIP sudah terdaftar."
        if error:
            flash(error, "danger")
            return render_template("auth/register.html", f=f)
        u = User(nama=nama, email=email, nip=nip, instansi=f.get("instansi", "").strip(),
                 jabatan=f.get("jabatan", "").strip(), role="peserta")
        u.set_password(pw)
        db.session.add(u)
        db.session.commit()
        login_user(u)
        flash("Akun berhasil dibuat. Selamat datang.", "success")
        return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html", f={})


@bp.route("/aktivasi", methods=["GET", "POST"])
def aktivasi():
    """Aktivasi akun tamu (dibuat dari absensi publik / impor Excel).

    Verifikasi: email + NIP yang tercatat (atau No. HP bila tanpa NIP).
    Hanya bisa dilakukan sekali; setelah aktif, gunakan menu Masuk.
    """
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        ip = request.remote_addr or "-"
        if _terlalu_banyak(ip):
            flash("Terlalu banyak percobaan. Coba lagi 10 menit lagi.", "danger")
            return render_template("auth/aktivasi.html", email=request.form.get("email", "")), 429
        f = request.form
        email = f.get("email", "").strip().lower()
        nip = "".join(ch for ch in f.get("nip", "") if ch.isdigit())
        hp = "".join(ch for ch in f.get("no_hp", "") if ch.isdigit())
        pw, pw2 = f.get("password", ""), f.get("password2", "")
        u = User.query.filter_by(email=email).first()

        def cocok(a: str | None, b: str) -> bool:
            a = "".join(ch for ch in (a or "") if ch.isdigit())
            return bool(a) and a[-10:] == b[-10:]  # 08xx / +628xx dianggap sama

        if u and u.aktif:
            flash("Akun sudah aktif. Silakan masuk. Lupa kata sandi? Hubungi panitia untuk reset.", "info")
            return redirect(url_for("auth.login"))
        if not u or not ((u.nip and nip == u.nip) or (not u.nip and cocok(u.no_hp, hp))):
            _gagal[ip].append(time.time())
            flash("Data tidak cocok. Gunakan email dan NIP (atau No. HP) yang sama dengan saat absensi.", "danger")
            return render_template("auth/aktivasi.html", email=email), 400
        if len(pw) < 8 or pw != pw2:
            flash("Kata sandi minimal 8 karakter dan konfirmasi harus sama.", "danger")
            return render_template("auth/aktivasi.html", email=email), 400
        u.set_password(pw)
        u.aktif = True
        db.session.commit()
        login_user(u)
        flash("Akun aktif. Sertifikat Anda dapat diunduh di menu Sertifikat Saya.", "success")
        nxt = request.args.get("next")
        return redirect(nxt if _url_aman(nxt) else url_for("main.sertifikat_saya"))
    return render_template("auth/aktivasi.html", email=request.args.get("email", ""))


@bp.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    if request.method == "POST":
        f = request.form
        current_user.nama = f.get("nama", current_user.nama).strip() or current_user.nama
        current_user.instansi = f.get("instansi", "").strip()
        current_user.jabatan = f.get("jabatan", "").strip()
        if f.get("password_baru"):
            if not current_user.cek_password(f.get("password_lama", "")):
                flash("Kata sandi lama salah.", "danger")
                return redirect(url_for("auth.profil"))
            if len(f["password_baru"]) < 8:
                flash("Kata sandi baru minimal 8 karakter.", "danger")
                return redirect(url_for("auth.profil"))
            current_user.set_password(f["password_baru"])
        db.session.commit()
        flash("Profil disimpan.", "success")
        return redirect(url_for("auth.profil"))
    return render_template("auth/profil.html")


@bp.route("/keluar", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Anda telah keluar.", "info")
    return redirect(url_for("auth.login"))


def admin_required(fn):
    from functools import wraps

    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if not current_user.is_admin:
            abort(403)
        return fn(*a, **kw)

    return wrapper


def panitia_required(fn):
    from functools import wraps

    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if not (current_user.is_admin or current_user.is_panitia):
            abort(403)
        return fn(*a, **kw)

    return wrapper
