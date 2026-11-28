"""Panel admin: kegiatan, materi & JP, peserta/kehadiran, desain sertifikat, pengaturan."""
from __future__ import annotations

import base64
import binascii
import io
import json
import re
import secrets
import time
from datetime import date, datetime
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user
from PIL import Image
from sqlalchemy import func, or_, select

from .auth import admin_required, panitia_required
from .models import KATEGORI, Kegiatan, Materi, Pendaftaran, Pengaturan, SertifikatBatch, SertifikatItem, SuratPengantar, TAMPIL_PUBLIK, TEMA_MODE, TEMA_WARNA, Template, User, _kode_presensi, db
from .sertifikat import KANVAS, PLACEHOLDER, terbitkan

bp = Blueprint("admin", __name__)


def _dt(nilai: str) -> datetime | None:
    try:
        return datetime.strptime(nilai, "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None


# ======================================================================
#  Flyer kegiatan (poster webinar/rapat yang tampil di halaman absensi)
# ======================================================================
def _folder_flyer() -> Path:
    f = Path(current_app.instance_path) / "flyer"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _hapus_flyer(k: Kegiatan) -> None:
    if k.flyer:
        (_folder_flyer() / Path(k.flyer).name).unlink(missing_ok=True)
        k.flyer = None


def _simpan_flyer(k: Kegiatan, berkas) -> bool:
    """Validasi & simpan ulang gambar flyer sebagai JPEG (maks. 2000 px). False bila bukan gambar."""
    try:
        img = Image.open(berkas.stream)
        img.load()
    except Exception:
        return False
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        latar = Image.new("RGB", img.size, (255, 255, 255))
        latar.paste(img, mask=img.getchannel("A"))
        img = latar
    else:
        img = img.convert("RGB")
    img.thumbnail((2000, 2000))
    nama = f"kegiatan_{k.id}_{int(time.time())}.jpg"
    img.save(_folder_flyer() / nama, "JPEG", quality=88, optimize=True)
    _hapus_flyer(k)
    k.flyer = nama
    return True


# ======================================================================
#  Kegiatan
# ======================================================================
@bp.route("/kegiatan")
@panitia_required
def kegiatan_list():
    tab = request.args.get("tab", "semua")
    if tab not in ("mendatang", "berlangsung", "selesai"):
        tab = "semua"
    kat = request.args.get("kategori", "")
    if kat not in KATEGORI:
        kat = ""
    q = request.args.get("q", "").strip()
    now = datetime.now()

    syarat = []
    if kat:
        syarat.append(Kegiatan.kategori == kat)
    if q:
        like = f"%{q}%"
        syarat.append(or_(Kegiatan.judul.ilike(like), Kegiatan.tempat.ilike(like)))
    status_syarat = {
        "semua": [],
        "berlangsung": [Kegiatan.mulai <= now, Kegiatan.selesai >= now],
        "mendatang": [Kegiatan.mulai > now],
        "selesai": [Kegiatan.selesai < now],
    }
    hitung = lambda extra: db.session.scalar(
        select(func.count()).select_from(Kegiatan).where(*(syarat + extra)))
    stat = {k: hitung(v) for k, v in status_syarat.items()}

    pag = db.paginate(select(Kegiatan).where(*(syarat + status_syarat[tab]))
                      .order_by(Kegiatan.mulai.desc()),
                      page=request.args.get("halaman", 1, type=int) or 1, per_page=20, error_out=False)
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    return render_template("admin/kegiatan_list.html", pag=pag, tab=tab, kat=kat, q=q, stat=stat,
                           hal_awal=awal, hal_akhir=akhir)


@bp.route("/quick-absen", methods=["GET", "POST"])
@panitia_required
def quick_absen():
    """Wizard singkat: beberapa pertanyaan → kegiatan lengkap dengan halaman absensi + QR."""
    if request.method == "POST":
        f = request.form
        judul = f.get("judul", "").strip()
        mulai, selesai = _dt(f.get("mulai")), _dt(f.get("selesai"))
        if not judul or not mulai or not selesai or selesai <= mulai:
            flash("Judul wajib diisi dan waktu selesai harus setelah waktu mulai.", "danger")
            return render_template("admin/quick_absen.html", f=f)
        k = Kegiatan(
            judul=judul,
            kategori=f.get("kategori") if f.get("kategori") in KATEGORI else "rapat",
            mode=f.get("mode") if f.get("mode") in ("offline", "online", "hybrid") else "offline",
            mulai=mulai, selesai=selesai,
            tempat=f.get("tempat", "").strip(),
            deskripsi=f.get("deskripsi", "").strip(),
            kode_presensi=(f.get("kode", "").strip().upper() or _kode_presensi()),
            tampil_publik=bool(f.get("tampil_publik")),
        )
        tpl = Template.query.first()
        if tpl:
            k.template_id = tpl.id
        k.penyelenggara = Pengaturan.ambil("unit_kerja") or None
        db.session.add(k)
        db.session.commit()
        flash("Kegiatan dibuat. Halaman absensi dan QR sudah siap — bagikan QR kepada peserta.", "success")
        return redirect(url_for("admin.kegiatan_detail", kid=k.id))
    return render_template("admin/quick_absen.html", f=None)


@bp.route("/kegiatan/baru", methods=["GET", "POST"])
@bp.route("/kegiatan/<int:kid>/ubah", methods=["GET", "POST"])
@panitia_required
def kegiatan_form(kid: int | None = None):
    k = db.get_or_404(Kegiatan, kid) if kid else Kegiatan(kategori="diklat", mode="offline")
    if request.method == "POST":
        f = request.form
        mulai, selesai = _dt(f.get("mulai")), _dt(f.get("selesai"))
        if not f.get("judul", "").strip() or not mulai or not selesai or selesai <= mulai:
            flash("Judul wajib diisi dan waktu selesai harus setelah waktu mulai.", "danger")
            return render_template("admin/kegiatan_form.html", k=k, templates=Template.query.all(), f=f)
        berkas_flyer = request.files.get("flyer")
        ada_flyer = bool(berkas_flyer and berkas_flyer.filename)
        if ada_flyer and berkas_flyer.mimetype not in ("image/png", "image/jpeg", "image/webp"):
            flash("Flyer harus berupa gambar PNG, JPG, atau WEBP.", "danger")
            return render_template("admin/kegiatan_form.html", k=k, templates=Template.query.all(), f=f)
        k.judul = f["judul"].strip()
        k.kategori = f.get("kategori") if f.get("kategori") in KATEGORI else "rapat"
        k.mode = f.get("mode") if f.get("mode") in ("offline", "online", "hybrid") else "offline"
        k.mulai, k.selesai = mulai, selesai
        k.tempat = f.get("tempat", "").strip()
        tautan = f.get("tautan", "").strip()
        k.tautan = tautan if tautan.startswith(("https://", "http://")) else None
        k.deskripsi = f.get("deskripsi", "").strip()
        k.jp_manual = int(f["jp_manual"]) if f.get("jp_manual", "").isdigit() else None
        k.template_id = int(f["template_id"]) if f.get("template_id", "").isdigit() else None
        k.ttd_nama = f.get("ttd_nama", "").strip()
        k.ttd_jabatan = f.get("ttd_jabatan", "").strip()
        k.ttd_nip = "".join(ch for ch in f.get("ttd_nip", "") if ch.isdigit()) or None
        k.penyelenggara = f.get("penyelenggara", "").strip()[:200] or None
        k.tampil_publik = bool(f.get("tampil_publik"))
        if not kid:
            db.session.add(k)
            db.session.flush()  # perlu id untuk nama berkas flyer
        if f.get("hapus_flyer"):
            _hapus_flyer(k)
        if ada_flyer and not _simpan_flyer(k, berkas_flyer):
            flash("Berkas flyer tidak dapat dibaca sebagai gambar; flyer tidak diganti.", "warning")
        db.session.commit()
        flash("Kegiatan disimpan.", "success")
        return redirect(url_for("admin.kegiatan_detail", kid=k.id))
    return render_template("admin/kegiatan_form.html", k=k, templates=Template.query.all(), f=None)


@bp.route("/kegiatan/<int:kid>")
@panitia_required
def kegiatan_detail(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    peserta = sorted(k.pendaftaran, key=lambda p: p.user.nama)
    q = request.args.get("q", "").strip()
    stmt = select(Pendaftaran).join(User).where(Pendaftaran.kegiatan_id == kid)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(User.nama.ilike(like), User.nip.ilike(like),
                              User.instansi.ilike(like), Pendaftaran.nomor_sertifikat.ilike(like)))
    pag = db.paginate(stmt.order_by(User.nama), page=request.args.get("halaman", 1, type=int) or 1,
                      per_page=10, error_out=False)
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    return render_template("admin/kegiatan_detail.html", k=k, peserta=peserta, pag=pag, q=q,
                           hal_awal=awal, hal_akhir=akhir)


@bp.post("/kegiatan/<int:kid>/hapus")
@panitia_required
def kegiatan_hapus(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    if any(p.nomor_sertifikat for p in k.pendaftaran):
        flash("Kegiatan yang sudah menerbitkan sertifikat tidak dapat dihapus.", "danger")
        return redirect(url_for("admin.kegiatan_detail", kid=kid))
    _hapus_flyer(k)
    from .models import Notulen
    Notulen.query.filter_by(kegiatan_id=k.id).update({"kegiatan_id": None})
    db.session.delete(k)
    db.session.commit()
    flash("Kegiatan dihapus.", "success")
    return redirect(url_for("admin.kegiatan_list"))


@bp.post("/kegiatan/<int:kid>/kode-baru")
@panitia_required
def kode_baru(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    k.kode_presensi = _kode_presensi()
    db.session.commit()
    flash(f"Kode presensi baru: {k.kode_presensi}", "success")
    return redirect(url_for("admin.kegiatan_detail", kid=kid))


@bp.route("/kegiatan/<int:kid>/qrcode.png")
@panitia_required
def kegiatan_qrcode(kid: int):
    import io
    import segno
    k = db.get_or_404(Kegiatan, kid)
    url = url_for("main.absensi", kid=k.slug, _external=True)
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=6, border=2)
    buf.seek(0)
    return send_file(buf, mimetype="image/png", max_age=0)


@bp.post("/kegiatan/<int:kid>/materi")
@panitia_required
def materi_tambah(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    judul = request.form.get("judul", "").strip()
    jp = request.form.get("jp", "1")
    if not judul or not jp.isdigit() or not (1 <= int(jp) <= 100):
        flash("Isi judul materi dan JP (1–100).", "danger")
    else:
        db.session.add(Materi(kegiatan=k, judul=judul, narasumber=request.form.get("narasumber", "").strip(),
                              jp=int(jp), urutan=len(k.materi) + 1))
        k.diperbarui = datetime.now()
        db.session.commit()
        flash("Materi ditambahkan.", "success")
    return redirect(url_for("admin.kegiatan_detail", kid=kid) + "#materi")


@bp.post("/materi/<int:mid>/hapus")
@panitia_required
def materi_hapus(mid: int):
    m = db.get_or_404(Materi, mid)
    kid = m.kegiatan_id
    m.kegiatan.diperbarui = datetime.now()
    db.session.delete(m)
    db.session.commit()
    flash("Materi dihapus.", "success")
    return redirect(url_for("admin.kegiatan_detail", kid=kid) + "#materi")


@bp.post("/kegiatan/<int:kid>/peserta")
@panitia_required
def peserta_tambah(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    kunci = request.form.get("email", "").strip().lower()
    u = User.query.filter((User.email == kunci) | (User.nip == kunci)).first()
    if not u:
        flash("Akun tidak ditemukan. Peserta harus mendaftar akun terlebih dahulu.", "danger")
    elif Pendaftaran.query.filter_by(user_id=u.id, kegiatan_id=k.id).first():
        flash(f"{u.nama} sudah terdaftar.", "info")
    else:
        p = Pendaftaran(user_id=u.id, kegiatan_id=k.id)
        if request.form.get("hadir"):
            p.tandai_hadir()
        db.session.add(p)
        db.session.commit()
        flash(f"{u.nama} ditambahkan.", "success")
    return redirect(url_for("admin.kegiatan_detail", kid=kid))


@bp.route("/templat-peserta.xlsx")
@panitia_required
def templat_peserta():
    from .impor import templat_xlsx
    return send_file(io.BytesIO(templat_xlsx()), as_attachment=True, download_name="Templat_Peserta_SIMA.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.post("/kegiatan/<int:kid>/impor-excel")
@panitia_required
def impor_excel(kid: int):
    from .impor import impor_peserta
    k = db.get_or_404(Kegiatan, kid)
    f = request.files.get("berkas")
    if not f or not f.filename.lower().endswith(".xlsx"):
        flash("Unggah berkas Excel .xlsx (gunakan templat dari aplikasi).", "danger")
        return redirect(url_for("admin.kegiatan_detail", kid=kid))
    data = f.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        flash("Berkas Excel maksimal 5 MB.", "danger")
        return redirect(url_for("admin.kegiatan_detail", kid=kid))
    try:
        h = impor_peserta(k, data)
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("admin.kegiatan_detail", kid=kid))
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Impor Excel gagal")
        flash("Berkas tidak dapat dibaca. Pastikan formatnya .xlsx yang valid.", "danger")
        return redirect(url_for("admin.kegiatan_detail", kid=kid))
    flash(f"Impor selesai: {h['ditambahkan']} peserta ditambahkan ({h['akun_baru']} akun baru), "
          f"{h['sudah_ada']} sudah terdaftar, {h['hadir']} ditandai hadir, {len(h['dilewati'])} baris dilewati.",
          "success" if not h["dilewati"] else "warning")
    for alasan in h["dilewati"][:15]:
        flash("Dilewati – " + alasan, "warning")
    return redirect(url_for("admin.kegiatan_detail", kid=kid))


@bp.post("/pendaftaran/<int:pid>/hadir")
@panitia_required
def toggle_hadir(pid: int):
    p = db.get_or_404(Pendaftaran, pid)
    if p.nomor_sertifikat:
        flash("Sertifikat sudah terbit; status kehadiran dikunci.", "warning")
    elif p.hadir:
        p.hadir, p.waktu_hadir = False, None
    else:
        p.tandai_hadir()
    db.session.commit()
    return redirect(url_for("admin.kegiatan_detail", kid=p.kegiatan_id))


@bp.post("/pendaftaran/<int:pid>/hapus")
@panitia_required
def peserta_hapus(pid: int):
    p = db.get_or_404(Pendaftaran, pid)
    kid = p.kegiatan_id
    if p.nomor_sertifikat:
        flash("Peserta yang sudah memiliki sertifikat tidak dapat dihapus.", "danger")
    else:
        db.session.delete(p)
        db.session.commit()
    return redirect(url_for("admin.kegiatan_detail", kid=kid))


@bp.post("/kegiatan/<int:kid>/terbitkan")
@panitia_required
def terbitkan_semua(kid: int):
    k = db.get_or_404(Kegiatan, kid)
    if k.status != "selesai":
        flash("Sertifikat terbit setelah kegiatan selesai.", "warning")
    else:
        n = sum(1 for p in k.pendaftaran if terbitkan(p))
        db.session.commit()
        flash(f"{n} sertifikat baru diterbitkan.", "success")
    return redirect(url_for("admin.kegiatan_detail", kid=kid))


# ======================================================================
#  Desainer sertifikat
# ======================================================================
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _angka(v, lo=-5000.0, hi=5000.0, default=0.0) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _bersihkan_fields(raw: dict) -> dict:
    texts = []
    for t in (raw.get("texts") or [])[:80]:
        texts.append({
            "text": str(t.get("text", ""))[:1000],
            "left": _angka(t.get("left")), "top": _angka(t.get("top")),
            "width": _angka(t.get("width"), 5, 5000, 300),
            "fontSize": _angka(t.get("fontSize"), 4, 400, 20),
            "lineHeight": _angka(t.get("lineHeight"), 0.5, 4, 1.16),
            "charSpacing": _angka(t.get("charSpacing"), -500, 2000, 0),
            "fontFamily": str(t.get("fontFamily", "Times New Roman"))[:60],
            "fontWeight": "bold" if str(t.get("fontWeight")) in ("bold", "700", "800", "900") else "normal",
            "fontStyle": "italic" if t.get("fontStyle") == "italic" else "normal",
            "textAlign": t.get("textAlign") if t.get("textAlign") in ("left", "center", "right", "justify") else "left",
            "fill": t.get("fill") if HEX.match(str(t.get("fill", ""))) else "#000000",
            "underline": bool(t.get("underline")),
            "opacity": _angka(t.get("opacity"), 0, 1, 1),
        })
    qr = [{"left": _angka(q.get("left")), "top": _angka(q.get("top")), "size": _angka(q.get("size"), 10, 2000, 100)}
          for q in (raw.get("qr") or [])[:2]]
    return {"texts": texts, "qr": qr}


def _decode_data_url(nilai: str, prefix: str) -> bytes:
    if not isinstance(nilai, str) or not nilai.startswith(prefix):
        abort(400, "Format gambar tidak valid.")
    try:
        return base64.b64decode(nilai[len(prefix):], validate=True)
    except (binascii.Error, ValueError):
        abort(400, "Gambar rusak.")


def _templat_default_id() -> int:
    try:
        return int(Pengaturan.ambil("template_default") or 0)
    except ValueError:
        return 0


@bp.route("/desain")
@panitia_required
def template_list():
    data = Template.query.order_by(Template.diperbarui.desc()).all()
    pakai = dict(db.session.query(Kegiatan.template_id, func.count(Kegiatan.id))
                 .filter(Kegiatan.template_id.isnot(None)).group_by(Kegiatan.template_id).all())
    return render_template("admin/template_list.html", data=data, pakai=pakai,
                           default_id=_templat_default_id())


@bp.post("/desain/baru")
@panitia_required
def template_baru():
    orientasi = "portrait" if request.form.get("orientasi") == "portrait" else "landscape"
    t = Template(nama=f"Desain Baru ({'Potret' if orientasi == 'portrait' else 'Lanskap'})", orientasi=orientasi)
    db.session.add(t)
    db.session.commit()
    return redirect(url_for("admin.desainer", tid=t.id))


@bp.route("/desain/<int:tid>")
@panitia_required
def desainer(tid: int):
    t = db.get_or_404(Template, tid)
    w, h = KANVAS[t.orientasi]
    from .penomoran import contoh
    contoh_nomor = contoh(Pengaturan.ambil("format_nomor"), Pengaturan.ambil("klasifikasi_sertifikat"),
                          Pengaturan.ambil("jenis_sertifikat") or "SF")
    return render_template("admin/desainer.html", t=t, w=w, h=h, placeholder=PLACEHOLDER, contoh_nomor=contoh_nomor)


@bp.post("/desain/<int:tid>/simpan")
@panitia_required
def desain_simpan(tid: int):
    t = db.get_or_404(Template, tid)
    data = request.get_json(silent=True) or {}
    png = _decode_data_url(data.get("background"), "data:image/png;base64,")
    try:
        img = Image.open(io.BytesIO(png))
        img.verify()  # pastikan benar-benar PNG
        img = Image.open(io.BytesIO(png)).convert("RGB")
    except Exception:
        abort(400, "Gambar latar tidak valid.")

    folder = Path(current_app.instance_path) / "desain"
    nama_file = f"tpl_{t.id}_{int(time.time())}.png"
    img.save(folder / nama_file, "PNG", optimize=True)
    if t.background and (folder / t.background).is_file():
        (folder / t.background).unlink()

    thumb = data.get("thumbnail", "")
    _decode_data_url(thumb, "data:image/jpeg;base64,")
    design = json.dumps(data.get("design") or {})
    if len(design) > 12 * 1024 * 1024:
        abort(413)

    t.nama = (str(data.get("nama") or t.nama).strip() or t.nama)[:120]
    t.orientasi = "portrait" if data.get("orientasi") == "portrait" else "landscape"
    t.design_json = design
    t.fields_json = json.dumps(_bersihkan_fields(data.get("fields") or {}))
    t.background = nama_file
    t.thumbnail = thumb if len(thumb) < 400_000 else None
    t.diperbarui = datetime.now()
    db.session.commit()
    return jsonify({"ok": True, "pesan": "Desain disimpan."})


@bp.route("/desain/<int:tid>/data")
@panitia_required
def desain_data(tid: int):
    t = db.get_or_404(Template, tid)
    return jsonify({"nama": t.nama, "orientasi": t.orientasi,
                    "design": json.loads(t.design_json) if t.design_json else None})


@bp.post("/desain/<int:tid>/hapus")
@panitia_required
def desain_hapus(tid: int):
    t = db.get_or_404(Template, tid)
    if Kegiatan.query.filter_by(template_id=t.id).first():
        flash("Desain masih dipakai kegiatan.", "danger")
        return redirect(url_for("admin.template_list"))
    folder = Path(current_app.instance_path) / "desain"
    if t.background and (folder / t.background).is_file():
        (folder / t.background).unlink()
    if _templat_default_id() == t.id:
        Pengaturan.simpan("template_default", "")
    db.session.delete(t)
    db.session.commit()
    flash("Desain dihapus.", "success")
    return redirect(url_for("admin.template_list"))


@bp.post("/desain/<int:tid>/duplikat")
@panitia_required
def desain_duplikat(tid: int):
    t = db.get_or_404(Template, tid)
    salinan = Template(nama=f"{t.nama} (salinan)"[:120], orientasi=t.orientasi, design_json=t.design_json,
                       fields_json=t.fields_json, thumbnail=t.thumbnail)
    folder = Path(current_app.instance_path) / "desain"
    if t.background and (folder / t.background).is_file():
        nama_png = f"tpl_{int(time.time() * 1000)}.png"
        (folder / nama_png).write_bytes((folder / t.background).read_bytes())
        salinan.background = nama_png
    db.session.add(salinan)
    db.session.commit()
    flash(f"Desain “{t.nama}” diduplikasi.", "success")
    return redirect(url_for("admin.template_list"))


@bp.post("/desain/<int:tid>/nama")
@panitia_required
def desain_ganti_nama(tid: int):
    t = db.get_or_404(Template, tid)
    nama = request.form.get("nama", "").strip()[:120]
    if not nama:
        flash("Nama desain tidak boleh kosong.", "danger")
    else:
        t.nama = nama
        db.session.commit()
        flash("Nama desain diperbarui.", "success")
    return redirect(url_for("admin.template_list"))


@bp.post("/desain/<int:tid>/default")
@panitia_required
def desain_jadikan_default(tid: int):
    t = db.get_or_404(Template, tid)
    Pengaturan.simpan("template_default", str(t.id))
    db.session.commit()
    flash(f"“{t.nama}” menjadi desain default. Kegiatan tanpa desain sendiri memakai desain ini.", "success")
    return redirect(url_for("admin.template_list"))


@bp.route("/desain/<int:tid>/pratinjau.pdf")
@panitia_required
def desain_pratinjau(tid: int):
    t = db.get_or_404(Template, tid)
    p = Pendaftaran.query.order_by(Pendaftaran.id.desc()).first()
    if p is None:
        flash("Belum ada data peserta untuk pratinjau. Jalankan init-db dengan data contoh.", "warning")
        return redirect(url_for("admin.template_list"))
    if not p.kode_verifikasi:
        p.kode_verifikasi = Pendaftaran.kode_baru()
        db.session.commit()
    from .sertifikat import render_pdf
    return send_file(io.BytesIO(render_pdf(p, tpl=t)), mimetype="application/pdf",
                     download_name=f"pratinjau-{t.id}.pdf")


# ======================================================================
#  Surat pengantar (akumulasi sertifikat) → Srikandi
# ======================================================================
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _folder_surat() -> Path:
    p = Path(current_app.instance_path) / "surat"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _bangun_docx(s: SuratPengantar) -> None:
    from .surat import dokumen_dari_templat, dokumen_online
    folder = _folder_surat()
    doc = dokumen_dari_templat(folder / s.berkas_templat, s) if s.sumber == "word" else dokumen_online(s)
    aman = re.sub(r"[^A-Za-z0-9.-]+", "_", s.nomor or "nomor-srikandi").strip("_")
    nama = f"Surat_Pengantar_{s.id}_{aman}.docx"
    if s.berkas_hasil and s.berkas_hasil != nama and (folder / s.berkas_hasil).is_file():
        (folder / s.berkas_hasil).unlink()
    doc.save(folder / nama)
    s.berkas_hasil = nama


@bp.route("/surat")
@panitia_required
def surat_list():
    from .penomoran import contoh
    q = request.args.get("q", "").strip()
    mode = request.args.get("mode", "")
    if mode not in ("srikandi", "aplikasi", "manual"):
        mode = ""
    syarat = []
    if q:
        like = f"%{q}%"
        syarat.append(or_(SuratPengantar.hal.ilike(like), SuratPengantar.nomor.ilike(like),
                          SuratPengantar.tujuan.ilike(like)))
    if mode:
        syarat.append(SuratPengantar.mode_nomor == mode)
    pag = db.paginate(select(SuratPengantar).where(*syarat).order_by(SuratPengantar.dibuat.desc()),
                      page=request.args.get("halaman", 1, type=int) or 1, per_page=20, error_out=False)
    hitung = lambda extra: db.session.scalar(select(func.count()).select_from(SuratPengantar).where(*extra))
    stat = {
        "semua": hitung([]),
        "srikandi": hitung([SuratPengantar.mode_nomor == "srikandi"]),
        "aplikasi": hitung([SuratPengantar.mode_nomor == "aplikasi"]),
        "manual": hitung([SuratPengantar.mode_nomor == "manual"]),
    }
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    return render_template("admin/surat_list.html", pag=pag, q=q, mode=mode, stat=stat,
                           hal_awal=awal, hal_akhir=akhir,
                           contoh_nomor=contoh(Pengaturan.ambil("format_nomor_surat"),
                                               Pengaturan.ambil("klasifikasi_surat"),
                                               Pengaturan.ambil("jenis_surat") or "SP"))


@bp.route("/kegiatan/<int:kid>/surat", methods=["GET", "POST"])
@panitia_required
def surat_baru(kid: int):
    from .surat import PARAMETER
    k = db.get_or_404(Kegiatan, kid)
    if request.method == "POST":
        f = request.form
        sumber = "word" if f.get("sumber") == "word" else "online"
        try:
            tanggal = datetime.strptime(f.get("tanggal", ""), "%Y-%m-%d").date()
        except ValueError:
            tanggal = None
        if not tanggal or not f.get("hal", "").strip() or not f.get("tujuan", "").strip():
            flash("Tanggal, hal, dan tujuan wajib diisi.", "danger")
            return redirect(request.url)
        mode = f.get("mode_nomor") if f.get("mode_nomor") in ("srikandi", "aplikasi", "manual") else "srikandi"
        nomor_manual = ""
        if mode == "manual":
            from .penomoran import validasi_nomor
            nomor_manual = re.sub(r"/{2,}", "/", " ".join(f.get("nomor_manual", "").split()))[:120].upper()
            galat = validasi_nomor(nomor_manual, Pengaturan.ambil("format_nomor_surat"),
                                   Pengaturan.ambil("jenis_surat") or "SP")
            if galat:
                flash(galat, "danger")
                return redirect(request.url)
            if SuratPengantar.query.filter_by(nomor=nomor_manual).first():
                flash("Nomor tersebut sudah dipakai surat lain.", "danger")
                return redirect(request.url)
        s = SuratPengantar(
            kegiatan_id=k.id, sumber=sumber, tanggal=tanggal, mode_nomor=mode,
            nomor=nomor_manual or None,
            klasifikasi=f.get("klasifikasi", "").strip() or Pengaturan.ambil("klasifikasi_surat"),
            sifat=f.get("sifat") if f.get("sifat") in ("Biasa", "Penting", "Segera", "Rahasia") else "Biasa",
            hal=f["hal"].strip()[:255], tujuan=f["tujuan"].strip()[:255], isi=f.get("isi", "").strip(),
            tembusan=f.get("tembusan", "").strip(), ttd_nama=f.get("ttd_nama", "").strip(),
            ttd_jabatan=f.get("ttd_jabatan", "").strip(),
            ttd_nip="".join(ch for ch in f.get("ttd_nip", "") if ch.isdigit()) or None,
        )
        if sumber == "word":
            berkas = request.files.get("templat")
            data = berkas.read(5 * 1024 * 1024 + 1) if berkas else b""
            if not berkas or not berkas.filename.lower().endswith(".docx") or not data.startswith(b"PK") or len(data) > 5 * 1024 * 1024:
                flash("Unggah templat Word .docx (maks. 5 MB).", "danger")
                return redirect(request.url)
            nama_t = f"templat_{k.id}_{int(time.time())}.docx"
            (_folder_surat() / nama_t).write_bytes(data)
            try:
                from docx import Document
                Document(str(_folder_surat() / nama_t))
            except Exception:
                (_folder_surat() / nama_t).unlink()
                flash("Berkas Word tidak valid / rusak.", "danger")
                return redirect(request.url)
            s.berkas_templat = nama_t
        if s.mode_nomor == "aplikasi":
            s.nomor = _nomor_surat(s)  # pola SP Tata Naskah Dinas dari buku agenda aplikasi
        db.session.add(s)
        db.session.flush()
        _bangun_docx(s)
        db.session.commit()
        flash("Surat pengantar dibuat. Unduh DOCX lalu unggah ke Srikandi.", "success")
        return redirect(url_for("admin.surat_list"))
    from datetime import date
    from .penomoran import contoh
    hadir = sum(1 for p in k.pendaftaran if p.hadir)
    return render_template("admin/surat_form.html", k=k, hadir=hadir, hari_ini=date.today().isoformat(),
                           parameter=PARAMETER, klasifikasi=Pengaturan.ambil("klasifikasi_surat"),
                           contoh_nomor=contoh(Pengaturan.ambil("format_nomor_surat"),
                                               Pengaturan.ambil("klasifikasi_surat"),
                                               Pengaturan.ambil("jenis_surat") or "SP"))


def _nomor_surat(s: SuratPengantar) -> str:
    """Nomor surat (mode aplikasi) dengan formula Tata Naskah Dinas & klasifikasi yang dipilih."""
    from .penomoran import nomor_baru
    return nomor_baru("surat", s.tanggal, k=s.klasifikasi)


@bp.route("/surat/<int:sid>/unduh")
@panitia_required
def surat_unduh(sid: int):
    s = db.get_or_404(SuratPengantar, sid)
    _bangun_docx(s)  # selalu terbaru (mis. peserta/nomor sertifikat bertambah)
    db.session.commit()
    return send_file(_folder_surat() / s.berkas_hasil, as_attachment=True, download_name=s.berkas_hasil, mimetype=DOCX_MIME)


@bp.post("/surat/<int:sid>/nomor")
@panitia_required
def surat_catat_nomor(sid: int):
    """Catat/ubah nomor surat; mode manual divalidasi terhadap formula naskah dinas."""
    s = db.get_or_404(SuratPengantar, sid)
    nomor = re.sub(r"/{2,}", "/", " ".join(request.form.get("nomor", "").split()))[:120]
    if not nomor:
        flash("Isi nomor surat.", "danger")
    elif s.mode_nomor == "manual":
        from .penomoran import validasi_nomor
        nomor = nomor.upper()
        galat = validasi_nomor(nomor, Pengaturan.ambil("format_nomor_surat"),
                               Pengaturan.ambil("jenis_surat") or "SP")
        if galat:
            flash(galat, "danger")
            return redirect(url_for("admin.surat_list"))
        if SuratPengantar.query.filter(SuratPengantar.nomor == nomor, SuratPengantar.id != s.id).first():
            flash("Nomor tersebut sudah dipakai surat lain.", "danger")
            return redirect(url_for("admin.surat_list"))
        s.nomor = nomor
        _bangun_docx(s)
        db.session.commit()
        flash(f"Nomor manual {nomor} diperbarui.", "success")
    elif SuratPengantar.query.filter(SuratPengantar.nomor == nomor, SuratPengantar.id != s.id).first():
        flash("Nomor tersebut sudah dipakai surat lain.", "danger")
    else:
        s.nomor = nomor
        _bangun_docx(s)
        db.session.commit()
        flash(f"Nomor {nomor} dicatat.", "success")
    return redirect(url_for("admin.surat_list"))


@bp.post("/surat/<int:sid>/hapus")
@panitia_required
def surat_hapus(sid: int):
    s = db.get_or_404(SuratPengantar, sid)
    for nama in (s.berkas_hasil, s.berkas_templat):
        if nama and (_folder_surat() / nama).is_file():
            (_folder_surat() / nama).unlink()
    db.session.delete(s)
    db.session.commit()
    flash("Surat pengantar dihapus.", "success")
    return redirect(url_for("admin.surat_list"))


@bp.route("/surat/templat-contoh.docx")
@panitia_required
def surat_templat_contoh():
    from .surat import templat_contoh
    return send_file(io.BytesIO(templat_contoh()), as_attachment=True, download_name="Templat_Surat_Pengantar_Srikandi.docx",
                     mimetype=DOCX_MIME)


@bp.route("/registrasi-srikandi.xlsx")
@panitia_required
def metadata_srikandi():
    from .surat import metadata_xlsx
    return send_file(io.BytesIO(metadata_xlsx()), as_attachment=True,
                     download_name=f"Registrasi_Naskah_Srikandi_{datetime.now():%Y%m%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ======================================================================
#  Pengaturan & pengguna
# ======================================================================
@bp.route("/pengaturan")
@admin_required
def pengaturan():
    """Alias lama: arahkan ke Pengaturan Aplikasi."""
    return redirect(url_for("admin.pengaturan_aplikasi"))


KUNCI_APLIKASI = ("nama_aplikasi", "nama_instansi", "unit_kerja", "alamat_instansi", "kota",
                  "smtp_host", "smtp_port", "smtp_user", "smtp_from")
KUNCI_PENOMORAN = ("kode_jabatan", "kode_unit", "kode_keamanan", "jenis_sertifikat", "jenis_surat",
                   "format_nomor", "klasifikasi_sertifikat", "format_nomor_surat", "klasifikasi_surat")
KODE_PENOMORAN = ("kode_jabatan", "kode_unit", "kode_keamanan", "jenis_sertifikat", "jenis_surat",
                  "klasifikasi_sertifikat", "klasifikasi_surat")


def _halaman_pengaturan(bagian: str):
    from .penomoran import contoh, pesan_pola
    if request.method == "POST":
        f = request.form
        if bagian == "aplikasi":
            if not f.get("nama_aplikasi", "").strip() or not f.get("nama_instansi", "").strip() or not f.get("kota", "").strip():
                flash("Nama aplikasi, nama instansi, dan kota penerbitan wajib diisi.", "danger")
            elif f.get("smtp_port", "").strip() and not f.get("smtp_port", "").strip().isdigit():
                flash("Port SMTP harus berupa angka.", "danger")
            else:
                for k in KUNCI_APLIKASI:
                    Pengaturan.simpan(k, f.get(k, "").strip())
                Pengaturan.simpan("publik_tampil_agenda", "1" if f.get("publik_tampil_agenda") else "0")
                tampil = f.get("tampil_template", "").strip() or "bawaan"
                Pengaturan.simpan("tampil_template", tampil if tampil in TAMPIL_PUBLIK else "bawaan")
                # Mode terang/gelap kini dipilih tiap pengguna lewat tombol di toolbar.
                mode = Pengaturan.ambil("tema_mode") or "terang"
                warna = f.get("tema_warna", "").strip() or "resmi"
                Pengaturan.simpan("tema_warna", warna if warna in TEMA_WARNA else "resmi")
                Pengaturan.simpan("email_notifikasi", "1" if f.get("email_notifikasi") else "0")
                Pengaturan.simpan("smtp_tls", "1" if f.get("smtp_tls") else "0")
                # Masuk dengan Google
                Pengaturan.simpan("google_aktif", "1" if f.get("google_aktif") else "0")
                Pengaturan.simpan("google_daftar_baru", "1" if f.get("google_daftar_baru") else "0")
                Pengaturan.simpan("google_client_id", f.get("google_client_id", "").strip())
                Pengaturan.simpan("google_domain", f.get("google_domain", "").strip().lower())
                uri = f.get("google_redirect_uri", "").strip()
                Pengaturan.simpan("google_redirect_uri", uri if uri.startswith(("https://", "http://")) else "")
                rahasia_g = f.get("google_client_secret", "").strip()
                if rahasia_g and rahasia_g != "••••••":
                    Pengaturan.simpan("google_client_secret", rahasia_g)
                kata_sandi = f.get("smtp_password", "").strip()
                if kata_sandi and kata_sandi != "••••••":
                    Pengaturan.simpan("smtp_password", kata_sandi)
                from .logo import hapus_logo, simpan_logo
                if f.get("hapus_logo"):
                    hapus_logo()
                berkas_logo = request.files.get("logo")
                if berkas_logo and berkas_logo.filename and not simpan_logo(berkas_logo):
                    flash("Logo harus berformat PNG atau JPG.", "danger")
                db.session.commit()
                session["sima_tema_sinkron"] = {"mode": mode, "warna": warna}
                flash("Pengaturan aplikasi disimpan.", "success")
        else:
            pesan = pesan_pola(f.get("format_nomor", "")) or pesan_pola(f.get("format_nomor_surat", ""))
            if pesan:
                flash(pesan, "danger")
            elif any(not re.match(r"^[A-Za-z0-9.\-]{1,40}$", f.get(k, "").strip())
                     for k in KODE_PENOMORAN if not (k == "kode_unit" and not f.get(k, "").strip())):
                flash("Kode jabatan, unit, keamanan, jenis naskah, dan klasifikasi hanya boleh huruf, angka, titik, atau strip.", "danger")
            elif f.get("kode_keamanan", "").strip().upper() not in ("B", "T", "R", "SR"):
                flash("Kode klasifikasi keamanan harus B (Biasa), T (Terbatas), R (Rahasia), atau SR (Sangat Rahasia).", "danger")
            else:
                for k in KUNCI_PENOMORAN:
                    nilai = f.get(k, "").strip()
                    if k in ("jenis_sertifikat", "jenis_surat", "kode_jabatan", "kode_unit", "kode_keamanan"):
                        nilai = nilai.upper()
                    Pengaturan.simpan(k, nilai)
                Pengaturan.simpan("kode_instansi", f.get("kode_jabatan", "UMUM").strip().upper())
                db.session.commit()
                flash("Penomoran disimpan. Format mengikuti Tata Naskah Dinas.", "success")
        return redirect(url_for("admin.pengaturan_aplikasi" if bagian == "aplikasi" else "admin.pengaturan_penomoran"))

    nilai = {k: Pengaturan.ambil(k) for k in (KUNCI_APLIKASI + KUNCI_PENOMORAN)}
    nilai["smtp_password"] = "••••••" if Pengaturan.ambil("smtp_password") else ""
    for kunci_g in ("google_aktif", "google_client_id", "google_domain", "google_daftar_baru", "google_redirect_uri"):
        nilai[kunci_g] = Pengaturan.ambil(kunci_g)
    nilai["google_client_secret"] = "••••••" if Pengaturan.ambil("google_client_secret") else ""
    from .google import uri_pengalihan
    nilai["google_uri_otomatis"] = url_for("google.callback", _external=True)
    nilai["google_uri"] = uri_pengalihan()
    nilai["email_notifikasi"] = Pengaturan.ambil("email_notifikasi") or "0"
    nilai["smtp_tls"] = Pengaturan.ambil("smtp_tls") or "1"
    nilai["publik_tampil_agenda"] = Pengaturan.ambil("publik_tampil_agenda") or "1"
    nilai["tampil_template"] = Pengaturan.ambil("tampil_template") or "bawaan"
    nilai["tema_mode"] = Pengaturan.ambil("tema_mode") or "terang"
    nilai["tema_warna"] = Pengaturan.ambil("tema_warna") or "resmi"
    from .notifikasi import dikonfigurasi
    if bagian == "aplikasi":
        return render_template("admin/pengaturan_aplikasi.html", nilai=nilai, email_aktif=dikonfigurasi(),
                               tema_sinkron=session.pop("sima_tema_sinkron", None))
    return render_template("admin/pengaturan_penomoran.html", nilai=nilai,
                           contoh_sert=contoh(nilai["format_nomor"], nilai["klasifikasi_sertifikat"],
                                              nilai["jenis_sertifikat"] or "SF"),
                           contoh_surat=contoh(nilai["format_nomor_surat"], nilai["klasifikasi_surat"],
                                               nilai["jenis_surat"] or "SP"))


@bp.route("/pengaturan/aplikasi", methods=["GET", "POST"])
@admin_required
def pengaturan_aplikasi():
    return _halaman_pengaturan("aplikasi")


@bp.route("/pengaturan/penomoran", methods=["GET", "POST"])
@admin_required
def pengaturan_penomoran():
    return _halaman_pengaturan("penomoran")


@bp.post("/pengaturan/email-uji")
@admin_required
def email_uji():
    from .notifikasi import dikonfigurasi, email_uji
    if not dikonfigurasi():
        flash("Aktifkan notifikasi email dan isi host serta alamat pengirim terlebih dahulu.", "warning")
    else:
        ke = request.form.get("email", "").strip()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", ke):
            flash("Alamat email uji tidak valid.", "danger")
        elif email_uji(ke):
            flash(f"Email uji berhasil dikirim ke {ke}.", "success")
        else:
            flash("Email uji gagal dikirim. Periksa host, port, dan kredensial SMTP.", "danger")
    return redirect(url_for("admin.pengaturan_aplikasi"))


@bp.post("/pendaftaran/<int:pid>/notifikasi")
@panitia_required
def kirim_notifikasi(pid: int):
    from .notifikasi import dikonfigurasi, aktifkan_peserta, email_sertifikat
    p = db.get_or_404(Pendaftaran, pid)
    if not dikonfigurasi():
        flash("Notifikasi email belum aktif. Aktifkan di menu Pengaturan.", "warning")
    elif not p.nomor_sertifikat:
        flash("Sertifikat peserta ini belum terbit.", "warning")
    else:
        aktifkan_peserta(p.user)
        if email_sertifikat(p):
            db.session.commit()
            flash(f"Notifikasi sertifikat dikirim ke {p.user.email}.", "success")
        else:
            flash("Gagal mengirim notifikasi. Periksa konfigurasi email.", "danger")
    return redirect(url_for("admin.kegiatan_detail", kid=p.kegiatan_id))


@bp.route("/pengguna")
@admin_required
def pengguna():
    q = request.args.get("q", "").strip()
    stmt = select(User)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(User.nama.ilike(like), User.email.ilike(like),
                              User.nip.ilike(like), User.instansi.ilike(like)))
    pag = db.paginate(stmt.order_by(User.nama), page=request.args.get("halaman", 1, type=int) or 1,
                      per_page=20, error_out=False)
    hitung = lambda extra: db.session.scalar(select(func.count()).select_from(User).where(*extra))
    stat = {
        "semua": hitung([]),
        "admin": hitung([User.role == "admin"]),
        "panitia": hitung([User.role == "panitia"]),
        "aktif": hitung([User.aktif.is_(True)]),
        "belum": hitung([User.aktif.is_(False)]),
    }
    awal = max(1, pag.page - 2)
    akhir = min(pag.pages, awal + 4)
    awal = max(1, akhir - 4)
    from .notifikasi import dikonfigurasi
    return render_template("admin/pengguna.html", pag=pag, q=q, stat=stat, email_aktif=dikonfigurasi(),
                           hal_awal=awal, hal_akhir=akhir)


@bp.post("/pengguna/<int:uid>/reset")
@admin_required
def reset_akun(uid: int):
    """Reset kata sandi: dikirim ke email bila notifikasi aktif, selain itu peserta aktivasi ulang."""
    u = db.get_or_404(User, uid)
    if u.id == current_user.id or u.is_admin:
        flash("Akun admin tidak dapat direset dari sini.", "warning")
    else:
        from .notifikasi import dikonfigurasi, email_akun_aktif
        if dikonfigurasi() and u.email:
            sandi = secrets.token_urlsafe(9)
            u.set_password(sandi)
            u.aktif = True
            db.session.commit()
            email_akun_aktif(u, sandi)
            flash(f"Kata sandi {u.nama} direset dan dikirim ke emailnya.", "success")
        else:
            u.aktif = False
            u.set_password(secrets.token_urlsafe(32))
            db.session.commit()
            flash(f"Akun {u.nama} direset. Peserta dapat aktivasi ulang dengan email + NIP/No HP.", "success")
    return redirect(url_for("admin.pengguna"))


@bp.post("/pengguna/<int:uid>/peran")
@admin_required
def ubah_peran(uid: int):
    u = db.get_or_404(User, uid)
    if u.id == current_user.id:
        flash("Tidak dapat mengubah peran akun sendiri.", "warning")
    else:
        if u.role == "admin":
            u.role = "panitia"
        elif u.role == "panitia":
            u.role = "peserta"
        else:
            u.role = "admin"
        db.session.commit()
        flash(f"Peran {u.nama} kini {u.role}.", "success")
    return redirect(url_for("admin.pengguna"))


# ======================================================================
#  Sertifikat massal dari Excel (ratusan sertifikat sekali unggah)
# ======================================================================
def _tgl_form(nilai: str) -> datetime | None:
    try:
        return datetime.strptime(nilai, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


@bp.route("/massal")
@panitia_required
def massal_list():
    data = db.session.execute(
        select(SertifikatBatch, func.count(SertifikatItem.id).label("jumlah"))
        .outerjoin(SertifikatItem)
        .group_by(SertifikatBatch.id)
        .order_by(SertifikatBatch.dibuat.desc())
    ).all()
    return render_template("admin/massal_list.html", data=data)


@bp.route("/massal/templat.xlsx")
@panitia_required
def massal_templat():
    from .massal import templat_xlsx
    return send_file(io.BytesIO(templat_xlsx()), as_attachment=True,
                     download_name="Templat_Sertifikat_Massal.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/massal/baru", methods=["GET", "POST"])
@panitia_required
def massal_baru():
    from .massal import BATAS_BERKAS, impor_sertifikat
    if request.method == "POST":
        f = request.form
        nama = " ".join(f.get("nama", "").split())[:255]
        tgl = _tgl_form(f.get("tanggal")) or datetime.now()
        template_id = f.get("template_id", type=int)
        if not nama:
            flash("Nama batch wajib diisi.", "danger")
            return redirect(request.url)
        if template_id and not db.session.get(Template, template_id):
            flash("Template tidak ditemukan.", "danger")
            return redirect(request.url)
        berkas = request.files.get("berkas")
        if not berkas or not berkas.filename.lower().endswith(".xlsx"):
            flash("Unggah berkas Excel .xlsx (unduh templat dari aplikasi).", "danger")
            return redirect(request.url)
        data = berkas.read(BATAS_BERKAS + 1)
        if not data.startswith(b"PK"):
            flash("Berkas Excel tidak valid.", "danger")
            return redirect(request.url)
        if len(data) > BATAS_BERKAS:
            flash(f"Berkas Excel maksimal {BATAS_BERKAS // (1024 * 1024)} MB.", "danger")
            return redirect(request.url)
        batch = SertifikatBatch(
            nama=nama,
            template_id=template_id,
            kategori=f.get("kategori") if f.get("kategori") in KATEGORI else "diklat",
            tanggal=tgl,
            tempat=f.get("tempat", "").strip()[:255] or None,
            penyelenggara=f.get("penyelenggara", "").strip()[:200] or None,
            ttd_nama=f.get("ttd_nama", "").strip()[:150] or None,
            ttd_jabatan=f.get("ttd_jabatan", "").strip()[:200] or None,
            ttd_nip="".join(ch for ch in f.get("ttd_nip", "") if ch.isdigit()) or None,
            jp=int(f["jp"]) if f.get("jp", "").isdigit() else None,
            keterangan=f.get("keterangan", "").strip() or None,
        )
        db.session.add(batch)
        db.session.flush()
        try:
            h = impor_sertifikat(batch, data)
        except Exception as e:
            db.session.rollback()
            flash(str(e) or "Berkas tidak dapat dibaca.", "danger")
            return redirect(request.url)
        if not h["ditambahkan"]:
            db.session.rollback()
            flash("Tidak ada baris sertifikat yang bisa diproses.", "danger")
            return redirect(request.url)
        db.session.commit()
        from .notifikasi import email_sertifikat_massal
        untuk_email = [it for it in batch.items if it.email]
        for item in untuk_email:
            email_sertifikat_massal(item)
        flash(f"{h['ditambahkan']} sertifikat berhasil dibuat dengan nomor otomatis.", "success")
        if untuk_email:
            flash(f"Notifikasi email dikirim ke {len(untuk_email)} alamat.", "info")
        for alasan in h["dilewati"][:10]:
            flash("Dilewati – " + alasan, "warning")
        return redirect(url_for("admin.massal_detail", bid=batch.id))
    return render_template("admin/massal_form.html",
                           templates=Template.query.order_by(Template.nama).all(),
                           kategori=KATEGORI, hari_ini=date.today().isoformat())


@bp.route("/massal/<int:bid>")
@panitia_required
def massal_detail(bid: int):
    b = db.get_or_404(SertifikatBatch, bid)
    q = request.args.get("q", "").strip()
    stmt = select(SertifikatItem).where(SertifikatItem.batch_id == bid)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(SertifikatItem.nama.ilike(like), SertifikatItem.nip.ilike(like),
                              SertifikatItem.nomor_sertifikat.ilike(like),
                              SertifikatItem.instansi.ilike(like)))
    pag = db.paginate(stmt.order_by(SertifikatItem.id),
                      page=request.args.get("halaman", 1, type=int) or 1,
                      per_page=100, error_out=False)
    total = db.session.scalar(select(func.count()).select_from(SertifikatItem)
                              .where(SertifikatItem.batch_id == bid))
    return render_template("admin/massal_detail.html", b=b, pag=pag, total=total, q=q)


@bp.route("/massal/item/<int:iid>/unduh")
@panitia_required
def massal_unduh(iid: int):
    from .massal import berkas_item
    item = db.get_or_404(SertifikatItem, iid)
    if not item.nomor_sertifikat:
        abort(404)
    path = berkas_item(item, item.batch)
    item.jumlah_unduh = (item.jumlah_unduh or 0) + 1
    db.session.commit()
    nama = re.sub(r"[^A-Za-z0-9]+", "_", item.nama).strip("_") or "Sertifikat"
    return send_file(path, mimetype="application/pdf", as_attachment=True,
                     download_name=f"Sertifikat_{nama}_{item.id}.pdf")


@bp.route("/massal/<int:bid>/zip")
@panitia_required
def massal_zip(bid: int):
    from .massal import zip_massal
    b = db.get_or_404(SertifikatBatch, bid)
    path = zip_massal(b)
    aman = re.sub(r"[^A-Za-z0-9]+", "_", b.nama).strip("_")[:60] or "massal"
    return send_file(path, mimetype="application/zip", as_attachment=True,
                     download_name=f"Sertifikat_Massal_{aman}_{bid}.zip")


def _hapus_berkas_item(item: SertifikatItem) -> None:
    if item.kode_verifikasi:
        pdf = Path(current_app.instance_path) / "sertifikat" / f"{item.kode_verifikasi}.pdf"
        try:
            pdf.unlink(missing_ok=True)
        except OSError:
            pass  # berkas sedang dipakai; dihapus saat proses berikutnya


@bp.post("/massal/item/<int:iid>/hapus")
@panitia_required
def massal_item_hapus(iid: int):
    item = db.get_or_404(SertifikatItem, iid)
    bid = item.batch_id
    _hapus_berkas_item(item)
    db.session.delete(item)
    db.session.commit()
    flash("Sertifikat dihapus.", "success")
    return redirect(url_for("admin.massal_detail", bid=bid))


@bp.post("/massal/<int:bid>/hapus")
@panitia_required
def massal_hapus(bid: int):
    b = db.get_or_404(SertifikatBatch, bid)
    for item in b.items:
        _hapus_berkas_item(item)
    folder = Path(current_app.instance_path) / "sertifikat" / "massal"
    for z in folder.glob(f"batch_{bid}_*.zip"):
        try:
            z.unlink(missing_ok=True)
        except OSError:
            pass  # berkas sedang dipakai; dibiarkan sebagai cache
    db.session.delete(b)
    db.session.commit()
    flash("Batch sertifikat massal dihapus.", "success")
    return redirect(url_for("admin.massal_list"))
