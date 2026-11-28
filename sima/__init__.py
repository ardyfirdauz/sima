"""Sistem Agenda & Sertifikat – aplikasi web Python (Flask) untuk agenda kegiatan & sertifikat otomatis."""
from __future__ import annotations

import secrets
import os
import time
from datetime import datetime
from pathlib import Path

import click
from flask import Flask, current_app, render_template
from flask_login import LoginManager
from flask_wtf import CSRFProtect

from .models import KATEGORI, Pengaturan, TEMA_MODE, TEMA_WARNA, Template, User, db

login_manager = LoginManager()
csrf = CSRFProtect()


def _secret_key(instance: Path) -> str:
    # Hosting serverless (Vercel) punya banyak instance: kunci harus sama di semua instance.
    if os.environ.get("SIMA_SECRET_KEY"):
        return os.environ["SIMA_SECRET_KEY"]
    f = instance / "secret_key"
    if not f.is_file():
        f.write_text(secrets.token_hex(32), encoding="ascii")
    return f.read_text(encoding="ascii").strip()


def _alamat_database(inst: Path) -> tuple[str, dict]:
    """PostgreSQL bila SIMA_DATABASE_URL / DATABASE_URL / POSTGRES_URL diisi (mis. Neon di Vercel);
    selain itu SQLite lokal di folder instance."""
    url = (os.environ.get("SIMA_DATABASE_URL") or os.environ.get("DATABASE_URL")
           or os.environ.get("POSTGRES_URL") or "").strip()
    if not url.startswith(("postgres://", "postgresql://", "postgresql+")):
        return f"sqlite:///{inst / 'sima.db'}", {}
    return url_postgres(url)


def url_postgres(url: str) -> tuple[str, dict]:
    """Ubah URL Postgres (format libpq/Neon) menjadi URL SQLAlchemy + opsi engine untuk driver pg8000."""
    import ssl
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    bagian = urlsplit(url)
    param = dict(parse_qsl(bagian.query))
    # pg8000 tidak mengenal parameter libpq ini; SSL diatur lewat ssl_context.
    mode_ssl = param.pop("sslmode", "")
    for k in ("channel_binding", "pgbouncer", "connect_timeout", "supa"):
        param.pop(k, None)
    url = urlunsplit(("postgresql+pg8000", bagian.netloc, bagian.path, urlencode(param), ""))
    lokal = bagian.hostname in ("localhost", "127.0.0.1", "::1")
    connect_args = {} if (lokal and mode_ssl in ("", "disable")) or mode_ssl == "disable" else \
        {"ssl_context": ssl.create_default_context()}
    connect_args["timeout"] = 20
    return url, {"connect_args": connect_args, "pool_pre_ping": True, "pool_recycle": 280,
                 "pool_size": 3, "max_overflow": 2}


def create_app() -> Flask:
    # Di Vercel, filesystem hanya /tmp yang bisa ditulis.
    vercel = bool(os.environ.get("VERCEL"))
    instance = Path(os.environ.get("SIMA_INSTANCE_PATH", "/tmp/sima-instance")) if vercel else None
    app = Flask(__name__, instance_relative_config=True,
                instance_path=str(instance) if instance else None)
    inst = Path(app.instance_path)
    for sub in ("", "desain", "sertifikat", "fonts", "flyer", "notulen"):
        (inst / sub).mkdir(parents=True, exist_ok=True)

    uri_db, opsi_engine = _alamat_database(inst)
    app.config.update(
        SECRET_KEY=_secret_key(inst),
        SQLALCHEMY_DATABASE_URI=uri_db,
        SQLALCHEMY_ENGINE_OPTIONS=opsi_engine,
        MAX_CONTENT_LENGTH=60 * 1024 * 1024,  # desain PNG resolusi tinggi, flyer, rekaman rapat
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_HTTPONLY=True,
        WTF_CSRF_TIME_LIMIT=None,
        # Notifikasi email (opsional). Isi lewat environment variable; kosong = nonaktif.
        SMTP_HOST=os.environ.get("SIMA_SMTP_HOST", ""),
        SMTP_PORT=int(os.environ.get("SIMA_SMTP_PORT", "25") or 25),
        SMTP_USER=os.environ.get("SIMA_SMTP_USER", ""),
        SMTP_PASSWORD=os.environ.get("SIMA_SMTP_PASSWORD", ""),
        SMTP_FROM=os.environ.get("SIMA_SMTP_FROM", ""),
        SMTP_TLS=os.environ.get("SIMA_SMTP_TLS", "1") == "1",
    )

    from .logo import logo_berkas, logo_url

    @app.route("/logo-instansi")
    def logo_instansi():
        from flask import abort, send_file
        berkas = logo_berkas()
        if berkas is None:
            abort(404)
        return send_file(berkas, max_age=3600)

    from .google import google_aktif
    app.context_processor(lambda: {"logo_url": logo_url, "logo_ada": logo_berkas() is not None,
                                   "google_aktif": google_aktif})

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Silakan masuk terlebih dahulu."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(uid: str):
        return db.session.get(User, int(uid))

    from .notulen import bp as notulen_bp
    from .google import bp as google_bp
    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .main import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(google_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(notulen_bp, url_prefix="/admin/notulen")

    # ---- Penerbitan sertifikat otomatis (tanpa cron): dicek maks. 1x/menit ----
    terakhir = {"t": 0.0}

    @app.before_request
    def _auto_terbit():
        if time.monotonic() - terakhir["t"] < 60:
            return
        terakhir["t"] = time.monotonic()
        from .sertifikat import terbitkan_otomatis
        try:
            terbitkan_otomatis()
        except Exception:  # jangan ganggu request bila gagal
            db.session.rollback()
            app.logger.exception("Penerbitan otomatis gagal")

    @app.after_request
    def _header_keamanan(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp


    @app.context_processor
    def _konteks():
        mode = Pengaturan.ambil("tema_mode") or "terang"
        warna = Pengaturan.ambil("tema_warna") or "resmi"
        return {"KATEGORI": KATEGORI, "now": datetime.now(), "pengaturan": Pengaturan.ambil,
                "tema_mode": mode if mode in TEMA_MODE else "terang",
                "tema_warna": warna if warna in TEMA_WARNA else "resmi"}

    @app.template_filter("tgl")
    def _f_tgl(d):
        from .sertifikat import tgl
        return tgl(d) if d else ""

    @app.template_filter("hari_tgl")
    def _f_hari_tgl(d):
        from .sertifikat import tgl
        hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
        return f"{hari[d.weekday()]}, {tgl(d)}" if d else ""

    @app.template_filter("jam")
    def _f_jam(d):
        return d.strftime("%H.%M") if d else ""

    @app.errorhandler(403)
    def _403(e):
        return render_template("error.html", kode=403, pesan="Anda tidak memiliki akses ke halaman ini."), 403

    @app.errorhandler(404)
    def _404(e):
        return render_template("error.html", kode=404, pesan="Halaman tidak ditemukan."), 404

    # ---- CLI ----
    @app.cli.command("init-db")
    @click.option("--contoh/--tanpa-contoh", default=True, help="Isi data contoh.")
    def init_db(contoh: bool):
        """Buat tabel database (dan data contoh)."""
        db.create_all()
        from .models import Template
        from .seed import muat_desain_bawaan
        muat_desain_bawaan()
        if contoh and not User.query.first():
            from .seed import isi_contoh
            isi_contoh()
            click.echo("Data contoh dibuat. Admin: admin@contoh.go.id / admin123 | Peserta: peserta@contoh.go.id / peserta123")
        elif not User.query.filter_by(role="admin").first():
            click.echo("Belum ada admin. Buat dengan: python -m flask --app sima buat-admin EMAIL \"NAMA\"")
        click.echo("Database siap.")

    @app.cli.command("muat-desain")
    def muat_desain() -> None:
        """Pasang desain sertifikat bawaan yang belum ada (untuk instalasi yang sudah berjalan)."""
        from .seed import muat_desain_bawaan
        n = muat_desain_bawaan()
        click.echo(f"{n} desain bawaan ditambahkan.")

    @app.cli.command("buat-admin")
    @click.argument("email")
    @click.argument("nama")
    @click.password_option()
    def buat_admin(email, nama, password):
        """Buat akun admin baru."""
        u = User(email=email.lower(), nama=nama, role="admin")
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Admin {email} dibuat.")

    @app.cli.command("buat-panitia")
    @click.argument("email")
    @click.argument("nama")
    @click.password_option()
    def buat_panitia(email, nama, password):
        """Buat akun panitia baru."""
        u = User(email=email.lower(), nama=nama, role="panitia")
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Panitia {email} dibuat.")

    @app.cli.command("salin-ke-postgres")
    @click.argument("url_postgres")
    @click.option("--timpa", is_flag=True, help="Kosongkan tabel tujuan terlebih dahulu.")
    def salin_ke_postgres(url_postgres: str, timpa: bool):
        """Salin seluruh data & berkas unggahan dari database aktif (SQLite) ke PostgreSQL."""
        from .salin import salin
        salin(url_postgres, timpa)

    from . import penyimpanan  # noqa: F401  (mendaftarkan tabel "berkas")

    with app.app_context():
        db.create_all()
        _migrasi()
        penyimpanan.pasang(app)
        # Database lama tanpa desain (mis. dibuat sebelum desain bawaan ditambahkan): pasang desain bawaan.
        if Template.query.first() is None:
            from .seed import muat_desain_bawaan
            muat_desain_bawaan()
        # Demo Vercel: setiap cold start mendapat database & akun contoh.
        if vercel and os.environ.get("SIMA_DEMO_SEED", "1") == "1" and not User.query.first():
            from .seed import isi_contoh, muat_desain_bawaan
            muat_desain_bawaan()
            isi_contoh()
            db.session.commit()

    return app


def _migrasi() -> None:
    """Migrasi ringan SQLite untuk database versi sebelumnya (tambah kolom bila belum ada)."""
    from sqlalchemy import inspect, text

    kolom = {t: {c["name"] for c in inspect(db.engine).get_columns(t)} for t in ("user", "pendaftaran", "kegiatan", "notulen")}
    tambahan = [
        ("user", "no_hp", "VARCHAR(20)"),
        ("user", "aktif", "BOOLEAN NOT NULL DEFAULT 1"),
        ("user", "notifikasi_dibaca", "DATETIME"),
        ("pendaftaran", "sumber", "VARCHAR(12) DEFAULT 'mandiri'"),
        ("kegiatan", "penyelenggara", "VARCHAR(200)"),
        ("kegiatan", "tampil_publik", "BOOLEAN NOT NULL DEFAULT 1"),
        ("kegiatan", "flyer", "VARCHAR(255)"),
        ("kegiatan", "slug", "VARCHAR(120)"),
        ("notulen", "notulis_nip", "VARCHAR(30)"),
        ("notulen", "nomor_undangan", "TEXT"),
        ("notulen", "tanggal_waktu", "TEXT"),
        ("notulen", "pembukaan", "TEXT"),
        ("notulen", "pembahasan", "TEXT"),
        ("notulen", "kesimpulan", "TEXT"),
    ]
    postgres = db.engine.dialect.name == "postgresql"
    with db.engine.begin() as conn:
        for tabel, nama, tipe in tambahan:
            if nama not in kolom[tabel]:
                if postgres:
                    tipe = tipe.replace("DATETIME", "TIMESTAMP").replace("DEFAULT 1", "DEFAULT TRUE")
                conn.execute(text(f'ALTER TABLE "{tabel}" ADD COLUMN {nama} {tipe}'))
    # Isi slug untuk kegiatan lama agar tautan absensi tetap bisa dibaca.
    from .models import Kegiatan
    for baris in db.session.execute(text("SELECT id, judul, kode_presensi, slug FROM kegiatan")).mappings().all():
        if not baris["slug"]:
            db.session.execute(
                text("UPDATE kegiatan SET slug = :slug WHERE id = :id"),
                {"slug": Kegiatan.buat_slug(baris["judul"], baris["kode_presensi"]), "id": baris["id"]},
            )
    db.session.commit()
    # Sekali jalan: pindahkan instalasi lama ke tampilan "Resmi" (navy-emas). Setelah itu pilihan
    # warna di Pengaturan tetap dihormati.
    if Pengaturan.ambil("tema_versi") != "2":
        Pengaturan.simpan("tema_warna", "resmi")
        Pengaturan.simpan("tema_versi", "2")
        db.session.commit()

