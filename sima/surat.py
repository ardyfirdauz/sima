"""Surat pengantar akumulasi sertifikat → DOCX siap unggah ke Srikandi.

Dua sumber:
  * online : naskah disusun aplikasi (format Surat Pengantar naskah dinas + lampiran daftar sertifikat)
  * word   : templat DOCX milik instansi (format Srikandi) diisi parameter ${...}

Empat cara penomoran (dipilih di form):
  * srikandi : parameter ${nomor_naskah} DIBIARKAN di dokumen sehingga terisi otomatis
               oleh penomoran Srikandi saat naskah diunggah/diproses. Nomor yang diberikan
               Srikandi kemudian dicatat kembali di aplikasi.
  * aplikasi : nomor dibuat aplikasi mengikuti Tata Naskah Dinas Instansi Anda
               (Tata Naskah Dinas, pola SP.{N}/{JAB}/{UP}/{K}/{B}/{MM}/{Y}) lalu
               diregistrasikan sebagai nomor manual di Srikandi.
  * manual   : admin mengetik nomor SP sendiri; divalidasi terhadap formula aktif di
               `penomoran.validasi_nomor()` lalu langsung tercetak di DOCX.
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from flask import current_app
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .models import Pendaftaran, Pengaturan, SuratPengantar
from .logo import logo_berkas
from .sertifikat import rentang_tgl, terbitkan, tgl

PARAM_NOMOR = "${nomor_naskah}"
PARAMETER = {
    "${nomor_naskah}": "Nomor naskah (dibiarkan untuk Srikandi pada mode 'srikandi')",
    "${tanggal_naskah}": "Tanggal surat",
    "${hal}": "Hal / perihal",
    "${sifat}": "Sifat surat",
    "${lampiran}": "Jumlah lampiran",
    "${tujuan}": "Yth. tujuan surat",
    "${nama_kegiatan}": "Judul kegiatan",
    "${kategori_kegiatan}": "Kategori (Diklat, Rapat, …)",
    "${tanggal_kegiatan}": "Tanggal pelaksanaan",
    "${tempat_kegiatan}": "Tempat pelaksanaan",
    "${jumlah_sertifikat}": "Jumlah sertifikat (angka + terbilang)",
    "${total_jp}": "Total Jam Pelajaran",
    "${daftar_sertifikat}": "TABEL daftar sertifikat (tulis sendiri di satu paragraf)",
    "${kementerian}": "Nama instansi",
    "${unit_kerja}": "Unit kerja / eselon I",
    "${nama_penandatangan}": "Nama penandatangan",
    "${jabatan_penandatangan}": "Jabatan penandatangan",
    "${nip_penandatangan}": "NIP penandatangan",
    "${kota}": "Kota penerbitan",
}


def terbilang(n: int) -> str:
    s = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]
    if n < 12:
        return s[n] if n else "nol"
    if n < 20:
        return terbilang(n - 10) + " belas"
    if n < 100:
        return (terbilang(n // 10) + " puluh " + (s[n % 10] if n % 10 else "")).strip()
    if n < 200:
        return ("seratus " + (terbilang(n - 100) if n > 100 else "")).strip()
    if n < 1000:
        return (terbilang(n // 100) + " ratus " + (terbilang(n % 100) if n % 100 else "")).strip()
    if n < 2000:
        return ("seribu " + (terbilang(n - 1000) if n > 1000 else "")).strip()
    return (terbilang(n // 1000) + " ribu " + (terbilang(n % 1000) if n % 1000 else "")).strip()


def daftar_peserta(s: SuratPengantar) -> list[Pendaftaran]:
    """Peserta hadir (akumulasi sertifikat). Bila kegiatan selesai, nomor diterbitkan dulu."""
    hadir = [p for p in s.kegiatan.pendaftaran if p.hadir]
    if s.kegiatan.status == "selesai":
        for p in hadir:
            terbitkan(p)
    return sorted(hadir, key=lambda p: (p.nomor_sertifikat is None, p.nomor_sertifikat or "", p.user.nama))


def nilai_parameter(s: SuratPengantar, peserta: list) -> dict[str, str]:
    k = s.kegiatan
    n = len(peserta)
    tempat = {"online": "secara daring", "hybrid": f"{k.tempat or '-'} dan secara daring"}.get(k.mode, k.tempat or "-")
    v = {
        "${tanggal_naskah}": tgl(s.tanggal),
        "${hal}": s.hal,
        "${sifat}": s.sifat or "Biasa",
        "${lampiran}": "1 (satu) berkas",
        "${tujuan}": s.tujuan,
        "${nama_kegiatan}": k.judul,
        "${kategori_kegiatan}": k.info_kategori["label"],
        "${tanggal_kegiatan}": rentang_tgl(k.mulai, k.selesai),
        "${tempat_kegiatan}": tempat,
        "${jumlah_sertifikat}": f"{n} ({terbilang(n)})",
        "${total_jp}": str(k.total_jp) if k.ber_jp else "-",
        "${kementerian}": Pengaturan.ambil("nama_instansi"),
        "${unit_kerja}": Pengaturan.ambil("unit_kerja"),
        "${nama_penandatangan}": s.ttd_nama or "",
        "${jabatan_penandatangan}": s.ttd_jabatan or "",
        "${nip_penandatangan}": f"NIP. {s.ttd_nip}" if s.ttd_nip else "",
        "${kota}": Pengaturan.ambil("kota"),
    }
    if s.nomor:  # mode aplikasi, atau nomor Srikandi sudah dicatat kembali
        v[PARAM_NOMOR] = s.nomor
    return v


# ----------------------------------------------------------------- util DOCX
def _paragraf_semua(doc):
    def dari(container):
        for p in container.paragraphs:
            yield p
        for t in container.tables:
            for row in t.rows:
                for cell in row.cells:
                    yield from dari(cell)
    yield from dari(doc)
    for sec in doc.sections:
        for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            if part is not None:
                yield from dari(part)


def _ganti_di_paragraf(p, nilai: dict) -> None:
    teks = "".join(r.text for r in p.runs)
    if "${" not in teks:
        return
    baru = teks
    for k, v in nilai.items():
        baru = baru.replace(k, v)
    if baru != teks and p.runs:
        p.runs[0].text = baru
        for r in p.runs[1:]:
            r.text = ""


def _border(tabel) -> None:
    tbl_pr = tabel._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for sisi in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{sisi}")
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "4"); el.set(qn("w:space"), "0"); el.set(qn("w:color"), "000000")
        borders.append(el)
    tbl_pr.append(borders)


def _garis_bawah(p, tebal: str = "18") -> None:
    bdr = OxmlElement("w:pBdr")
    bawah = OxmlElement("w:bottom")
    for a, b in (("w:val", "thickThinSmallGap"), ("w:sz", tebal), ("w:space", "4"), ("w:color", "006B3C")):
        bawah.set(qn(a), b)
    bdr.append(bawah)
    p._p.get_or_add_pPr().append(bdr)


def _kop(doc) -> None:
    """Kop naskah dinas Instansi Anda dengan logo."""
    tabel = doc.add_table(rows=1, cols=2)
    tabel.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabel.autofit = False
    kiri, kanan = tabel.rows[0].cells
    kiri.width, kanan.width = Cm(2.6), Cm(13.9)

    p_logo = kiri.paragraphs[0]
    p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    logo = logo_berkas()
    if logo:
        p_logo.add_run().add_picture(str(logo), width=Cm(2.0))

    baris = [
        (Pengaturan.ambil("nama_instansi").upper(), True, 14),
        ((Pengaturan.ambil("unit_kerja") or "").upper(), True, 12),
    ]
    # Huruf kop: Figtree (Tata Naskah Dinas Pasal 56 ayat 3). Pasang font Figtree di komputer
    # pengolah naskah (berkas TTF tersedia di sima/static/fonts) agar tampil sesuai.
    p = kanan.paragraphs[0]
    for i, (teks, tebal, ukuran) in enumerate(baris):
        if i:
            p = kanan.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(teks)
        r.bold = tebal
        r.font.size = Pt(ukuran)
        r.font.name = "Figtree"
    p = kanan.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(Pengaturan.ambil("alamat_instansi"))
    r.font.size = Pt(8.5)
    r.font.name = "Figtree"
    _garis_bawah(p)


def _isi_tabel(doc, peserta: list, k) -> object:
    kolom = ["No", "Nama", "NIP", "Jabatan / Instansi", "Nomor Sertifikat"] + (["JP"] if k.ber_jp else [])
    t = doc.add_table(rows=1, cols=len(kolom))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _border(t)
    for c, judul in zip(t.rows[0].cells, kolom):
        c.text = ""
        run = c.paragraphs[0].add_run(judul)
        run.bold = True
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for i, p in enumerate(peserta, 1):
        sel = t.add_row().cells
        isi = [f"{i}.", p.user.nama, p.user.nip or "-",
               " / ".join(x for x in (p.user.jabatan, p.user.instansi) if x) or "-",
               p.nomor_sertifikat or "(terbit setelah kegiatan selesai)"]
        if k.ber_jp:
            isi.append(str(k.total_jp))
        for c, v in zip(sel, isi):
            c.text = v
        sel[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in t.rows:
        for c in row.cells:
            for par in c.paragraphs:
                for r in par.runs:
                    r.font.size = Pt(10)
    return t


def _metadata(doc, s: SuratPengantar) -> None:
    cp = doc.core_properties
    cp.title = s.hal
    cp.subject = s.nomor or "Nomor diisi oleh Srikandi (${nomor_naskah})"
    cp.category = "Surat Pengantar (SP) — Tata Naskah Dinas"
    cp.keywords = f"SRIKANDI; Surat Pengantar; Sertifikat; Tata Naskah Dinas; {s.klasifikasi or ''}"
    cp.author = Pengaturan.ambil("nama_instansi")
    cp.comments = f"Dibuat Sistem Agenda & Sertifikat {datetime.now():%d-%m-%Y %H:%M}"


# ----------------------------------------------------------------- sumber: online
def dokumen_online(s: SuratPengantar) -> Document:
    peserta = daftar_peserta(s)
    v = nilai_parameter(s, peserta)
    nomor = s.nomor or PARAM_NOMOR
    k = s.kegiatan

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    # Pasal 58: tepi kiri ≥ 3 cm, kanan ≥ 2 cm, bawah ≥ 2,5 cm; atas 2 spasi di bawah kop
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(3), Cm(2), Cm(2), Cm(2.5)
    gaya = doc.styles["Normal"]
    gaya.font.name = "Arial"; gaya.font.size = Pt(11)
    gaya.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    gaya.paragraph_format.space_after = Pt(0)

    def par(teks="", tebal=False, rata=None, ukuran=None, garis_bawah=False, setelah=0):
        p = doc.add_paragraph()
        if teks:
            r = p.add_run(teks); r.bold = tebal; r.underline = garis_bawah
            if ukuran:
                r.font.size = Pt(ukuran)
        if rata:
            p.alignment = rata
        p.paragraph_format.space_after = Pt(setelah)
        return p

    # ---- Kepala (Tata Naskah Dinas Lampiran M) ----
    # a. kop berisi logo & nama instansi; b. Nomor di kiri bawah kop;
    # c. tanggal di kanan sebaris dengan nomor; d. "Yth."; e. "SURAT PENGANTAR" simetris, kapital.
    _kop(doc)
    p_no = par(f"Nomor : {nomor}", setelah=10)
    p_no.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
    p_no.add_run(f"\t{v['${tanggal_naskah}']}")

    par(f"Yth. {s.tujuan}")
    par(s.tujuan_alamat if getattr(s, "tujuan_alamat", None) else "di Tempat", setelah=14)
    par("SURAT PENGANTAR", True, WD_ALIGN_PARAGRAPH.CENTER, 12, setelah=10)

    t = doc.add_table(rows=2, cols=4)
    _border(t)
    lebar = (Cm(1.2), Cm(8.3), Cm(3), Cm(4))
    for i, judul in enumerate(("No.", "Naskah Dinas/Barang yang Dikirimkan", "Banyaknya", "Keterangan")):
        c = t.rows[0].cells[i]; c.width = lebar[i]; c.text = ""
        r = c.paragraphs[0].add_run(judul); r.bold = True
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    uraian = (f"Sertifikat {k.judul_berkategori} tanggal {v['${tanggal_kegiatan}']}"
              + (f" ({k.total_jp} JP)" if k.ber_jp and k.total_jp else "")
              + " a.n. peserta sebagaimana tercantum dalam lampiran")
    isi = ("1.", uraian, f"{len(peserta)} ({terbilang(len(peserta))}) lembar",
           s.isi or "Disampaikan dengan hormat untuk diketahui dan dipergunakan sebagaimana mestinya.")
    for i, teks in enumerate(isi):
        c = t.rows[1].cells[i]; c.width = lebar[i]; c.text = teks
    t.rows[1].cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    par(setelah=16)

    # ---- Kaki (Lampiran M): penerima di kiri, pengirim di kanan ----
    ttd = doc.add_table(rows=1, cols=2)
    kiri, kanan = ttd.rows[0].cells
    blok_kiri = [("Diterima tanggal ....................", False), ("Penerima", True), ("Nama jabatan,", False),
                 ("", False), ("", False), ("", False), ("Nama Lengkap ....................", False),
                 ("NIP. ....................", False), ("No. Telepon : ....................", False)]
    blok_kanan = [("", False), ("Pengirim", True), (f"{s.ttd_jabatan or 'Nama jabatan'},", False),
                  ("", False), ("", False), ("", False), (s.ttd_nama or "Nama Lengkap", True),
                  (v["${nip_penandatangan}"] or "NIP. ....................", False)]
    for sel, blok in ((kiri, blok_kiri), (kanan, blok_kanan)):
        for i, (teks, tebal) in enumerate(blok):
            p = sel.paragraphs[0] if i == 0 else sel.add_paragraph()
            r = p.add_run(teks); r.bold = tebal
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    if s.tembusan:
        par(setelah=12)
        par("Tembusan:", ukuran=10)
        for i, baris_t in enumerate(x for x in s.tembusan.splitlines() if x.strip()):
            par(f"{i + 1}. {baris_t.strip()}", ukuran=10)

    # Lampiran
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    for teks in ("LAMPIRAN", f"SURAT PENGANTAR {Pengaturan.ambil('nama_instansi').upper()}",
                 (Pengaturan.ambil("unit_kerja") or "").upper(),
                 f"NOMOR      {nomor}", f"TANGGAL   {v['${tanggal_naskah}']}"):
        p = par(teks, ukuran=10); p.paragraph_format.left_indent = Cm(9)
    par(setelah=10)
    par(f"DAFTAR PENERIMA SERTIFIKAT {k.judul.upper()}", True, WD_ALIGN_PARAGRAPH.CENTER, 11)
    par(f"{k.info_kategori['label']} · {v['${tanggal_kegiatan}']} · {v['${tempat_kegiatan}']}"
        + (f" · {k.total_jp} JP" if k.ber_jp else ""), rata=WD_ALIGN_PARAGRAPH.CENTER, ukuran=10, setelah=8)
    _isi_tabel(doc, peserta, k)
    if k.ber_jp and k.materi:
        par(setelah=10)
        par("Rincian materi:", True, ukuran=10)
        for i, m in enumerate(k.materi, 1):
            par(f"{i}. {m.judul} ({m.jp} JP)" + (f" – {m.narasumber}" if m.narasumber else ""), ukuran=10)

    _metadata(doc, s)
    return doc


# ----------------------------------------------------------------- sumber: templat Word
def dokumen_dari_templat(path: Path, s: SuratPengantar) -> Document:
    doc = Document(str(path))
    peserta = daftar_peserta(s)
    v = nilai_parameter(s, peserta)

    for p in list(_paragraf_semua(doc)):
        if "".join(r.text for r in p.runs).strip() == "${daftar_sertifikat}":
            t = _isi_tabel(doc, peserta, s.kegiatan)
            p._p.addnext(t._tbl)
            p._p.getparent().remove(p._p)
    for p in _paragraf_semua(doc):
        _ganti_di_paragraf(p, v)  # parameter lain milik Srikandi (mis. ${jabatan_pengirim}) dibiarkan
    _metadata(doc, s)
    return doc


def templat_contoh() -> bytes:
    """Templat Word contoh berisi parameter yang dikenali aplikasi & Srikandi."""
    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(11)
    _kop(doc)
    # Urutan kepala sesuai Tata Naskah Dinas Lampiran M: Nomor (kiri) sebaris tanggal (kanan), Yth., judul.
    p_no = doc.add_paragraph("Nomor : ${nomor_naskah}\t${tanggal_naskah}")
    p_no.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
    doc.add_paragraph("Yth. ${tujuan}\ndi Tempat")
    p = doc.add_paragraph("SURAT PENGANTAR")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].bold = True
    doc.add_paragraph("Bersama ini kami sampaikan ${jumlah_sertifikat} sertifikat "
                      "${nama_kegiatan} yang dilaksanakan pada ${tanggal_kegiatan} di ${tempat_kegiatan} "
                      "(${total_jp} JP), dengan rincian sebagai berikut:")
    doc.add_paragraph("${daftar_sertifikat}")
    doc.add_paragraph("Demikian disampaikan, atas perhatiannya diucapkan terima kasih.")
    p = doc.add_paragraph("${kota}, ${tanggal_naskah}\n${jabatan_penandatangan},\n\n\n\n${nama_penandatangan}\n${nip_penandatangan}")
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph()
    doc.add_paragraph("— Daftar parameter (hapus bagian ini) —").runs[0].italic = True
    for k_, ket in PARAMETER.items():
        doc.add_paragraph(f"{k_.replace('${', '$ {')}  : {ket}").runs[0].font.size = Pt(9)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- metadata registrasi Srikandi
def metadata_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Naskah Keluar"
    ws.append(["No", "Nomor Naskah", "Tanggal Naskah", "Jenis Naskah", "Kode Klasifikasi", "Hal", "Sifat",
               "Tujuan", "Penandatangan", "Status Nomor", "Nama Berkas"])
    for i, s in enumerate(SuratPengantar.query.order_by(SuratPengantar.tanggal, SuratPengantar.id).all(), 1):
        ws.append([i, s.nomor or "(diisi Srikandi)", s.tanggal.strftime("%d-%m-%Y"), "Surat Pengantar", s.klasifikasi,
                   s.hal, s.sifat, s.tujuan, f"{s.ttd_jabatan or ''} – {s.ttd_nama or ''}",
                   "Nomor aplikasi (registrasi manual)" if s.mode_nomor == "aplikasi" else
                   ("Nomor Srikandi tercatat" if s.nomor else "Menunggu penomoran otomatis Srikandi"),
                   Path(s.berkas_hasil).name if s.berkas_hasil else ""])
    ws2 = wb.create_sheet("Sertifikat")
    ws2.append(["No", "Nomor Sertifikat", "Tanggal Terbit", "Nama", "NIP", "Kegiatan", "Kategori", "JP", "Kode Verifikasi"])
    data = (Pendaftaran.query.filter(Pendaftaran.nomor_sertifikat.isnot(None)).order_by(Pendaftaran.terbit).all())
    for i, p in enumerate(data, 1):
        ws2.append([i, p.nomor_sertifikat, p.terbit.strftime("%d-%m-%Y") if p.terbit else "", p.user.nama, p.user.nip or "",
                    p.kegiatan.judul, p.kegiatan.info_kategori["label"], p.kegiatan.total_jp or "", p.kode_verifikasi])
    for sh in (ws, ws2):
        for c in sh[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="006B3C")
        for kol in sh.columns:
            sh.column_dimensions[kol[0].column_letter].width = min(48, max(10, *(len(str(c.value or "")) + 2 for c in kol)))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
