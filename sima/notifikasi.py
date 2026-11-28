"""Notifikasi email Sistem Agenda & Sertifikat (smtplib standar, tanpa dependensi baru).

Pengaturan disimpan di tabel `pengaturan` (menu Pengaturan → Notifikasi Email).
Environment variable `SIMA_SMTP_*` dipakai sebagai cadangan bila kolom DB kosong,
sehingga instalasi lama tetap berjalan. Bila host/pengirim kosong atau sakelar
dimatikan, semua pengiriman dilewati dengan aman.
"""
from __future__ import annotations

import secrets
import smtplib
from datetime import datetime
from email.message import EmailMessage

from flask import current_app, has_request_context, url_for

from .models import Pengaturan, db

SANDI_MASK = "••••••"


def _nilai(kunci: str, env: str, cadangan: str = "") -> str:
    return str(Pengaturan.ambil(kunci) or current_app.config.get(env, "") or cadangan).strip()


def konfigurasi() -> dict:
    return {
        "aktif": Pengaturan.ambil("email_notifikasi"),
        "host": _nilai("smtp_host", "SMTP_HOST"),
        "port": _nilai("smtp_port", "SMTP_PORT", "25"),
        "user": _nilai("smtp_user", "SMTP_USER"),
        "password": _nilai("smtp_password", "SMTP_PASSWORD"),
        "from": _nilai("smtp_from", "SMTP_FROM"),
        "tls": _nilai("smtp_tls", "SMTP_TLS", "1") == "1",
    }


def dikonfigurasi() -> bool:
    k = konfigurasi()
    if k["aktif"] == "0":
        return False
    return bool(k["host"] and k["from"])


def _kirim(ke: str | None, subjek: str, isi: str) -> bool:
    if not ke or not dikonfigurasi() or "@" not in ke:
        return False
    k = konfigurasi()
    msg = EmailMessage()
    msg["Subject"] = subjek
    msg["From"] = k["from"]
    msg["To"] = ke
    msg.set_content(isi.strip() + "\n")
    try:
        with smtplib.SMTP(k["host"], int(k["port"] or 25), timeout=10) as smtp:
            if k["tls"]:
                smtp.starttls()
            if k["user"]:
                smtp.login(k["user"], k["password"])
            smtp.send_message(msg)
        return True
    except Exception:
        current_app.logger.exception("Gagal mengirim email notifikasi ke %s", ke)
        return False


def _tanda_tangan() -> str:
    return (f"— {Pengaturan.ambil('nama_instansi')}\n"
            f"{Pengaturan.ambil('unit_kerja')}\n"
            f"{Pengaturan.ambil('nama_aplikasi')}")


def email_uji(ke: str) -> bool:
    return _kirim(ke, "Uji notifikasi Sistem Agenda & Sertifikat",
                  f"Ini email uji dari Sistem Agenda & Sertifikat.\n\nJika Anda menerimanya, konfigurasi SMTP sudah benar.\n\n{_tanda_tangan()}")


def email_akun_aktif(user, sandi: str) -> bool:
    """Kirim kata sandi sekali setelah akun diaktifkan otomatis dari absensi."""
    masuk = url_for("auth.login", _external=True) if has_request_context() else ""
    isi = f"""Yth. {user.nama},

Akun Sistem Agenda & Sertifikat Anda telah AKTIF setelah absensi berhasil tercatat.

    Email      : {user.email}
    Kata sandi : {sandi}

Silakan masuk di {masuk} dan segera ubah kata sandi melalui menu Profil.

Sertifikat akan terbit otomatis setelah kegiatan selesai. Anda akan menerima email
pemberitahuan ketika sertifikatnya sudah dapat diunduh.

{_tanda_tangan()}"""
    return _kirim(user.email, "Akun Sistem Agenda & Sertifikat Anda telah aktif", isi)


def aktifkan_peserta(user) -> bool:
    """Aktifkan akun tamu yang belum punya sandi bila notifikasi email tersedia."""
    if not dikonfigurasi() or user.aktif or user.is_admin or not user.email:
        return False
    sandi = secrets.token_urlsafe(9)
    user.set_password(sandi)
    user.aktif = True
    db.session.add(user)
    return email_akun_aktif(user, sandi)


def email_sertifikat(p) -> bool:
    """Kirim pemberitahuan saat nomor sertifikat peserta telah terbit."""
    if not has_request_context() or not p.user.email or not p.nomor_sertifikat:
        return False
    aktifkan_peserta(p.user)  # bila masih tamu, aktifkan dulu agar bisa masuk & unduh
    halaman = url_for("main.sertifikat_saya", _external=True)
    verifikasi = url_for("main.verifikasi", kode=p.kode_verifikasi, _external=True) if p.kode_verifikasi else "-"
    tanggal = (p.terbit or datetime.now()).strftime("%d %B %Y")
    isi = f"""Yth. {p.user.nama},

Sertifikat Anda untuk kegiatan "{p.kegiatan.judul}" telah TERSEDIA.

    Nomor sertifikat : {p.nomor_sertifikat}
    Tanggal terbit   : {tanggal} WIB

Unduh sertifikat setelah masuk di: {halaman}
Cek keaslian sertifikat (QR): {verifikasi}

{_tanda_tangan()}"""
    return _kirim(p.user.email, "Sertifikat Anda telah tersedia", isi)


def email_sertifikat_massal(item) -> bool:
    """Pemberitahuan untuk sertifikat massal yang memuat kolom email."""
    if not has_request_context() or not item.email:
        return False
    verifikasi = url_for("main.verifikasi", kode=item.kode_verifikasi, _external=True)
    tanggal = (item.terbit or datetime.now()).strftime("%d %B %Y")
    isi = f"""Yth. {item.nama},

Sertifikat Anda untuk "{item.judul or item.batch.nama}" telah TERSEDIA.

    Nomor sertifikat : {item.nomor_sertifikat}
    Tanggal terbit   : {tanggal} WIB

Cek keaslian sertifikat (QR): {verifikasi}

Hubungi panitia/ administrator untuk menerima berkas PDF sertifikat Anda.

{_tanda_tangan()}"""
    return _kirim(item.email, "Sertifikat Anda telah tersedia", isi)
