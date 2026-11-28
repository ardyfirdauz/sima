"""Masuk dengan Google (OAuth 2.0 / OpenID Connect, alur authorization code).

Tanpa paket tambahan: pertukaran kode dan pengambilan profil memakai urllib ke endpoint resmi Google.
Kredensial (Client ID & Client Secret) diisi administrator di Pengaturan → Aplikasi, atau lewat
variabel lingkungan SIMA_GOOGLE_CLIENT_ID / SIMA_GOOGLE_CLIENT_SECRET.

Aturan akun:
  * Email Google harus terverifikasi.
  * Bila "domain yang diizinkan" diisi (mis. instansi.go.id), hanya email domain tersebut yang boleh masuk.
  * Email yang sudah terdaftar → langsung masuk (akun tamu dari absensi otomatis diaktifkan, karena
    Google sudah membuktikan kepemilikan email).
  * Email baru → dibuatkan akun peserta, kecuali pembuatan akun baru dimatikan di Pengaturan.
"""
from __future__ import annotations

import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

from flask import Blueprint, current_app, flash, redirect, request, session, url_for
from flask_login import current_user, login_user

from .models import Pengaturan, User, db

bp = Blueprint("google", __name__)

URL_OTORISASI = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_PROFIL = "https://openidconnect.googleapis.com/v1/userinfo"


def kredensial() -> tuple[str, str]:
    cid = (Pengaturan.ambil("google_client_id") or os.environ.get("SIMA_GOOGLE_CLIENT_ID", "")).strip()
    rahasia = (Pengaturan.ambil("google_client_secret") or os.environ.get("SIMA_GOOGLE_CLIENT_SECRET", "")).strip()
    return cid, rahasia


def google_aktif() -> bool:
    cid, rahasia = kredensial()
    return Pengaturan.ambil("google_aktif") == "1" and bool(cid and rahasia)


def uri_pengalihan() -> str:
    manual = (Pengaturan.ambil("google_redirect_uri") or "").strip()
    return manual or url_for("google.callback", _external=True)


def _domain_diizinkan() -> list[str]:
    teks = Pengaturan.ambil("google_domain") or ""
    return [d.strip().lower().lstrip("@") for d in teks.replace(";", ",").split(",") if d.strip()]


def _post_json(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


def _get_json(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


@bp.route("/masuk/google")
def mulai():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if not google_aktif():
        flash("Masuk dengan Google belum diaktifkan oleh administrator.", "warning")
        return redirect(url_for("auth.login"))
    cid, _ = kredensial()
    state = secrets.token_urlsafe(24)
    session["google_state"] = state
    nxt = request.args.get("next", "")
    session["google_next"] = nxt if nxt.startswith("/") and not nxt.startswith("//") else ""
    param = {
        "client_id": cid,
        "redirect_uri": uri_pengalihan(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    domain = _domain_diizinkan()
    if len(domain) == 1:
        param["hd"] = domain[0]  # Google langsung menyaring akun ke domain instansi
    return redirect(f"{URL_OTORISASI}?{urllib.parse.urlencode(param)}")


@bp.route("/masuk/google/callback")
def callback():
    gagal = redirect(url_for("auth.login"))
    state_sesi = session.pop("google_state", None)
    nxt = session.pop("google_next", "") or ""
    if request.args.get("error"):
        flash("Masuk dengan Google dibatalkan.", "info")
        return gagal
    if not state_sesi or not secrets.compare_digest(state_sesi, request.args.get("state", "")):
        flash("Sesi masuk Google tidak valid atau kedaluwarsa. Silakan ulangi.", "danger")
        return gagal
    kode = request.args.get("code", "")
    cid, rahasia = kredensial()
    if not kode or not google_aktif():
        flash("Masuk dengan Google belum diaktifkan.", "warning")
        return gagal

    try:
        token = _post_json(URL_TOKEN, {"code": kode, "client_id": cid, "client_secret": rahasia,
                                       "redirect_uri": uri_pengalihan(), "grant_type": "authorization_code"})
        profil = _get_json(URL_PROFIL, token["access_token"])
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError) as e:
        current_app.logger.warning("Login Google gagal: %s", e)
        flash("Tidak dapat terhubung ke Google. Periksa Client ID/Secret dan URI pengalihan, lalu coba lagi.", "danger")
        return gagal

    email = (profil.get("email") or "").strip().lower()
    if not email or not profil.get("email_verified"):
        flash("Email akun Google belum terverifikasi.", "danger")
        return gagal
    domain = _domain_diizinkan()
    if domain and email.rsplit("@", 1)[-1] not in domain:
        flash(f"Hanya akun Google dengan domain {', '.join('@' + d for d in domain)} yang diizinkan.", "danger")
        return gagal

    user = User.query.filter_by(email=email).first()
    if user is None:
        if Pengaturan.ambil("google_daftar_baru") == "0":
            flash("Email ini belum terdaftar. Hubungi administrator untuk dibuatkan akun.", "warning")
            return gagal
        user = User.tamu(nama=(profil.get("name") or email.split("@")[0])[:150], email=email)
        user.aktif = True
        db.session.add(user)
        flash("Akun peserta dibuat dari akun Google Anda. Lengkapi instansi & jabatan di menu Profil.", "success")
    elif not user.aktif:
        user.aktif = True  # kepemilikan email sudah dibuktikan oleh Google
    db.session.commit()

    session.clear()  # cegah session fixation
    login_user(user)
    return redirect(nxt or url_for("main.dashboard"))
