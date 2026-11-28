"""Data contoh untuk percobaan pertama."""
import json
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from .models import Kegiatan, Materi, Pendaftaran, Template, User, db


def desain_bawaan() -> Template:
    """Template 'Instansi Anda' siap pakai (dibuat dengan desainer kanvas)."""
    sumber = Path(__file__).parent / "desain_bawaan"
    data = json.loads((sumber / "umum.json").read_text(encoding="utf-8"))
    nama_png = f"tpl_bawaan_{int(time.time())}.png"
    shutil.copy(sumber / "umum.png", Path(current_app.instance_path) / "desain" / nama_png)
    tpl = Template(nama=data["nama"], orientasi=data["orientasi"], design_json=json.dumps(data["design"]),
                   fields_json=json.dumps(data["fields"]), background=nama_png, thumbnail=data.get("thumbnail"))
    db.session.add(tpl)
    db.session.flush()
    return tpl


def isi_contoh() -> None:
    admin = User(nama="Administrator", email="admin@contoh.go.id", role="admin",
                 instansi="Instansi Anda")
    admin.set_password("admin123")
    budi = User(nama="BUDI SANTOSO, S.Kom.", email="peserta@contoh.go.id", nip="198801012010011001",
                instansi="Instansi Anda", jabatan="Pranata Komputer Ahli Muda", role="peserta")
    budi.set_password("peserta123")
    siti = User(nama="SITI AMINAH, S.E.", email="siti@contoh.go.id", nip="199002022015032002",
                instansi="Unit Kerja Contoh", jabatan="Analis Keuangan", role="peserta")
    siti.set_password("peserta123")
    panitia = User(nama="PANITIA CONTOH", email="panitia@contoh.go.id", nip="199103032016043003",
                   instansi="Instansi Anda", jabatan="Panitia Kegiatan", role="panitia")
    panitia.set_password("panitia123")
    db.session.add_all([admin, budi, siti, panitia])

    tpl = Template.query.first() or desain_bawaan()

    now = datetime.now().replace(second=0, microsecond=0)
    ttd = dict(ttd_nama="Dr. NAMA PEJABAT, S.Hut., M.Si.", ttd_jabatan="Kepala Unit Kerja Contoh",
               ttd_nip="197001011995031001")

    diklat = Kegiatan(judul="Diklat Kepemimpinan Pengawas Angkatan III", kategori="diklat", mode="offline",
                      mulai=now - timedelta(days=10, hours=2), selesai=now - timedelta(days=8),
                      tempat="Ruang Pertemuan Utama", template_id=tpl.id, **ttd)
    diklat.materi = [
        Materi(judul="Wawasan Kebangsaan dan Nilai Bela Negara", narasumber="Drs. Ahmad Yani, M.Si.", jp=6, urutan=1),
        Materi(judul="Kepemimpinan Pelayanan", narasumber="Dr. Rina Kartika", jp=8, urutan=2),
        Materi(judul="Manajemen Kinerja dan SKP", narasumber="Hendra Gunawan, M.M.", jp=6, urutan=3),
        Materi(judul="Aktualisasi dan Rencana Aksi", narasumber="Tim Widyaiswara", jp=10, urutan=4),
    ]
    webinar = Kegiatan(judul="Webinar Transformasi Digital Pelayanan Publik", kategori="webinar", mode="online",
                       mulai=now - timedelta(minutes=30), selesai=now + timedelta(hours=2),
                       tempat="Zoom Meeting", tautan="https://zoom.us/j/0000000000", template_id=tpl.id, jp_manual=3, **ttd)
    rapat = Kegiatan(judul="Rapat Koordinasi Penyusunan Anggaran 2027", kategori="rapat", mode="hybrid",
                     mulai=(now + timedelta(days=2)).replace(hour=9, minute=0),
                     selesai=(now + timedelta(days=2)).replace(hour=12, minute=0),
                     tempat="Ruang Rapat Lt. 3", template_id=tpl.id, **ttd)
    seminar = Kegiatan(judul="Seminar Nasional Reformasi Birokrasi", kategori="seminar", mode="offline",
                       mulai=(now + timedelta(days=6)).replace(hour=8, minute=0),
                       selesai=(now + timedelta(days=6)).replace(hour=15, minute=0),
                       tempat="Gedung Serbaguna", template_id=tpl.id, **ttd)
    seminar.materi = [Materi(judul="Arah Kebijakan Reformasi Birokrasi", narasumber="Instansi PANRB", jp=2, urutan=1),
                      Materi(judul="Praktik Baik Zona Integritas", narasumber="Ombudsman RI", jp=2, urutan=2)]
    db.session.add_all([diklat, webinar, rapat, seminar])
    db.session.flush()

    peserta_uji = [budi, siti]
    for i in range(3, 26):
        u = User(nama=f"PESERTA UJI {i:02d}", email=f"peserta{i:02d}@contoh.go.id",
                 nip=f"199001012010011{i:03d}"[:18], instansi="Instansi Anda",
                 jabatan="Staf", role="peserta")
        u.set_password("peserta123")
        db.session.add(u)
        peserta_uji.append(u)
    db.session.flush()
    for u in peserta_uji:
        p = Pendaftaran(user_id=u.id, kegiatan_id=diklat.id)
        if u in (budi, siti):
            p.tandai_hadir()
        db.session.add(p)
    db.session.add(Pendaftaran(user_id=budi.id, kegiatan_id=webinar.id))
    db.session.add(Pendaftaran(user_id=budi.id, kegiatan_id=rapat.id))
    db.session.commit()

    # Contoh sertifikat sudah terbit: nomor + kode verifikasi (QR dibuat saat PDF dirender).
    # PDF tidak dibuat di sini karena seed berjalan di luar request context.
    from .sertifikat import terbitkan
    for pendaftaran in Pendaftaran.query.filter_by(kegiatan_id=diklat.id, hadir=True).all():
        terbitkan(pendaftaran)
    db.session.commit()


def muat_desain_bawaan() -> int:
    """Pasang semua desain bawaan (desain_bawaan/*.json) yang belum ada, dicocokkan dengan nama."""
    sumber = Path(__file__).parent / "desain_bawaan"
    folder = Path(current_app.instance_path) / "desain"
    folder.mkdir(parents=True, exist_ok=True)
    jumlah = 0
    for berkas in sorted(sumber.glob("*.json")):
        data = json.loads(berkas.read_text(encoding="utf-8"))
        if Template.query.filter_by(nama=data["nama"]).first():
            continue
        nama_png = f"tpl_{berkas.stem}_{int(time.time() * 1000)}.png"
        shutil.copy(berkas.with_suffix(".png"), folder / nama_png)
        db.session.add(Template(nama=data["nama"], orientasi=data["orientasi"],
                                design_json=json.dumps(data["design"]),
                                fields_json=json.dumps(data["fields"]),
                                background=nama_png, thumbnail=data.get("thumbnail")))
        jumlah += 1
    db.session.commit()
    return jumlah
