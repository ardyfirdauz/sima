"""Notulen rapat format baku (sesuai FORMAT NOTULEN RAPAT instansi).

Alur:
  1. Rekam rapat di peramban — ucapan diketik otomatis ke kolom transkrip (pengenal suara peramban,
     bahasa Indonesia), atau tempel/impor transkrip (TXT, VTT/SRT dari Zoom/Teams/Meet).
  2. "Masukkan ke Notulen": transkrip dirapikan ke bahasa tulis resmi oleh modul `bahasa`
     (aturan kamus & pola PUEBI/KBBI yang berjalan di server sendiri — tanpa AI eksternal), lalu
     dipilah ke kolom Pembukaan, Pembahasan, dan Kesimpulan/Penutup.
  3. Semua kolom format dapat disunting langsung (live) di halaman dan tersimpan otomatis.
  4. Cetak / unduh DOCX memakai berkas format asli (`format_notulen/notulen_baku.docx`).
"""
from __future__ import annotations

import copy
import io
import re
import time
from datetime import datetime
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from .auth import admin_required, panitia_required
from .bahasa import rapikan, susun_notulen
from .models import Kegiatan, Notulen, db

bp = Blueprint("notulen", __name__)

AUDIO_EKSTENSI = {".webm", ".ogg", ".mp3", ".m4a", ".wav", ".mp4", ".aac"}
FORMAT_DOCX = Path(__file__).parent / "format_notulen" / "notulen_baku.docx"
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
# Kolom isian format, urut sesuai baris tabel pada berkas format.
KOLOM_FORMAT = [
    ("nomor_undangan", "Nomor Undangan/Tanggal"),
    ("tanggal_waktu", "Tanggal/Waktu"),
    ("tempat", "Tempat"),
    ("agenda", "Agenda"),
    ("notulis", "Notulis"),
    ("peserta", "Peserta Rapat"),
    ("pembukaan", "Pembukaan"),
    ("pembahasan", "Pembahasan"),
    ("kesimpulan", "Kesimpulan/Penutup"),
]
KOLOM_TEKS = ["judul", "tempat", "pimpinan", "notulis", "notulis_nip", "nomor_undangan", "tanggal_waktu", "peserta",
              "agenda", "pembukaan", "pembahasan", "kesimpulan", "transkrip"]


def _folder() -> Path:
    f = Path(current_app.instance_path) / "notulen"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _teks_tanggal_waktu(w: datetime | None) -> str:
    if not w:
        return ""
    from .sertifikat import tgl
    return f"{HARI[w.weekday()]}, {tgl(w)} / Pukul {w:%H.%M} WIB s.d. selesai"


def _baca_transkrip_berkas(berkas) -> str:
    """TXT apa adanya; VTT/SRT dibersihkan dari nomor urut & cap waktu."""
    mentah = berkas.read(5 * 1024 * 1024)
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            teks = mentah.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return ""
    if not (berkas.filename or "").lower().endswith((".vtt", ".srt")):
        return teks.strip()
    baris_bersih = []
    for baris in teks.splitlines():
        b = baris.strip()
        if not b or b == "WEBVTT" or b.isdigit() or "-->" in b or b.startswith(("NOTE", "STYLE", "Kind:", "Language:")):
            continue
        b = re.sub(r"<[^>]+>", "", b)
        if not baris_bersih or baris_bersih[-1] != b:
            baris_bersih.append(b)
    return "\n".join(baris_bersih)


# ----------------------------------------------------------------------
#  Halaman
# ----------------------------------------------------------------------
@bp.route("/")
@panitia_required
def daftar():
    q = request.args.get("q", "").strip()
    query = Notulen.query
    if q:
        query = query.filter(Notulen.judul.ilike(f"%{q}%"))
    return render_template("notulen/daftar.html", daftar=query.order_by(Notulen.waktu.desc()).limit(200).all(), q=q)


@bp.route("/petunjuk")
@panitia_required
def petunjuk():
    return render_template("notulen/petunjuk.html")


@bp.post("/rapikan")
@panitia_required
def rapikan_teks():
    """Perbaikan bahasa baku untuk satu kolom (dipanggil langsung dari penyunting)."""
    data = request.get_json(silent=True) or {}
    return jsonify(teks=rapikan(str(data.get("teks", ""))[:200_000]))


@bp.post("/susun")
@panitia_required
def susun():
    """Transkrip → Pembukaan / Pembahasan / Kesimpulan-Penutup dalam bahasa baku."""
    data = request.get_json(silent=True) or {}
    try:
        waktu = datetime.strptime(data.get("waktu", ""), "%Y-%m-%dT%H:%M")
    except ValueError:
        waktu = None
    return jsonify(susun_notulen(str(data.get("transkrip", ""))[:500_000], str(data.get("pimpinan", "")).strip(),
                                 waktu, str(data.get("agenda", ""))))


@bp.route("/baru", methods=["GET", "POST"], endpoint="baru")
@bp.route("/<int:nid>", methods=["GET", "POST"])
@panitia_required
def form(nid: int | None = None):
    n = db.get_or_404(Notulen, nid) if nid else None
    if n is None:
        n = Notulen(judul="", waktu=datetime.now().replace(second=0, microsecond=0), notulis=current_user.nama,
                    notulis_nip=current_user.nip)
        kid = request.args.get("kegiatan", type=int) or request.form.get("kegiatan_id", type=int)
        k = db.session.get(Kegiatan, kid) if kid else None
        if k:
            n.kegiatan_id = k.id
            n.judul = k.judul
            n.waktu = k.mulai
            n.tempat = k.tempat
            n.pimpinan = k.ttd_nama
            n.peserta = "\n".join(f"{i}. {nama}" for i, nama in
                                  enumerate(sorted(p.user.nama for p in k.pendaftaran if p.hadir), 1))
            n.agenda = "\n".join(m.judul for m in k.materi) or k.judul
        n.tanggal_waktu = _teks_tanggal_waktu(n.waktu)

    if request.method == "POST":
        autosimpan = request.headers.get("X-Autosimpan") == "1"
        f = request.form
        for kolom in KOLOM_TEKS:
            if kolom in f:
                setattr(n, kolom, f.get(kolom, "").strip())
        n.judul = (n.judul or "")[:255]
        try:
            n.waktu = datetime.strptime(f.get("waktu", ""), "%Y-%m-%dT%H:%M")
        except ValueError:
            n.waktu = n.waktu or datetime.now()
        kid = f.get("kegiatan_id", type=int)
        n.kegiatan_id = kid if kid and db.session.get(Kegiatan, kid) else None
        if f.get("metode") == "rapi":
            n.metode = "rapi"
        if not n.judul:
            if autosimpan:
                return jsonify(ok=False, pesan="Judul rapat wajib diisi."), 400
            flash("Judul rapat wajib diisi.", "danger")
            return render_template("notulen/form.html", n=n, kegiatan=_kegiatan_pilihan(), kolom_format=KOLOM_FORMAT)

        berkas_t = request.files.get("berkas_transkrip")
        if berkas_t and berkas_t.filename:
            tambahan = _baca_transkrip_berkas(berkas_t)
            if tambahan:
                n.transkrip = (n.transkrip + "\n\n" + tambahan).strip() if n.transkrip else tambahan
            else:
                flash("Berkas transkrip tidak dapat dibaca (gunakan TXT, VTT, atau SRT).", "warning")

        if not n.id:
            db.session.add(n)
            db.session.flush()

        audio = request.files.get("audio")
        if audio and audio.filename:
            ext = Path(audio.filename).suffix.lower() or ".webm"
            if ext not in AUDIO_EKSTENSI and not (audio.mimetype or "").startswith("audio/"):
                flash("Berkas rekaman harus berupa audio (webm, ogg, mp3, m4a, wav).", "warning")
            else:
                nama = f"notulen_{n.id}_{int(time.time())}{ext if ext in AUDIO_EKSTENSI else '.webm'}"
                audio.save(_folder() / nama)
                if n.audio:
                    (_folder() / Path(n.audio).name).unlink(missing_ok=True)
                n.audio = nama
        db.session.commit()
        if autosimpan:
            return jsonify(ok=True, id=n.id, url=url_for("notulen.form", nid=n.id),
                           waktu=datetime.now().strftime("%H.%M.%S"))
        flash("Notulen disimpan.", "success")
        return redirect(url_for("notulen.form", nid=n.id))

    return render_template("notulen/form.html", n=n, kegiatan=_kegiatan_pilihan(), kolom_format=KOLOM_FORMAT)


def _kegiatan_pilihan():
    return Kegiatan.query.order_by(Kegiatan.mulai.desc()).limit(100).all()


@bp.route("/<int:nid>/audio")
@panitia_required
def audio(nid: int):
    n = db.get_or_404(Notulen, nid)
    berkas = _folder() / Path(n.audio).name if n.audio else None
    if not berkas or not berkas.is_file():
        abort(404)
    return send_file(berkas, conditional=True)


@bp.route("/<int:nid>/cetak")
@panitia_required
def cetak(nid: int):
    n = db.get_or_404(Notulen, nid)
    return render_template("notulen/cetak.html", n=n, kolom_format=KOLOM_FORMAT)


@bp.route("/<int:nid>/unduh.docx")
@panitia_required
def unduh_docx(nid: int):
    n = db.get_or_404(Notulen, nid)
    nama = re.sub(r"[^A-Za-z0-9]+", "_", n.judul).strip("_")[:60] or "notulen"
    return send_file(io.BytesIO(buat_docx(n)), as_attachment=True, download_name=f"Notulen_{nama}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@bp.post("/<int:nid>/hapus")
@panitia_required
def hapus(nid: int):
    n = db.get_or_404(Notulen, nid)
    if n.audio:
        (_folder() / Path(n.audio).name).unlink(missing_ok=True)
    db.session.delete(n)
    db.session.commit()
    flash("Notulen dihapus.", "success")
    return redirect(url_for("notulen.daftar"))


# ----------------------------------------------------------------------
#  DOCX: isi berkas format asli
# ----------------------------------------------------------------------
def _isi_sel(sel, teks: str) -> None:
    """Ganti isi sel dengan teks (satu paragraf per baris), mempertahankan gaya paragraf pertama."""
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph

    paragraf = sel.paragraphs
    contoh = copy.deepcopy(paragraf[0]._p)
    for anak in list(contoh):
        if not anak.tag.endswith("}pPr"):
            contoh.remove(anak)
    for p in paragraf:
        p._p.getparent().remove(p._p)
    from docx.shared import Cm

    for baris in (teks or "").splitlines() or [""]:
        p_baru = copy.deepcopy(contoh)
        sel._tc.append(p_baru)
        par = Paragraph(p_baru, sel)
        isi = baris.strip()
        par.paragraph_format.space_before = Pt(0)
        par.paragraph_format.space_after = Pt(2)
        m = re.match(r"^(\d+|[a-z])[.)]\s", isi)
        if m:  # butir daftar: gantung rapi, sub-butir (a., b.) menjorok
            dalam = Cm(1.2) if m.group(1).isalpha() else Cm(0.6)
            par.paragraph_format.left_indent = dalam
            par.paragraph_format.first_line_indent = -Cm(0.6)
        elif isi.endswith(":"):
            par.paragraph_format.first_line_indent = Cm(0)
        run = par.add_run(isi)
        run.font.name, run.font.size = "Arial", Pt(11)
        if isi.endswith(":") and len(isi) < 30:
            run.bold = True


def _ganti_logo(doc) -> None:
    """Pakai logo instansi (Pengaturan → Aplikasi) sebagai logo kiri format, rasio aspek terjaga."""
    from PIL import Image

    from .logo import logo_berkas

    berkas = logo_berkas()
    if not berkas:
        return
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"}
    blip = doc.element.body.find(".//a:blip", ns)
    if blip is None:
        return
    bagian = doc.part.related_parts.get(blip.get(f"{{{ns['r']}}}embed"))
    if bagian is None:
        return
    buf = io.BytesIO()
    with Image.open(berkas) as img:
        img.convert("RGBA").save(buf, "PNG")
        lebar, tinggi = img.size
    bagian._blob = buf.getvalue()
    gambar = blip
    while gambar is not None and not gambar.tag.endswith(("}anchor", "}inline")):
        gambar = gambar.getparent()
    if gambar is not None:
        ext = gambar.find("wp:extent", ns)
        if ext is not None:
            cx = str(int(int(ext.get("cy")) * lebar / max(tinggi, 1)))
            ext.set("cx", cx)
            for e in gambar.iter(f"{{{ns['a']}}}ext"):
                if e.get("cx"):
                    e.set("cx", cx)


def buat_docx(n: Notulen) -> bytes:
    from docx import Document

    doc = Document(str(FORMAT_DOCX))
    tabel = doc.tables[0]
    for i, (kolom, _label) in enumerate(KOLOM_FORMAT, start=1):
        if i < len(tabel.rows):
            _isi_sel(tabel.rows[i].cells[-1], getattr(n, kolom) or "")
    for p in doc.paragraphs:
        t = p.text.strip()
        if t in ("Nama", "NIP") and p.runs:
            p.runs[0].text = (n.notulis or "Nama") if t == "Nama" else (f"NIP {n.notulis_nip}" if n.notulis_nip else "NIP")
            for r in p.runs[1:]:
                r.text = ""
    _ganti_logo(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
