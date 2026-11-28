"""Halaman peserta: dashboard, agenda, presensi, sertifikat."""
from __future__ import annotations

import random
import re
import secrets
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_, func, or_, select

from .models import KATEGORI, Kegiatan, Pendaftaran, Pengaturan, SertifikatItem, TAMPIL_PUBLIK, User, db
from . import notifikasi
from .sertifikat import berkas_font, berkas_pdf, daftar_font, terbitkan

bp = Blueprint("main", __name__)

# 10 himbauan — berganti tiap refresh & tiap beberapa saat.
HIMBAUAN = [
    "Layanan Agenda dan Sertifikat Digital untuk Semua Kegiatan.",
    "Agenda Jelas, Kehadiran Tercatat, Sertifikat Terbit Otomatis.",
    "Satu Kegiatan, Satu Nomor, Satu Bukti Sah.",
    "Administrasi Rapi, Pelayanan Cepat.",
    "Setiap Peserta Berhak Atas Bukti Partisipasinya.",
    "Pantau Agenda, Catat Kehadiran, Unduh Sertifikat.",
    "Layanan Sertifikat Digital dari Ujung ke Ujung.",
    "Tertib Administrasi untuk Pelayanan yang Lebih Baik.",
    "Verifikasi Sertifikat Kapan Saja, Di Mana Saja.",
    "Kehadiran Anda Tercatat, Kemajuan Anda Terbukti.",
]


@bp.route("/")
def landing():
    """Halaman publik: hanya agenda HARI INI dan BESOK yang diizinkan tampil oleh admin.

    - Sakelar global: Pengaturan › Halaman Publik ("publik_tampil_agenda").
    - Per kegiatan: centang "Tampil di halaman publik" (Kegiatan.tampil_publik).
    - Agenda yang sudah lewat tidak ditampilkan; peserta melihatnya di dashboard masing-masing.
    """
    now = datetime.now()
    hari_ini = now.date()
    besok = hari_ini + timedelta(days=1)
    aktif = Pengaturan.ambil("publik_tampil_agenda") == "1"
    hari, esok = [], []
    if aktif:
        rentang_akhir = datetime.combine(besok + timedelta(days=1), datetime.min.time())
        calon = (Kegiatan.query.filter(Kegiatan.tampil_publik.is_(True), Kegiatan.mulai < rentang_akhir,
                                       Kegiatan.selesai >= now)
                 .order_by(Kegiatan.mulai).all())
        hari = [k for k in calon if k.mulai.date() <= hari_ini]
        esok = [k for k in calon if k.mulai.date() == besok]
    # Agenda dengan presensi sedang dibuka → tombol "Isi Absensi" langsung di hero (1 klik).
    absensi_aktif = next((k for k in hari + esok if k.presensi_dibuka), None)
    himbauan_awal = random.randrange(len(HIMBAUAN))
    tampil = Pengaturan.ambil("tampil_template") or "bawaan"
    if tampil not in TAMPIL_PUBLIK:
        tampil = "bawaan"
    return render_template(TAMPIL_PUBLIK[tampil], aktif=aktif, hari=hari, esok=esok, hari_ini=now,
                           besok=now + timedelta(days=1), waktu_buka=timedelta(minutes=30),
                           absensi_aktif=absensi_aktif, himbauan=HIMBAUAN[himbauan_awal],
                           himbauan_awal=himbauan_awal, himbauan_daftar=HIMBAUAN)


@bp.route("/flyer/<int:kid>")
def flyer(kid: int):
    """Flyer/poster kegiatan untuk halaman absensi publik."""
    from flask import current_app
    from pathlib import Path
    k = db.get_or_404(Kegiatan, kid)
    if not k.flyer:
        abort(404)
    berkas = Path(current_app.instance_path) / "flyer" / Path(k.flyer).name
    if not berkas.is_file():
        abort(404)
    return send_file(berkas, mimetype="image/jpeg", max_age=3600)


@bp.route("/agenda/<int:kid>/info.json")
def agenda_info(kid: int):
    """Info agenda publik untuk kalender (tanpa login)."""
    if Pengaturan.ambil("publik_tampil_agenda") != "1":
        return jsonify({"ok": False}), 404
    k = Kegiatan.query.filter_by(id=kid, tampil_publik=True).first()
    if not k:
        return jsonify({"ok": False}), 404
    return jsonify({
        "ok": True,
        "judul": k.judul,
        "kategori": k.info_kategori["label"],
        "warna": k.info_kategori["warna"],
        "status": k.status,
        "tanggal": k.mulai.strftime("%d %B %Y"),
        "jam": k.mulai.strftime("%H.%M") + "–" + k.selesai.strftime("%H.%M") + " WIB",
        "tempat": k.tempat or "-",
        "mode": {"offline": "Luring (tatap muka)", "online": "Daring", "hybrid": "Hybrid"}.get(k.mode, k.mode),
        "jp": k.total_jp if k.ber_jp else None,
        "deskripsi": k.deskripsi or "",
        "presensi_dibuka": k.presensi_dibuka,
        "absensi_url": url_for("main.absensi", kid=k.slug) if k.presensi_dibuka else None,
    })


@bp.route("/kalender.json")
def kalender_json():
    """Data agenda publik untuk kalender (tanpa login): ?bulan=1&tahun=2026."""
    try:
        bulan = int(request.args.get("bulan", datetime.now().month))
        tahun = int(request.args.get("tahun", datetime.now().year))
    except (TypeError, ValueError):
        bulan, tahun = datetime.now().month, datetime.now().year
    if not (1 <= bulan <= 12 and 2000 <= tahun <= 2100):
        bulan, tahun = datetime.now().month, datetime.now().year

    semua = request.args.get("semua") == "1" and current_user.is_authenticated and (current_user.is_admin or current_user.is_panitia)
    aktif = semua or Pengaturan.ambil("publik_tampil_agenda") == "1"
    kegiatan = []
    if aktif:
        awal = datetime(tahun, bulan, 1)
        akhir = datetime(tahun + 1, 1, 1) if bulan == 12 else datetime(tahun, bulan + 1, 1)
        query = Kegiatan.query.filter(Kegiatan.mulai < akhir, Kegiatan.selesai >= awal)
        if not semua:
            query = query.filter(Kegiatan.tampil_publik.is_(True))
        calon = query.order_by(Kegiatan.mulai).all()
        for k in calon:
            info = k.info_kategori
            kegiatan.append({
                "id": k.id,
                "judul": k.judul,
                "tanggal": k.mulai.strftime("%Y-%m-%d"),
                "tanggal_akhir": k.selesai.strftime("%Y-%m-%d"),
                "jam": k.mulai.strftime("%H.%M"),
                "kategori": info["label"],
                "warna": info["warna"],
                "tempat": k.tempat or "",
                "url": url_for("main.detail", kid=k.id),
                "url_admin": url_for("admin.kegiatan_detail", kid=k.id),
            })
    return jsonify({"bulan": bulan, "tahun": tahun, "aktif": aktif, "kegiatan": kegiatan})


# ---- Absensi publik tanpa login --------------------------------------------
_percobaan: dict[str, list[float]] = defaultdict(list)


def _terblokir(maks: int = 15, detik: int = 600) -> bool:
    """Hanya percobaan GAGAL yang dihitung (peserta satu Wi-Fi kantor berbagi IP)."""
    ip = request.remote_addr or "-"
    batas = time.time() - detik
    _percobaan[ip] = [t for t in _percobaan[ip] if t > batas]
    return len(_percobaan[ip]) >= maks


def _catat_gagal() -> None:
    _percobaan[request.remote_addr or "-"].append(time.time())


@bp.route("/hadir/<kid>", methods=["GET", "POST"])
@bp.route("/h/<kid>", methods=["GET", "POST"])
def absensi(kid: str):
    """Peserta mengisi data diri + kode absensi. URL memakai slug judul kegiatan."""
    k = Kegiatan.query.filter_by(slug=kid).first()
    if k is None:
        if not kid.isdigit():
            abort(404)
        k = db.get_or_404(Kegiatan, int(kid))
    f = request.form
    if request.method == "POST":
        if _terblokir():
            flash("Terlalu banyak percobaan dari perangkat ini. Coba lagi beberapa menit lagi.", "danger")
            return render_template("absensi.html", k=k, f=f), 429
        nama = " ".join(f.get("nama", "").split())
        email = f.get("email", "").strip().lower()
        nip = "".join(ch for ch in f.get("nip", "") if ch.isdigit()) or None
        no_hp = "".join(ch for ch in f.get("no_hp", "") if ch.isdigit() or ch == "+")
        jabatan = f.get("jabatan", "").strip()
        instansi = " ".join(f.get("instansi", "").split())[:150]
        kode = f.get("kode", "").strip().upper()

        galat = None
        if not k.presensi_dibuka:
            galat = "Absensi untuk kegiatan ini belum dibuka atau sudah ditutup."
        elif not nama or not jabatan or not no_hp or not instansi:
            galat = "Nama, instansi, jabatan, dan nomor HP wajib diisi."
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            galat = "Email tidak valid."
        elif nip and len(nip) != 18:
            galat = "NIP/ID pegawai harus 18 digit (kosongkan bila tidak ada)."
        elif not (8 <= len(no_hp) <= 15):
            galat = "Nomor HP tidak valid."
        elif kode != (k.kode_presensi or "").upper():
            galat = "Kode absensi salah. Tanyakan kode kepada panitia."
        if not galat:
            u = User.query.filter_by(email=email).first()
            pemilik_nip = User.query.filter_by(nip=nip).first() if nip else None
            if pemilik_nip and u and pemilik_nip.id != u.id or pemilik_nip and not u:
                galat = "NIP tersebut sudah terdaftar dengan email lain. Gunakan email yang sama seperti sebelumnya."
            elif u and u.nip and nip and u.nip != nip:
                galat = "Email tersebut terdaftar dengan NIP berbeda."
        if galat:
            _catat_gagal()
            flash(galat, "danger")
            return render_template("absensi.html", k=k, f=f), 400

        # Aktivasi otomatis bila notifikasi email tersedia: kata sandi dikirim sekali ke email.
        sandi_baru = None
        auto_aktif = notifikasi.dikonfigurasi()
        if not u:
            if auto_aktif:
                u = User(nama=nama, email=email, nip=nip, jabatan=jabatan, no_hp=no_hp,
                         instansi=instansi, role="peserta", aktif=True)
                sandi_baru = secrets.token_urlsafe(9)
                u.set_password(sandi_baru)
            else:
                u = User.tamu(nama=nama, email=email, nip=nip, jabatan=jabatan, no_hp=no_hp,
                              instansi=instansi)
            db.session.add(u)
            db.session.flush()
        else:  # lengkapi data yang masih kosong, tidak menimpa data akun aktif
            aktifkan = auto_aktif and not u.aktif and not (u.is_admin or u.is_panitia)
            if aktifkan:
                sandi_baru = secrets.token_urlsafe(9)
                u.set_password(sandi_baru)
                u.aktif = True
            u.nip = u.nip or nip
            u.no_hp = u.no_hp or no_hp
            u.jabatan = u.jabatan or jabatan
            u.instansi = u.instansi or instansi
            if not u.aktif or aktifkan:
                u.nama = nama
        p = Pendaftaran.query.filter_by(user_id=u.id, kegiatan_id=k.id).first()
        if not p:
            p = Pendaftaran(user_id=u.id, kegiatan_id=k.id, sumber="absensi")
            db.session.add(p)
        sudah = p.hadir
        p.tandai_hadir()
        db.session.commit()
        if sandi_baru:
            notifikasi.email_akun_aktif(u, sandi_baru)
        return render_template("absensi_sukses.html", k=k, p=p, u=u, sudah=sudah)
    return render_template("absensi.html", k=k, f={})


@bp.route("/dashboard")
@login_required
def dashboard():
    """Satu pintu dashboard: tampilan berbeda untuk admin dan peserta."""
    now = datetime.now()
    semua = Kegiatan.query.order_by(Kegiatan.mulai).all()
    berlangsung = [k for k in semua if k.status == "berlangsung"]
    mendatang = [k for k in semua if k.status == "mendatang"]
    selesai = [k for k in semua if k.status == "selesai"]

    milik = {p.kegiatan_id: p for p in current_user.pendaftaran}
    sertifikat_saya = [p for p in current_user.pendaftaran if p.bisa_unduh]
    jp_saya = sum(p.kegiatan.total_jp for p in sertifikat_saya)

    if current_user.is_admin or current_user.is_panitia:
        per_kategori = Counter(k.kategori for k in semua)
        chart = {
            "label": [KATEGORI[c]["label"] for c in KATEGORI if per_kategori.get(c)],
            "data": [per_kategori[c] for c in KATEGORI if per_kategori.get(c)],
        }
        bulan_ini = [k for k in semua if (k.mulai.year, k.mulai.month) == (now.year, now.month)]
        terdaftar = sum(len(k.pendaftaran) for k in bulan_ini)
        rasio = (sum(k.jumlah_hadir for k in bulan_ini) / terdaftar * 100) if terdaftar else 0
        stat = {
            "berlangsung": len(berlangsung),
            "mendatang": len(mendatang),
            "selesai_bulan_ini": sum(1 for k in selesai if (k.selesai.year, k.selesai.month) == (now.year, now.month)),
            "total_terbit": Pendaftaran.query.filter(Pendaftaran.nomor_sertifikat.isnot(None)).count(),
        }

        # ---- Ringkasan gaya CRM: data nyata, bukan angka contoh ----
        pendaftaran = Pendaftaran.query.all()
        hadir_semua = [p for p in pendaftaran if p.hadir]
        terbit_semua = [p for p in pendaftaran if p.terbit]
        nama_bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]

        def bulan_lalu(n=6):
            hasil = []
            for i in range(n - 1, -1, -1):
                y, m = now.year, now.month - i
                while m <= 0:
                    m += 12
                    y -= 1
                hasil.append((y, m))
            return hasil

        def di_bulan(waktu, y, m):
            return bool(waktu) and (waktu.year, waktu.month) == (y, m)

        def di_hari(waktu):
            return bool(waktu) and waktu.date() == now.date()

        bulan = bulan_lalu()
        bulanan = {
            "label": [nama_bulan[m - 1] for _, m in bulan],
            "data": [sum(1 for k in semua if di_bulan(k.mulai, y, m)) for y, m in bulan],
        }
        hadir_bulan = [sum(1 for p in hadir_semua if di_bulan(p.waktu_hadir, y, m)) for y, m in bulan]
        terbit_bulan = [sum(1 for p in terbit_semua if di_bulan(p.terbit, y, m)) for y, m in bulan]
        total_p = len(pendaftaran)
        total_hadir = len(hadir_semua)
        hadir_hari_ini = sum(1 for p in hadir_semua if di_hari(p.waktu_hadir))
        terdaftar_hari_ini = sum(1 for k in semua if k.mulai.date() == now.date() for _ in k.pendaftaran)
        mini = [
            {
                "judul": "Tingkat Kehadiran", "jenis": "persen", "naik": True,
                "angka": round(rasio, 1), "satuan": "%",
                "bagian": [("Keseluruhan", round(total_hadir / total_p * 100, 1) if total_p else 0),
                           ("Bulan ini", round(rasio, 1)),
                           ("Hari ini", round(hadir_hari_ini / terdaftar_hari_ini * 100, 1) if terdaftar_hari_ini else 0)],
                "spark": hadir_bulan, "warna": 1,
            },
            {
                "judul": "Sertifikat Terbit", "jenis": "angka", "naik": True,
                "angka": len(terbit_semua),
                "bagian": [("Total", len(terbit_semua)),
                           ("Bulan ini", sum(1 for p in terbit_semua if di_bulan(p.terbit, now.year, now.month))),
                           ("Hari ini", sum(1 for p in terbit_semua if di_hari(p.terbit)))],
                "spark": terbit_bulan, "warna": 3,
            },
            {
                "judul": "Presensi Tercatat", "jenis": "angka", "naik": True,
                "angka": total_hadir,
                "bagian": [("Total", total_hadir),
                           ("Bulan ini", sum(1 for p in hadir_semua if di_bulan(p.waktu_hadir, now.year, now.month))),
                           ("Hari ini", hadir_hari_ini)],
                "spark": hadir_bulan, "warna": 4,
            },
        ]

        feeds = []
        for p in sorted(hadir_semua, key=lambda p: p.waktu_hadir or now, reverse=True)[:5]:
            feeds.append({"ikon": "fa-user-check", "warna": 1, "judul": f"{p.user.nama} hadir",
                          "detail": p.kegiatan.judul, "waktu": p.waktu_hadir})
        if not feeds:
            for k in sorted(semua, key=lambda k: k.dibuat or now, reverse=True)[:5]:
                feeds.append({"ikon": "fa-calendar-plus", "warna": 2, "judul": "Kegiatan dibuat",
                              "detail": k.judul, "waktu": k.dibuat})

        pembaruan = []
        for p in terbit_semua:
            pembaruan.append({"waktu": p.terbit, "ikon": "fa-certificate", "warna": 3,
                              "judul": "Sertifikat terbit", "detail": f"{p.user.nama} · {p.kegiatan.judul}"})
        for p in hadir_semua:
            if p.waktu_hadir:
                pembaruan.append({"waktu": p.waktu_hadir, "ikon": "fa-fingerprint", "warna": 1,
                                  "judul": "Presensi tercatat", "detail": f"{p.user.nama} · {p.kegiatan.judul}"})
        for k in semua:
            if k.dibuat:
                pembaruan.append({"waktu": k.dibuat, "ikon": "fa-calendar-alt", "warna": 2,
                                  "judul": "Kegiatan dibuat", "detail": k.judul})
        pembaruan.sort(key=lambda e: e["waktu"] or now, reverse=True)

        # "Baru Selesai": 5 kegiatan per halaman (?hal_selesai=N)
        per_hal = 5
        urut_selesai = sorted(selesai, key=lambda k: k.selesai, reverse=True)
        jml_hal_selesai = max(1, -(-len(urut_selesai) // per_hal))
        hal_selesai = min(max(request.args.get("hal_selesai", 1, type=int) or 1, 1), jml_hal_selesai)

        return render_template(
            "dashboard.html",
            berlangsung=berlangsung,
            mendatang=mendatang[:6],
            terakhir=urut_selesai[(hal_selesai - 1) * per_hal:hal_selesai * per_hal],
            hal_selesai=hal_selesai,
            jml_hal_selesai=jml_hal_selesai,
            total_selesai=len(urut_selesai),
            terbaru=sorted(semua, key=lambda k: k.mulai, reverse=True)[:9],
            milik=milik,
            rasio=rasio,
            stat=stat,
            chart=chart,
            bulanan=bulanan,
            mini=mini,
            feeds=feeds,
            pembaruan=pembaruan[:5],
        )

    # Peserta: agenda yang terbuka untuk umum atau yang ia ikuti, serta riwayat miliknya.
    berlangsung = [k for k in berlangsung if k.tampil_publik or k.id in milik]
    mendatang = sorted((k for k in mendatang if k.tampil_publik or k.id in milik),
                       key=lambda k: k.mulai)[:6]
    riwayat = sorted((p for p in current_user.pendaftaran if p.kegiatan.status == "selesai"),
                     key=lambda p: p.kegiatan.mulai, reverse=True)
    stat = {
        "diikuti": len(current_user.pendaftaran),
        "hadir": sum(1 for p in current_user.pendaftaran if p.hadir),
        "sertifikat": len(sertifikat_saya),
        "jp": jp_saya,
    }
    return render_template(
        "dashboard_pengguna.html",
        berlangsung=berlangsung,
        mendatang=mendatang,
        riwayat=riwayat[:8],
        milik=milik,
        stat=stat,
        sertifikat=sorted(sertifikat_saya, key=lambda p: p.terbit or now, reverse=True)[:5],
    )


@bp.route("/agenda")
@login_required
def agenda():
    tab = request.args.get("tab", "semua")
    if tab not in ("mendatang", "berlangsung", "selesai"):
        tab = "semua"
    kat = request.args.get("kategori", "")
    if kat not in KATEGORI:
        kat = ""
    q = request.args.get("q", "").strip()
    now = datetime.now()

    milik = {p.kegiatan_id: p for p in current_user.pendaftaran}
    syarat = []
    if kat:
        syarat.append(Kegiatan.kategori == kat)
    if q:
        like = f"%{q}%"
        syarat.append(or_(Kegiatan.judul.ilike(like), Kegiatan.tempat.ilike(like)))
    if not (current_user.is_admin or current_user.is_panitia):
        # Peserta: agenda lampau hanya yang ia ikuti; agenda aktif yang terbuka untuk umum atau yang ia ikuti.
        syarat.append(or_(Kegiatan.id.in_(milik),
                          and_(Kegiatan.tampil_publik.is_(True), Kegiatan.selesai >= now)))

    status_syarat = {
        "semua": [],
        "mendatang": [Kegiatan.mulai > now],
        "berlangsung": [Kegiatan.mulai <= now, Kegiatan.selesai >= now],
        "selesai": [Kegiatan.selesai < now],
    }
    aktif = status_syarat[tab]
    hitung = lambda extra: db.session.scalar(
        select(func.count()).select_from(Kegiatan).where(*(syarat + extra)))
    stat = {k: hitung(v) for k, v in status_syarat.items()}

    stmt = select(Kegiatan).where(*(syarat + aktif)).order_by(Kegiatan.mulai.desc())
    pag = db.paginate(stmt, page=request.args.get("halaman", 1, type=int) or 1,
                      per_page=20, error_out=False)
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    return render_template("agenda.html", pag=pag, tab=tab, kat=kat, q=q, milik=milik, stat=stat,
                           hal_awal=awal, hal_akhir=akhir)


@bp.route("/agenda/<int:kid>")
@login_required
def detail(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    p = Pendaftaran.query.filter_by(user_id=current_user.id, kegiatan_id=k.id).first()
    # Agenda lampau hanya untuk peserta kegiatan tsb.; agenda tertutup hanya untuk yang terdaftar
    if not (current_user.is_admin or current_user.is_panitia) and not p and (k.status == "selesai" or not k.tampil_publik):
        abort(404)
    return render_template("detail.html", k=k, p=p)


@bp.post("/agenda/<int:kid>/daftar")
@login_required
def daftar(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    if k.status == "selesai":
        flash("Kegiatan sudah selesai.", "warning")
    elif not Pendaftaran.query.filter_by(user_id=current_user.id, kegiatan_id=k.id).first():
        db.session.add(Pendaftaran(user_id=current_user.id, kegiatan_id=k.id))
        db.session.commit()
        flash("Anda terdaftar pada kegiatan ini.", "success")
    return redirect(url_for("main.detail", kid=k.id))


@bp.post("/agenda/<int:kid>/presensi")
@login_required
def presensi(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    kode = request.form.get("kode", "").strip().upper()
    if not k.presensi_dibuka:
        flash("Presensi belum dibuka atau sudah ditutup.", "warning")
    elif kode != (k.kode_presensi or "").upper():
        flash("Kode presensi salah.", "danger")
    else:
        p = Pendaftaran.query.filter_by(user_id=current_user.id, kegiatan_id=k.id).first()
        if not p:
            p = Pendaftaran(user_id=current_user.id, kegiatan_id=k.id)
            db.session.add(p)
        p.tandai_hadir()
        db.session.commit()
        flash(f"Presensi tercatat pukul {p.waktu_hadir:%H.%M}. Sertifikat terbit otomatis setelah kegiatan selesai.", "success")
    return redirect(url_for("main.detail", kid=k.id))


@bp.route("/dashboard-saya")
@login_required
def dashboard_saya():
    """Alias lama: dashboard peserta dan admin kini satu pintu."""
    return redirect(url_for("main.dashboard"))


@bp.route("/sertifikat")
@login_required
def sertifikat_saya():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "semua")
    if status not in ("tersedia", "menunggu"):
        status = "semua"
    tahun = request.args.get("tahun", "")

    semua = sorted((p for p in current_user.pendaftaran if p.hadir),
                   key=lambda p: p.kegiatan.mulai, reverse=True)
    stat = {
        "semua": len(semua),
        "tersedia": sum(1 for p in semua if p.nomor_sertifikat),
        "menunggu": sum(1 for p in semua if not p.nomor_sertifikat),
        "jp": sum(p.kegiatan.total_jp for p in semua if p.nomor_sertifikat),
    }

    syarat = [Pendaftaran.user_id == current_user.id, Pendaftaran.hadir.is_(True)]
    if q:
        like = f"%{q}%"
        syarat.append(or_(Kegiatan.judul.ilike(like), Pendaftaran.nomor_sertifikat.ilike(like)))
    if tahun.isdigit():
        syarat += [Kegiatan.mulai >= datetime(int(tahun), 1, 1),
                   Kegiatan.mulai < datetime(int(tahun) + 1, 1, 1)]
    if status == "tersedia":
        syarat.append(Pendaftaran.nomor_sertifikat.isnot(None))
    elif status == "menunggu":
        syarat.append(Pendaftaran.nomor_sertifikat.is_(None))

    pag = db.paginate(select(Pendaftaran).join(Kegiatan).where(*syarat)
                      .order_by(Kegiatan.mulai.desc()),
                      page=request.args.get("halaman", 1, type=int) or 1, per_page=20, error_out=False)
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    daftar_tahun = sorted({p.kegiatan.mulai.year for p in semua}, reverse=True)
    return render_template("sertifikat_saya.html", pag=pag, stat=stat, q=q, status=status,
                           tahun=tahun, daftar_tahun=daftar_tahun, hal_awal=awal, hal_akhir=akhir)


@bp.route("/sertifikat/<int:pid>/unduh")
@login_required
def unduh(pid: int):
    """Unduh sertifikat — WAJIB login, hanya pemilik (atau admin)."""
    p = db.get_or_404(Pendaftaran, pid)
    if p.user_id != current_user.id and not (current_user.is_admin or current_user.is_panitia):
        abort(403)
    if not p.nomor_sertifikat:
        if terbitkan(p):  # penerbitan otomatis bila sudah memenuhi syarat
            db.session.commit()
        else:
            flash("Sertifikat belum tersedia: harus hadir dan kegiatan telah selesai.", "warning")
            return redirect(url_for("main.detail", kid=p.kegiatan_id))
    path = berkas_pdf(p)
    p.jumlah_unduh = (p.jumlah_unduh or 0) + 1
    db.session.commit()
    nama = "".join(ch if ch.isalnum() else "_" for ch in p.user.nama).strip("_")
    return send_file(path, mimetype="application/pdf", as_attachment=request.args.get("lihat") is None,
                     download_name=f"Sertifikat_{nama}_{p.kegiatan_id}.pdf")


@bp.route("/verifikasi/<kode>")
def verifikasi(kode: str):
    """Publik: hasil scan QR sertifikat — verifikasi + pratinjau dokumen, tanpa login."""
    p = Pendaftaran.query.filter_by(kode_verifikasi=kode).first()
    m = SertifikatItem.query.filter_by(kode_verifikasi=kode).first()
    return render_template("verifikasi.html", p=p, m=m, kode=kode)


@bp.route("/verifikasi/<kode>/sertifikat.pdf")
def sertifikat_pratinjau(kode: str):
    """PDF sertifikat untuk pratinjau publik. Hanya untuk kode yang sudah terbit."""
    p = Pendaftaran.query.filter_by(kode_verifikasi=kode).first()
    if p:
        if not p.bisa_unduh:
            abort(404)
        path = berkas_pdf(p)
    else:
        m = SertifikatItem.query.filter_by(kode_verifikasi=kode).first()
        if not m or not m.bisa_unduh:
            abort(404)
        from . import massal
        path = massal.berkas_item(m, m.batch)
    respons = send_file(path, mimetype="application/pdf", as_attachment=False,
                        download_name=f"Sertifikat-{kode}.pdf")
    respons.headers["Cache-Control"] = "no-store"
    return respons


@bp.get("/hadir/<int:kid>/qrcode.png")
def absensi_qrcode(kid: int):
    """QR presensi publik: pindai → langsung membuka halaman absensi kegiatan."""
    import io
    import segno
    k = db.get_or_404(Kegiatan, kid)
    url = url_for("main.absensi", kid=k.slug, _external=True)
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=8, border=2)
    buf.seek(0)
    return send_file(buf, mimetype="image/png")


@bp.get("/api/kegiatan/cari")
@login_required
def cari_kegiatan():
    """Saran pencarian toolbar — judul/tempat kegiatan nyata, tanpa data contoh."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify([])
    like = f"%{q}%"
    hasil = (Kegiatan.query.filter(or_(Kegiatan.judul.ilike(like), Kegiatan.tempat.ilike(like)))
             .order_by(Kegiatan.mulai.desc()).limit(8).all())
    admin = current_user.is_admin or current_user.is_panitia
    return jsonify([{
        "judul": k.judul,
        "tanggal": k.mulai.strftime("%d %b %Y"),
        "url": url_for("admin.kegiatan_detail", kid=k.id) if admin else url_for("main.detail", kid=k.id),
    } for k in hasil])


@bp.route("/notifikasi.json")
@login_required
def notifikasi_json():
    """Sertifikat baru bagi user yang belum dibaca lewat lonceng."""
    syarat = [Pendaftaran.user_id == current_user.id, Pendaftaran.nomor_sertifikat.isnot(None)]
    if current_user.notifikasi_dibaca:
        syarat.append(Pendaftaran.terbit > current_user.notifikasi_dibaca)
    elif current_user.dibuat:
        syarat.append(Pendaftaran.terbit >= current_user.dibuat)
    jumlah = db.session.scalar(select(func.count()).select_from(Pendaftaran).where(*syarat))
    items = db.session.scalars(select(Pendaftaran).where(*syarat)
                               .order_by(Pendaftaran.terbit.desc()).limit(10)).all()
    return jsonify({
        "jumlah": jumlah or 0,
        "items": [{
            "kegiatan": p.kegiatan.judul,
            "nomor": p.nomor_sertifikat,
            "tanggal": p.terbit.strftime("%d %b %Y") if p.terbit else "",
            "url": url_for("main.sertifikat_saya"),
        } for p in items],
    })


@bp.post("/notifikasi/baca")
@login_required
def notifikasi_baca():
    """Tandai semua notifikasi sertifikat sebagai dibaca."""
    current_user.notifikasi_dibaca = datetime.now()
    db.session.commit()
    return jsonify({"ok": True})


# ---- Petunjuk penggunaan ----
@bp.route("/petunjuk.pdf")
def petunjuk_pdf():
    """Petunjuk lengkap bergambar (dibuat dengan alat/buat_petunjuk.py).
    ?unduh=1 untuk mengunduh; tanpa itu dibuka di browser."""
    import os
    from flask import current_app
    unduh = request.args.get("unduh") == "1"
    berkas = os.path.join(current_app.static_folder, "petunjuk", "Petunjuk_Penggunaan_SIMA.pdf")
    if os.path.isfile(berkas):
        return send_file(berkas, mimetype="application/pdf", as_attachment=unduh,
                         download_name="Petunjuk_Penggunaan_SIMA.pdf", max_age=3600)
    buf = _buat_pdf_petunjuk()
    return send_file(buf, mimetype="application/pdf", as_attachment=unduh,
                     download_name="Petunjuk_Penggunaan_SIMA.pdf")


def _buat_pdf_petunjuk():
    import io
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem, Image
    import os
    from flask import current_app

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm)
    styles = getSampleStyleSheet()
    judul = ParagraphStyle("Judul", parent=styles["Title"], fontSize=18, spaceAfter=12)
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=14, spaceBefore=12, spaceAfter=6)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=12, spaceBefore=8, spaceAfter=4)
    normal = ParagraphStyle("Normal", parent=styles["BodyText"], fontSize=10.5, leading=14, spaceAfter=6)
    butir = ParagraphStyle("Butir", parent=normal, leftIndent=14, bulletIndent=4, spaceAfter=3)

    isi = []
    isi.append(Paragraph("Petunjuk Penggunaan", judul))
    isi.append(Paragraph("Sistem Agenda &amp; Sertifikat (SIMA)", h2))
    isi.append(Paragraph("Dokumen ini menjelaskan cara menggunakan aplikasi SIMA untuk mengelola agenda "
                         "kegiatan, presensi, sertifikat, surat pengantar, notulen, dan sertifikat massal.", normal))

    def bagian(judul_bagian, paragraf_list, daftar=None):
        isi.append(Paragraph(judul_bagian, h1))
        for p in paragraf_list:
            isi.append(Paragraph(p, normal))
        if daftar:
            items = [ListItem(Paragraph(d, butir), bulletColor="#475569") for d in daftar]
            isi.append(ListFlowable(items, bulletType="bullet", start="•"))

    bagian("1. Masuk dan Peran Pengguna", [
        "Buka alamat aplikasi, lalu masuk dengan email/NIP dan kata sandi.",
        "Terdapat tiga peran: Administrator, Panitia, dan Peserta.",
        "Administrator mengelola pengaturan dan pengguna; Panitia mengelola kegiatan, peserta, desain, "
        "surat pengantar, sertifikat massal, dan notulen; Peserta melihat agenda dan sertifikat miliknya.",
    ])
    bagian("2. Dashboard", [
        "Dashboard menampilkan ringkasan kegiatan berlangsung, mendatang, selesai, serta statistik kehadiran.",
        "Tombol tambah kegiatan, buat notulen, dan akses cepat tersedia di dashboard administrator/panitia.",
    ])
    bagian("3. Agenda Kegiatan", [
        "Menu Agenda Kegiatan menampilkan seluruh agenda yang dapat diikuti atau dikelola.",
        "Gunakan filter status dan kategori, serta pencarian, untuk menemukan kegiatan.",
        "Admin/panitia dapat menambah, mengubah, dan menghapus kegiatan melalui Kelola Kegiatan.",
    ], [
        "Tambah kegiatan: isi judul, kategori, mode, waktu mulai/selesai, tempat, dan penandatangan.",
        "Unggah flyer/poster agar tampil pada halaman absensi.",
        "Centang 'Tampil di halaman publik' agar agenda muncul di halaman publik.",
    ])
    bagian("4. Peserta dan Kehadiran", [
        "Pada detail kegiatan, tambahkan peserta satu per satu dengan email/NIP atau impor dari Excel.",
        "Status kehadiran dapat diubah dengan tombol Hadir/Belum (terkunci setelah sertifikat terbit).",
        "Peserta dapat mendaftar sendiri setelah login atau mengisi absensi publik.",
    ], [
        "Impor Excel menggunakan templat yang dapat diunduh dari aplikasi.",
        "Absensi publik dibuka 30 menit sebelum kegiatan hingga 60 menit setelah selesai.",
    ])
    bagian("5. Kode Presensi dan QR Code", [
        "Setiap kegiatan memiliki kode presensi 6 karakter yang dapat diperbarui (kode baru).",
        "Kode presensi dapat ditampilkan sebagai QR code; pindai QR untuk membuka form absensi dengan kode terisi.",
        "Bagikan kode/QR kepada peserta agar mereka dapat mengisi absensi.",
    ])
    bagian("6. Sertifikat", [
        "Sertifikat terbit otomatis bagi peserta hadir setelah kegiatan selesai (nomor dan QR verifikasi).",
        "Peserta mengunduh sertifikat dari menu Sertifikat Saya.",
        "Admin/panitia dapat menerbitkan sertifikat manual dari detail kegiatan.",
    ])
    bagian("7. Desain Sertifikat", [
        "Menu Template Desain menyediakan desainer kanvas untuk membuat desain sertifikat.",
        "Desain dapat dijadikan default dan dipilih per kegiatan.",
        "Pratinjau PDF tersedia untuk memeriksa hasil desain.",
    ])
    bagian("8. Surat Pengantar", [
        "Menu Surat Pengantar membuat surat pengantar akumulasi sertifikat dalam format DOCX.",
        "Dapat dibuat secara online atau dari templat Word, dengan nomor Srikandi/aplikasi/manual.",
        "Unduh DOCX lalu unggah ke Srikandi sesuai kebutuhan.",
    ])
    bagian("9. Sertifikat Massal", [
        "Menu Sertifikat Massal membuat ratusan sertifikat sekaligus dari berkas Excel.",
        "Unduh templat Excel, isi data, lalu unggah; hasil dapat diunduh per item atau ZIP.",
    ])
    bagian("10. Notulen Rapat", [
        "Menu Notulen Rapat membuat notulen format baku dari rekaman/transkrip.",
        "Kolom dapat disunting langsung; cetak atau unduh DOCX tersedia.",
    ])
    bagian("11. Pengaturan (Administrator)", [
        "Pengaturan Aplikasi: nama, logo, instansi, tema, SMTP, Masuk dengan Google.",
        "Pengaturan Penomoran: formula dan kode sesuai Tata Naskah Dinas.",
        "Pengguna: kelola akun dan peran (admin/panitia/peserta).",
    ])
    isi.append(Spacer(1, 12))
    isi.append(Paragraph("Peta Aplikasi (Menu)", h1))
    peta = [
        "Dashboard — ringkasan, statistik, akses cepat",
        "Agenda Kegiatan — daftar, filter, kalender, detail",
        "   └─ Detail Kegiatan — Peserta & Kehadiran, Kode Presensi/QR, Materi & JP",
        "Sertifikat Saya — daftar dan unduh sertifikat",
        "Kelola Kegiatan (Admin/Panitia) — tambah/ubah/hapus, peserta, materi",
        "Surat Pengantar — buat dan unduh DOCX",
        "Notulen Rapat — buat, sunting, cetak/unduh",
        "Template Desain — desainer sertifikat",
        "Sertifikat Massal — impor Excel, unduh ZIP",
        "Pengaturan (Admin) — aplikasi, penomoran, pengguna",
        "Profil — ubah data dan kata sandi",
    ]
    for baris in peta:
        isi.append(Paragraph(baris, normal))

    isi.append(Paragraph("Langkah-Langkah Penggunaan", h1))
    langkah = [
        "1. Masuk dengan akun sesuai peran.",
        "2. Lihat Dashboard untuk ringkasan kegiatan.",
        "3. Buka Agenda Kegiatan untuk melihat/mengikuti agenda.",
        "4. Admin/Panitia: Kelola Kegiatan → tambah kegiatan, peserta, materi, flyer.",
        "5. Bagikan kode presensi/QR; peserta mengisi absensi.",
        "6. Setelah kegiatan selesai, terbitkan sertifikat; peserta mengunduh di Sertifikat Saya.",
        "7. Buat Surat Pengantar/Notulen/Sertifikat Massal bila diperlukan.",
        "8. Admin: atur Pengaturan aplikasi dan penomoran.",
    ]
    for l in langkah:
        isi.append(Paragraph(l, normal))

    isi.append(Paragraph("Tangkapan Layar Aplikasi", h1))

    def tambah_gambar(nama, keterangan):
        path = os.path.join(current_app.static_folder, "img", "petunjuk", nama)
        if os.path.isfile(path):
            isi.append(Paragraph(keterangan, h2))
            isi.append(Image(path, width=16 * cm, height=9 * cm))
            isi.append(Spacer(1, 8))

    tambah_gambar("landing.png", "Gambar 1. Halaman publik (landing)")
    tambah_gambar("agenda.png", "Gambar 2. Kalender dan daftar agenda")
    tambah_gambar("login.png", "Gambar 3. Halaman masuk")

    isi.append(Spacer(1, 12))
    isi.append(Paragraph("Petunjuk ini dapat diunduh ulang kapan saja melalui menu Petunjuk (ikon buku) di toolbar.", normal))

    doc.build(isi)
    buf.seek(0)
    return buf


# ---- Font untuk desainer (dipakai bersama dengan generator PDF) ----
@bp.route("/fonts.json")
@login_required
def fonts_json():
    return jsonify(daftar_font())


@bp.route("/fonts/<path:family>/<gaya>.ttf")
@login_required
def font_file(family: str, gaya: str):
    path = berkas_font(family, gaya)
    if not path:
        abort(404)
    return send_file(path, mimetype="font/ttf", max_age=86400)
