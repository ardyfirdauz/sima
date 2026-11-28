"""Mesin sertifikat: font, penomoran, penerbitan otomatis, dan render PDF.

Desain dibuat di desainer kanvas (Fabric.js). Saat disimpan, desainer
mengirim (1) PNG resolusi tinggi berisi semua elemen statis dan (2) daftar
teks dinamis ber-placeholder ({nama}, {kegiatan}, …) beserta posisi QR.
Server menyusun PDF: PNG sebagai latar + teks dinamis (vektor, font TTF) + QR.
"""
from __future__ import annotations

import io
import json
import os
from datetime import datetime
from pathlib import Path

import segno
from flask import current_app, url_for
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Table, TableStyle

from .models import Kegiatan, Pendaftaran, Pengaturan, Template, db
from .logo import logo_berkas

# Ukuran kanvas desainer (px @96 dpi) untuk A4.
KANVAS = {"landscape": (1123, 794), "portrait": (794, 1123)}

BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]
ROMAWI = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]

PLACEHOLDER = {
    "{nama}": "Nama peserta",
    "{nip}": "NIP peserta (diawali 'NIP.')",
    "{instansi}": "Instansi peserta",
    "{jabatan}": "Jabatan peserta",
    "{kegiatan}": "Judul kegiatan",
    "{kategori}": "Kategori (Diklat, Seminar, …)",
    "{tanggal}": "Tanggal pelaksanaan",
    "{tempat}": "Tempat / platform",
    "{jp}": "Total Jam Pelajaran (angka)",
    "{materi}": "Daftar materi",
    "{nomor}": "Nomor sertifikat (Tata Naskah Dinas)",
    "{kementerian}": "Nama instansi",
    "{unit_kerja}": "Unit kerja / eselon I",
    "{kementerian_kapital}": "NAMA INSTANSI (kapital, untuk kop)",
    "{unit_kerja_kapital}": "UNIT KERJA (kapital, untuk kop)",
    "{alamat}": "Alamat instansi (kop)",
    "{nip_angka}": "NIP peserta tanpa awalan (atau '-')",
    "{penyelenggara}": "Unit penyelenggara kegiatan",
    "{keterangan_jp}": "', dengan jumlah 30 Jam Pelajaran (JP)' – kosong bila tanpa JP",
    "{tahun}": "Tahun pelaksanaan",
    "{penandatangan}": "Nama penandatangan",
    "{jabatan_penandatangan}": "Jabatan penandatangan",
    "{nip_penandatangan}": "NIP penandatangan",
    "{kota}": "Kota penerbitan",
    "{tanggal_terbit}": "Tanggal terbit",
}


# ======================================================================
#  Tanggal Indonesia
# ======================================================================
def tgl(d: datetime) -> str:
    return f"{d.day} {BULAN[d.month - 1]} {d.year}"


def rentang_tgl(a: datetime, b: datetime) -> str:
    if a.date() == b.date():
        return tgl(a)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day} s.d. {tgl(b)}"
    if a.year == b.year:
        return f"{a.day} {BULAN[a.month - 1]} s.d. {tgl(b)}"
    return f"{tgl(a)} s.d. {tgl(b)}"


# ======================================================================
#  Font (dipakai bersama oleh browser desainer & PDF agar hasil identik)
# ======================================================================
FONT_FILES: dict[str, tuple] = {
    # nama keluarga: (regular, bold, italic, bold-italic)
    # Figtree: huruf kop naskah dinas Instansi (Tata Naskah Dinas Pasal 56 ayat 3), disertakan di sima/static/fonts
    "Figtree": ("Figtree-Regular.ttf", "Figtree-Bold.ttf", "Figtree-Italic.ttf", "Figtree-BoldItalic.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "Georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"),
    "Palatino Linotype": ("pala.ttf", "palab.ttf", "palai.ttf", "palabi.ttf"),
    "Book Antiqua": ("BKANT.TTF", "ANTQUAB.TTF", "ANTQUAI.TTF", "ANTQUABI.TTF"),
    "Garamond": ("GARA.TTF", "GARABD.TTF", "GARAIT.TTF", None),
    "Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "Calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    "Century Gothic": ("GOTHIC.TTF", "GOTHICB.TTF", "GOTHICI.TTF", "GOTHICBI.TTF"),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "Trebuchet MS": ("trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf"),
    "Verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"),
    "Courier New": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "Monotype Corsiva": ("MTCORSVA.TTF", None, None, None),
    "Edwardian Script ITC": ("ITCEDSCR.TTF", None, None, None),
    "Vivaldi": ("VIVALDII.TTF", None, None, None),
    "Lucida Calligraphy": ("LCALLIG.TTF", None, None, None),
    "Segoe Script": ("segoesc.ttf", "segoescb.ttf", None, None),
    "Script MT Bold": ("SCRIPTBL.TTF", None, None, None),
    "Brush Script MT": ("BRUSHSCI.TTF", None, None, None),
    "Old English Text MT": ("OLDENGL.TTF", None, None, None),
    "Ink Free": ("Inkfree.ttf", None, None, None),
}
GAYA = ("regular", "bold", "italic", "bolditalic")

_fonts: dict[str, dict[str, tuple[str, Path]]] | None = None  # family -> gaya -> (nama RL, path)


def _direktori_font() -> list[Path]:
    dirs = [Path(current_app.instance_path) / "fonts", Path(current_app.root_path) / "static" / "fonts"]
    windir = os.environ.get("WINDIR")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    dirs += [Path("/usr/share/fonts/truetype/msttcorefonts"), Path("/usr/share/fonts/truetype/dejavu")]
    import reportlab
    dirs.append(Path(reportlab.__file__).parent / "fonts")
    return [d for d in dirs if d.is_dir()]


def _muat_font() -> dict:
    global _fonts
    if _fonts is not None:
        return _fonts

    indeks: dict[str, Path] = {}
    for d in reversed(_direktori_font()):  # direktori awal (instance/fonts) menang
        for f in d.iterdir():
            if f.suffix.lower() == ".ttf":
                indeks[f.name.lower()] = f

    daftar = dict(FONT_FILES)
    daftar["Vera Sans"] = ("Vera.ttf", "VeraBd.ttf", "VeraIt.ttf", "VeraBI.ttf")  # bawaan ReportLab
    # Font kustom: letakkan *.ttf di folder instance/fonts → nama keluarga = nama berkas
    custom = Path(current_app.instance_path) / "fonts"
    if custom.is_dir():
        for f in custom.glob("*.ttf"):
            daftar.setdefault(f.stem.replace("_", " "), (f.name, None, None, None))

    hasil: dict = {}
    for family, files in daftar.items():
        gaya_ok = {}
        for gaya, nama_file in zip(GAYA, files):
            if not nama_file or nama_file.lower() not in indeks:
                continue
            path = indeks[nama_file.lower()]
            rl_name = f"{family.replace(' ', '')}-{gaya}"
            try:
                pdfmetrics.registerFont(TTFont(rl_name, str(path)))
                gaya_ok[gaya] = (rl_name, path)
            except Exception:  # font tidak didukung ReportLab
                continue
        if "regular" in gaya_ok:
            hasil[family] = gaya_ok
    _fonts = hasil
    return hasil


def daftar_font() -> list[dict]:
    return [
        {"family": fam, "styles": sorted(g.keys())}
        for fam, g in sorted(_muat_font().items(), key=lambda x: x[0])
    ]


def berkas_font(family: str, gaya: str) -> Path | None:
    g = _muat_font().get(family, {})
    return g.get(gaya, (None, None))[1]


def nama_font_rl(family: str, bold: bool, italic: bool) -> str:
    fonts = _muat_font()
    g = fonts.get(family) or fonts.get("Times New Roman") or fonts.get("Vera Sans")
    if not g:
        return "Times-Bold" if bold else "Times-Roman"
    kunci = "bolditalic" if bold and italic else "bold" if bold else "italic" if italic else "regular"
    for k in (kunci, "bold" if bold else "regular", "regular"):
        if k in g:
            return g[k][0]
    return next(iter(g.values()))[0]


# ======================================================================
#  Penomoran & penerbitan otomatis
# ======================================================================
def terbitkan(p: Pendaftaran) -> bool:
    """Beri nomor sertifikat (Tata Naskah Dinas, pola SF.*) bila peserta hadir & kegiatan selesai."""
    if p.nomor_sertifikat or not p.hadir or p.kegiatan.status != "selesai":
        return False
    from .penomoran import nomor_baru
    urut_peserta = sum(1 for x in p.kegiatan.pendaftaran if x.nomor_sertifikat) + 1
    p.nomor_sertifikat = nomor_baru("sertifikat", p.kegiatan.selesai, urut_peserta)
    p.kode_verifikasi = Pendaftaran.kode_baru()
    p.terbit = datetime.now()
    from .notifikasi import email_sertifikat
    email_sertifikat(p)  # best-effort; gagal kirim tidak mengganggu penerbitan
    return True


def terbitkan_otomatis() -> int:
    """Terbitkan sertifikat untuk semua peserta hadir pada kegiatan yang telah selesai."""
    calon = (Pendaftaran.query.join(Kegiatan)
             .filter(Pendaftaran.hadir.is_(True), Pendaftaran.nomor_sertifikat.is_(None),
                     Kegiatan.selesai < datetime.now())
             .all())
    n = sum(1 for p in calon if terbitkan(p))
    if n:
        db.session.commit()
    return n


# ======================================================================
#  Render PDF
# ======================================================================
def variabel(p: Pendaftaran) -> dict[str, str]:
    k, u = p.kegiatan, p.user
    tempat = k.tempat or ""
    if k.mode == "online":
        tempat = "secara daring" + (f" ({k.tempat})" if k.tempat else "")
    elif k.mode == "hybrid":
        tempat = f"{k.tempat or '-'} dan secara daring"
    return {
        "{nama}": u.nama,
        "{nip}": f"NIP. {u.nip}" if u.nip else "",
        "{instansi}": u.instansi or "",
        "{jabatan}": u.jabatan or "",
        "{kegiatan}": k.judul,
        "{kategori}": k.info_kategori["label"],
        "{tanggal}": rentang_tgl(k.mulai, k.selesai),
        "{tempat}": tempat,
        "{jp}": str(k.total_jp) if k.ber_jp else "",
        "{materi}": ", ".join(m.judul for m in k.materi),
        "{nomor}": p.nomor_sertifikat or "",
        "{kementerian}": Pengaturan.ambil("nama_instansi"),
        "{unit_kerja}": Pengaturan.ambil("unit_kerja"),
        "{kementerian_kapital}": Pengaturan.ambil("nama_instansi").upper(),
        "{unit_kerja_kapital}": (Pengaturan.ambil("unit_kerja") or "").upper(),
        "{alamat}": Pengaturan.ambil("alamat_instansi"),
        "{nip_angka}": u.nip or "-",
        "{penyelenggara}": getattr(k, "penyelenggara", None) or Pengaturan.ambil("unit_kerja"),
        "{keterangan_jp}": f", dengan jumlah {k.total_jp} Jam Pelajaran (JP)" if k.ber_jp and k.total_jp else "",
        "{tahun}": str(k.mulai.year),
        "{penandatangan}": k.ttd_nama or "",
        "{jabatan_penandatangan}": k.ttd_jabatan or "",
        "{nip_penandatangan}": f"NIP. {k.ttd_nip}" if k.ttd_nip else "",
        "{kota}": Pengaturan.ambil("kota"),
        "{tanggal_terbit}": tgl(p.terbit or datetime.now()),
    }


def _ganti(teks: str, var: dict) -> str:
    for k, v in var.items():
        teks = teks.replace(k, v)
    return teks


def _warna(nilai: str | None):
    try:
        return colors.HexColor(nilai) if nilai and nilai.startswith("#") else colors.black
    except Exception:
        return colors.black


def _qr_png(isi: str) -> ImageReader:
    buf = io.BytesIO()
    segno.make(isi, error="m").save(buf, kind="png", scale=10, border=1)
    buf.seek(0)
    return ImageReader(buf)


def _gambar_teks(c, f: dict, teks: str, k: float, tinggi_hal: float) -> None:
    """Gambar satu teks dinamis dengan metrik baris yang sama dengan Fabric.js."""
    fs_px = float(f.get("fontSize", 20))
    size = fs_px * k
    lebar = float(f.get("width", 300)) * k
    x = float(f.get("left", 0)) * k
    top = float(f.get("top", 0))
    lh = float(f.get("lineHeight", 1.16))
    font = nama_font_rl(f.get("fontFamily", "Times New Roman"),
                        str(f.get("fontWeight", "normal")) in ("bold", "700", "800", "900"),
                        f.get("fontStyle") == "italic")
    cs = float(f.get("charSpacing", 0)) / 1000 * size
    align = f.get("textAlign", "left")

    baris: list[str] = []
    for para in teks.split("\n"):
        baris += simpleSplit(para, font, size, lebar) or [""]

    c.saveState()
    c.setFillColor(_warna(f.get("fill")))
    c.setStrokeColor(_warna(f.get("fill")))
    if f.get("opacity") is not None:
        c.setFillAlpha(float(f["opacity"]))
    c.setFont(font, size)
    for i, line in enumerate(baris):
        baseline_px = top + i * fs_px * lh * 1.13 + fs_px * 1.13 - 0.222 * fs_px
        y = tinggi_hal - baseline_px * k
        w = pdfmetrics.stringWidth(line, font, size) + cs * max(len(line) - 1, 0)
        if align == "center":
            x0 = x + (lebar - w) / 2
        elif align == "right":
            x0 = x + lebar - w
        else:
            x0 = x
        c.drawString(x0, y, line, charSpace=cs)
        if f.get("underline") and line:
            c.setLineWidth(max(size * 0.05, 0.5))
            c.line(x0, y - size * 0.12, x0 + w, y - size * 0.12)
    c.restoreState()


def _halaman_default(c, p: Pendaftaran, var: dict, W: float, H: float, url: str) -> None:
    """Layout bawaan sertifikat sesuai Tata Naskah Dinas Lampiran U (Bentuk dan Susunan Sertifikat).

    Kepala : kop berisi logo & nama instansi (kapital); "SERTIFIKAT" simetris di bawah logo;
             "NOMOR" di bawah kata sertifikat.
    Batang : pejabat yang menetapkan, identitas penerima, substansi, tempat & waktu.
    Kaki   : tempat & tanggal; nama jabatan diakhiri koma; tanda tangan; nama lengkap; NIP;
             pasfoto 3x4 di kiri bawah.
    Huruf  : kop Figtree (Pasal 56 ayat 3), isi Arial (Pasal 56 ayat 2).
    """
    hijau, hijau_tua, emas = colors.HexColor("#475569"), colors.HexColor("#1e293b"), colors.HexColor("#64748b")
    hitam = colors.black
    kop_b = nama_font_rl("Figtree", True, False)
    kop_r = nama_font_rl("Figtree", False, False)
    isi_r = nama_font_rl("Arial", False, False)
    isi_b = nama_font_rl("Arial", True, False)

    c.setFillColor(colors.white); c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setStrokeColor(hijau_tua); c.setLineWidth(6); c.rect(18, 18, W - 36, H - 36)
    c.setStrokeColor(emas); c.setLineWidth(1.2); c.rect(28, 28, W - 56, H - 56)

    # ---- Kepala: logo di tengah, nama instansi kapital, alamat ----
    logo = logo_berkas()
    if logo:
        c.drawImage(ImageReader(str(logo)), W / 2 - 27, H - 92, 54, 52, mask="auto")
    c.setFillColor(hijau_tua)
    c.setFont(kop_b, 15); c.drawCentredString(W / 2, H - 110, var["{kementerian_kapital}"])
    c.setFont(kop_b, 11); c.drawCentredString(W / 2, H - 125, var["{unit_kerja_kapital}"])
    c.setFillColor(colors.HexColor("#333333"))
    c.setFont(kop_r, 7.5); c.drawCentredString(W / 2, H - 137, var["{alamat}"])
    c.setStrokeColor(hijau_tua); c.setLineWidth(1.4); c.line(60, H - 144, W - 60, H - 144)
    c.setStrokeColor(emas); c.setLineWidth(.6); c.line(60, H - 147, W - 60, H - 147)

    c.setFillColor(hijau_tua)
    c.setFont(isi_b, 30); c.drawCentredString(W / 2, H - 182, "SERTIFIKAT", charSpace=4)
    c.setFillColor(hitam)
    c.setFont(isi_r, 11); c.drawCentredString(W / 2, H - 199, f"NOMOR : {var['{nomor}']}")

    # ---- Batang tubuh ----
    x0, xl, xt, xv = 110, 130, 215, 225
    c.setFont(isi_r, 11)
    penetap = var["{jabatan_penandatangan}"] or "Pejabat yang berwenang"
    for i, baris in enumerate(simpleSplit(f"{penetap}, menyatakan bahwa :", isi_r, 11, W - 2 * x0)):
        c.drawString(x0, H - 228 - i * 14, baris)
    y = H - 250
    for label, nilai, tebal in (("Nama", var["{nama}"], True), ("NIP", var["{nip_angka}"], False),
                                ("Jabatan", var["{jabatan}"] or "-", False), ("Instansi", var["{instansi}"] or "-", False)):
        c.setFont(isi_r, 11); c.drawString(xl, y, label); c.drawString(xt, y, ":")
        font = isi_b if tebal else isi_r
        ukuran = 13 if tebal else 11
        for j, baris in enumerate(simpleSplit(nilai, font, ukuran, W - xv - 110) or [""]):
            c.setFont(font, ukuran); c.drawString(xv, y - j * 14, baris)
        y -= 17 + 14 * max(0, len(simpleSplit(nilai, font, ukuran, W - xv - 110)) - 1)

    y -= 8
    c.setFont(isi_b, 11); c.drawString(x0, y, "TELAH MENGIKUTI :")
    y -= 20
    c.setFillColor(hijau_tua)
    for baris in simpleSplit(var["{kegiatan}"], isi_b, 14, W - 2 * x0 - 20):
        c.setFont(isi_b, 14); c.drawCentredString(W / 2, y, baris); y -= 17
    c.setFillColor(hitam)
    ket = (f"yang diselenggarakan oleh {var['{penyelenggara}']} pada {var['{tanggal}']}"
           + (f" bertempat di {var['{tempat}']}" if var["{tempat}"] and not var["{tempat}"].startswith("secara") else
              (f" {var['{tempat}']}" if var["{tempat}"] else ""))
           + var["{keterangan_jp}"] + ".")
    for baris in simpleSplit(ket, isi_r, 10.5, W - 2 * x0 - 20):
        c.setFont(isi_r, 10.5); c.drawCentredString(W / 2, y - 2, baris); y -= 13

    # ---- Kaki: tempat & tanggal, jabatan + koma, ttd, nama, NIP (kanan) ----
    fx, lebar = W - 215, 250
    c.setFillColor(hitam)
    c.setFont(isi_r, 10.5); c.drawCentredString(fx, 150, f"{var['{kota}']}, {var['{tanggal_terbit}']}")
    yj = 136
    for baris in simpleSplit(f"{penetap},", isi_r, 10.5, lebar):
        c.drawCentredString(fx, yj, baris); yj -= 12.5
    nama_ttd = var["{penandatangan}"] or "(....................................)"
    c.setFont(isi_b, 10.5); c.drawCentredString(fx, 68, nama_ttd)
    if var["{penandatangan}"]:
        lebar_nama = pdfmetrics.stringWidth(nama_ttd, isi_b, 10.5)
        c.setLineWidth(.6); c.setStrokeColor(hitam); c.line(fx - lebar_nama / 2, 65, fx + lebar_nama / 2, 65)
    c.setFont(isi_r, 10); c.drawCentredString(fx, 53, var["{nip_penandatangan}"])

    # ---- Kiri bawah: pasfoto 3x4 cm (jika diperlukan) + QR verifikasi ----
    pw, ph = 85.04, 113.39  # 3 x 4 cm
    c.setStrokeColor(colors.HexColor("#9CA3AF")); c.setLineWidth(.8); c.setDash(3, 2)
    c.rect(x0, 46, pw, ph); c.setDash()
    c.setFillColor(colors.HexColor("#9CA3AF")); c.setFont(isi_r, 8)
    c.drawCentredString(x0 + pw / 2, 46 + ph / 2 + 4, "Pas foto"); c.drawCentredString(x0 + pw / 2, 46 + ph / 2 - 7, "3 x 4")
    c.drawImage(_qr_png(url), x0 + pw + 18, 60, 66, 66)
    c.setFillColor(colors.HexColor("#6B7280")); c.setFont(isi_r, 6.5)
    c.drawCentredString(x0 + pw + 51, 50, "Pindai untuk verifikasi")


def _lampiran_materi(c, p: Pendaftaran, W: float, H: float) -> None:
    """Halaman 2: transkrip materi & JP (kop Figtree, isi Arial – Tata Naskah Dinas Pasal 56)."""
    k = p.kegiatan
    hijau = colors.HexColor("#1e293b")
    kop_b, kop_r = nama_font_rl("Figtree", True, False), nama_font_rl("Figtree", False, False)
    isi_r, isi_b = nama_font_rl("Arial", False, False), nama_font_rl("Arial", True, False)
    c.showPage()
    c.setFillColor(hijau)
    c.setFont(kop_b, 13); c.drawCentredString(W / 2, H - 50, Pengaturan.ambil("nama_instansi").upper())
    c.setFont(kop_b, 9); c.drawCentredString(W / 2, H - 63, (Pengaturan.ambil("unit_kerja") or "").upper())
    c.setStrokeColor(hijau); c.setLineWidth(.8); c.line(60, H - 71, W - 60, H - 71)
    c.setFont(isi_b, 15); c.drawCentredString(W / 2, H - 98, "TRANSKRIP MATERI DAN JAM PELAJARAN")
    c.setFont(isi_r, 10.5)
    c.drawCentredString(W / 2, H - 115, f"Lampiran Sertifikat Nomor {p.nomor_sertifikat or '-'}")
    c.setFillColor(colors.black)
    for i, (label, nilai) in enumerate((("Nama", p.user.nama),
                                        ("Kegiatan", f"{k.judul} ({k.info_kategori['label']})"),
                                        ("Pelaksanaan", rentang_tgl(k.mulai, k.selesai)))):
        y = H - 145 - i * 15
        c.drawString(70, y, label); c.drawString(150, y, ":"); c.drawString(160, y, nilai)
    data = [["No", "Materi", "Narasumber", "JP"]]
    data += [[str(i), m.judul, m.narasumber or "-", str(m.jp)] for i, m in enumerate(k.materi, 1)]
    data.append(["", "JUMLAH", "", str(k.total_jp)])
    t = Table(data, colWidths=[35, W - 140 - 35 - 170 - 50, 170, 50])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), isi_b, 10.5), ("FONT", (0, 1), (-1, -1), isi_r, 10.5),
        ("FONT", (0, -1), (-1, -1), isi_b, 10.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
        ("GRID", (0, 0), (-1, -1), 0.6, hijau),
        ("ALIGN", (0, 0), (0, -1), "CENTER"), ("ALIGN", (-1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    _, th = t.wrapOn(c, W - 140, H)
    t.drawOn(c, 70, H - 200 - th)


def templat_efektif(k) -> Template | None:
    """Desain untuk kegiatan k: desain kegiatan, lalu desain default, lalu desain pertama."""
    if k.template:
        return k.template
    try:
        default_id = int(Pengaturan.ambil("template_default") or 0)
    except ValueError:
        default_id = 0
    if default_id:
        t = db.session.get(Template, default_id)
        if t:
            return t
    return Template.query.order_by(Template.id).first()


def render_pdf(p: Pendaftaran, tpl: Template | None = None) -> bytes:
    k = p.kegiatan
    tpl = tpl or templat_efektif(k)
    orientasi = tpl.orientasi if tpl else "landscape"
    W, H = landscape(A4) if orientasi == "landscape" else A4
    var = variabel(p)
    url = url_for("main.verifikasi", kode=p.kode_verifikasi, _external=True)

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Sertifikat {p.user.nama}")
    c.setAuthor(Pengaturan.ambil("nama_instansi"))

    bg = Path(current_app.instance_path) / "desain" / tpl.background if tpl and tpl.background else None
    if bg and bg.is_file():
        px_w, _ = KANVAS[orientasi]
        skala = W / px_w
        c.drawImage(ImageReader(str(bg)), 0, 0, W, H)
        # Logo instansi digambar otomatis di kop bila desain tidak memuat gambar sendiri
        # (desain bawaan netral tidak membawa logo). Desain dengan gambar sendiri tetap utuh.
        design = json.loads(tpl.design_json or "{}")
        logo = logo_berkas()
        if logo and not any(o.get("type") == "image" for o in design.get("objects", [])):
            c.drawImage(ImageReader(str(logo)), W / 2 - 34, H - 100, 68, 68,
                        preserveAspectRatio=True, anchor="c", mask="auto")
        fields = json.loads(tpl.fields_json or "{}")
        for f in fields.get("texts", []):
            _gambar_teks(c, f, _ganti(f.get("text", ""), var), skala, H)
        for q in fields.get("qr", []):
            s = float(q["size"]) * skala
            c.drawImage(_qr_png(url), float(q["left"]) * skala, H - float(q["top"]) * skala - s, s, s)
    else:
        _halaman_default(c, p, var, W, H, url)

    if k.ber_jp and k.materi:
        _lampiran_materi(c, p, W, H)
    c.save()
    return buf.getvalue()


def berkas_pdf(p: Pendaftaran) -> Path:
    """PDF tersimpan (cache); dirender ulang bila template/kegiatan berubah."""
    folder = Path(current_app.instance_path) / "sertifikat"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{p.kode_verifikasi}.pdf"
    tpl = templat_efektif(p.kegiatan)
    stempel = max(filter(None, [tpl.diperbarui if tpl else None, p.kegiatan.diperbarui, p.kegiatan.dibuat]))
    if not path.is_file() or datetime.fromtimestamp(path.stat().st_mtime) < stempel:
        path.write_bytes(render_pdf(p))
    return path
