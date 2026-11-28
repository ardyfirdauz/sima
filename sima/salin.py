"""Salin data dari database aktif (biasanya SQLite lokal) ke PostgreSQL.

    python -m flask --app sima salin-ke-postgres "postgresql://user:pass@host/db?sslmode=require"

Menyalin seluruh tabel (urut sesuai relasi), menyetel ulang nomor urut id, dan memasukkan berkas
unggahan dari folder instance ke tabel `berkas` agar ikut permanen di hosting serverless.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click
from flask import current_app
from sqlalchemy import create_engine, func, inspect, select, text

from .models import db
from .penyimpanan import BATAS_UKURAN, FOLDER_PERMANEN, Berkas


def salin(url_tujuan: str, timpa: bool = False) -> None:
    from . import url_postgres

    uri, opsi = url_postgres(url_tujuan)
    opsi = {k: v for k, v in opsi.items() if k == "connect_args"}
    tujuan = create_engine(uri, **opsi)
    sumber = db.engine
    if sumber.dialect.name != "sqlite":
        raise click.ClickException("Database aktif bukan SQLite. Jalankan tanpa DATABASE_URL agar sumbernya SQLite lokal.")

    meta = db.metadata
    meta.create_all(tujuan)
    tabel_urut = [t for t in meta.sorted_tables if t.name in inspect(sumber).get_table_names() or t.name == "berkas"]

    with tujuan.begin() as tj:
        terisi = [t.name for t in tabel_urut if t.name != "berkas" and tj.execute(select(func.count()).select_from(t)).scalar()]
        if terisi and not timpa:
            raise click.ClickException(f"Tabel tujuan sudah berisi data ({', '.join(terisi)}). Tambahkan --timpa untuk menimpa.")
        if timpa:
            for t in reversed(tabel_urut):
                tj.execute(t.delete())

        with sumber.connect() as sb:
            for t in tabel_urut:
                if t.name == "berkas":
                    continue
                kolom_sumber = {c["name"] for c in inspect(sumber).get_columns(t.name)}
                kolom = [c for c in t.columns if c.name in kolom_sumber]
                baris = [dict(r._mapping) for r in sb.execute(select(*kolom))]
                for i in range(0, len(baris), 500):
                    tj.execute(t.insert(), baris[i:i + 500])
                click.echo(f"  {t.name:<20} {len(baris):>6} baris")
                # Setel ulang sequence id agar data baru tidak bentrok.
                pk = list(t.primary_key.columns)
                if len(pk) == 1 and pk[0].autoincrement is not False and str(pk[0].type) == "INTEGER" and baris:
                    tj.execute(text(f"SELECT setval(pg_get_serial_sequence('\"{t.name}\"', '{pk[0].name}'), "
                                    f"(SELECT MAX(\"{pk[0].name}\") FROM \"{t.name}\"))"))

        inst = Path(current_app.instance_path)
        n = 0
        for folder in FOLDER_PERMANEN:
            akar = inst / folder
            if not akar.is_dir():
                continue
            for p in akar.rglob("*"):
                if p.is_file() and p.stat().st_size <= BATAS_UKURAN:
                    data = p.read_bytes()
                    jalur = p.relative_to(inst).as_posix()
                    tj.execute(Berkas.__table__.delete().where(Berkas.jalur == jalur))
                    tj.execute(Berkas.__table__.insert().values(jalur=jalur, isi=data, ukuran=len(data),
                                                                 diperbarui=datetime.now()))
                    n += 1
        click.echo(f"  {'berkas unggahan':<20} {n:>6} berkas")
    click.echo("Selesai. Data sudah disalin ke PostgreSQL.")
