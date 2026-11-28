/*
 * Desainer sertifikat ala Canva – Fabric.js 5
 * - Template siap pakai, teks, placeholder data otomatis, elemen vektor (SVG),
 *   bentuk, ikon, unggah gambar, latar warna/gradasi/gambar
 * - Undo/redo, zoom, garis bantu tengah, kunci, urutan lapisan, pintasan keyboard
 * - Simpan: PNG resolusi tinggi (elemen statis) + data teks dinamis & posisi QR,
 *   lalu server menyusun PDF per peserta dengan font TTF yang sama.
 */
(function () {
    'use strict';
    var C = window.SIMA, W = C.w, H = C.h;
    var PROPS = ['isQr', 'isIkon', 'idKomp', 'peran', 'selectable', 'evented', 'hasControls',
        'lockMovementX', 'lockMovementY', 'lockScalingX', 'lockScalingY', 'lockRotation'];
    var RE_PH = /\{[a-z_]+\}/;
    var HIJAU_TUA = '#1e293b', HIJAU = '#334155', HIJAU_TERANG = '#475569', EMAS = '#64748b';
    var NAVY = HIJAU_TUA, BIRU = HIJAU_TERANG;

    fabric.Object.prototype.set({
        transparentCorners: false, cornerColor: '#334155', cornerStrokeColor: '#fff', cornerStyle: 'circle',
        borderColor: '#334155', cornerSize: 11, padding: 4, originX: 'left', originY: 'top'
    });

    var canvas = new fabric.Canvas('kanvas', { preserveObjectStacking: true, backgroundColor: '#ffffff' });
    var zoom = 1, kotor = false, modePratinjau = false;

    // ================================================================ util
    function toast(pesan, jenis) {
        var el = $('<div class="alert alert-' + (jenis || 'success') + ' shadow position-fixed" style="right:20px;bottom:20px;z-index:2000;min-width:260px"></div>').text(pesan);
        $('body').append(el); setTimeout(function () { el.fadeOut(400, function () { el.remove(); }); }, 2600);
    }
    function adalahTeks(o) { return o && (o.type === 'textbox' || o.type === 'i-text' || o.type === 'text') && !o.isIkon; }
    function keHex(warna) {
        if (!warna || typeof warna !== 'string') return '#000000';
        if (/^#[0-9a-f]{6}$/i.test(warna)) return warna.toLowerCase();
        try { return '#' + new fabric.Color(warna).toHex().toLowerCase(); } catch (e) { return '#000000'; }
    }
    function ganti(teks) { Object.keys(C.contoh).forEach(function (k) { teks = teks.split(k).join(C.contoh[k]); }); return teks; }

    // ================================================================ font
    var daftarFont = [], janjiFont = {};
    var GAYA = { regular: ['normal', 'normal'], bold: ['bold', 'normal'], italic: ['normal', 'italic'], bolditalic: ['bold', 'italic'] };
    function muatFont(family) {
        if (janjiFont[family]) return janjiFont[family];
        var info = daftarFont.find(function (f) { return f.family === family; });
        if (!info) return Promise.resolve();
        janjiFont[family] = Promise.all(info.styles.map(function (g) {
            var ff = new FontFace(family, 'url("' + C.fontBase + encodeURIComponent(family) + '/' + g + '.ttf")',
                { weight: GAYA[g][0], style: GAYA[g][1] });
            return ff.load().then(function (x) { document.fonts.add(x); }).catch(function () {});
        })).then(function () {
            fabric.util.clearFabricFontCache(family);
            canvas.getObjects().forEach(function (o) { if (o.fontFamily === family && o.initDimensions) { o.initDimensions(); o.setCoords(); } });
            canvas.requestRenderAll();
        });
        return janjiFont[family];
    }
    function fontObjek(objs) {
        var fam = {};
        (function jalan(list) { (list || []).forEach(function (o) { if (o.fontFamily) fam[o.fontFamily] = 1; if (o.objects) jalan(o.objects); }); })(objs);
        return Promise.all(Object.keys(fam).map(muatFont));
    }
    function fontPertama(calon) {
        for (var i = 0; i < calon.length; i++) if (daftarFont.some(function (f) { return f.family === calon[i]; })) return calon[i];
        return 'Times New Roman';
    }

    // ================================================================ riwayat (undo/redo)
    var riw = { tumpuk: [], idx: -1, kunci: false };
    function snapshot() {
        if (riw.kunci || modePratinjau) return;
        var s = JSON.stringify(canvas.toJSON(PROPS));
        if (riw.tumpuk[riw.idx] === s) return;
        riw.tumpuk = riw.tumpuk.slice(0, riw.idx + 1);
        riw.tumpuk.push(s);
        if (riw.tumpuk.length > 60) riw.tumpuk.shift();
        riw.idx = riw.tumpuk.length - 1;
        tombolRiwayat();
    }
    var tRiw;
    function catat() { if (riw.kunci) return; kotor = true; clearTimeout(tRiw); tRiw = setTimeout(snapshot, 300); }
    function tombolRiwayat() { $('#btnUndo').prop('disabled', riw.idx <= 0); $('#btnRedo').prop('disabled', riw.idx >= riw.tumpuk.length - 1); }
    function muatJSON(data, cb) {
        riw.kunci = true;
        return fontObjek(data.objects).then(function () {
            return new Promise(function (res) {
                canvas.loadFromJSON(data, function () {
                    canvas.getObjects().forEach(function (o) { if (o.initDimensions) o.initDimensions(); o.setCoords(); });
                    canvas.renderAll(); riw.kunci = false; if (cb) cb(); res();
                });
            });
        });
    }
    function lompat(i) {
        if (i < 0 || i >= riw.tumpuk.length) return;
        setPratinjau(false);
        muatJSON(JSON.parse(riw.tumpuk[i]), function () { riw.idx = i; tombolRiwayat(); kotor = true; perbaruiProp(); });
    }
    canvas.on('object:modified', catat);
    canvas.on('object:added', catat);
    canvas.on('object:removed', catat);
    canvas.on('text:changed', catat);

    // ================================================================ zoom
    function terapZoom() {
        canvas.setZoom(zoom); canvas.setWidth(W * zoom); canvas.setHeight(H * zoom);
        $('#labelZoom').text(Math.round(zoom * 100) + '%');
    }
    function pasZoom() {
        var wadah = document.getElementById('wadahKanvas');
        var lebar = wadah.clientWidth - 40, tinggi = Math.max(window.innerHeight - 260, 360);
        zoom = Math.max(0.2, Math.min(lebar / W, tinggi / H, 1.5));
        terapZoom();
    }
    $('#btnZoomIn').on('click', function () { zoom = Math.min(zoom * 1.15, 3); terapZoom(); });
    $('#btnZoomOut').on('click', function () { zoom = Math.max(zoom / 1.15, 0.15); terapZoom(); });
    $('#btnZoomFit').on('click', pasZoom);
    $(window).on('resize', function () { clearTimeout(window._tz); window._tz = setTimeout(pasZoom, 150); });

    // ================================================================ garis bantu tengah
    var bantu = { v: false, h: false };
    canvas.on('object:moving', function (e) {
        var o = e.target, ambang = 8 / zoom, c = o.getCenterPoint();
        bantu.v = Math.abs(c.x - W / 2) < ambang; bantu.h = Math.abs(c.y - H / 2) < ambang;
        if (bantu.v) o.setPositionByOrigin(new fabric.Point(W / 2, c.y), 'center', 'center');
        if (bantu.h) o.setPositionByOrigin(new fabric.Point(o.getCenterPoint().x, H / 2), 'center', 'center');
    });
    canvas.on('mouse:up', function () { if (bantu.v || bantu.h) { bantu.v = bantu.h = false; canvas.requestRenderAll(); } });
    canvas.on('after:render', function () {
        if (!bantu.v && !bantu.h) return;
        var ctx = canvas.getContext();
        ctx.save(); ctx.strokeStyle = '#e74a3b'; ctx.setLineDash([5, 4]); ctx.lineWidth = 1;
        if (bantu.v) { ctx.beginPath(); ctx.moveTo(W * zoom / 2, 0); ctx.lineTo(W * zoom / 2, H * zoom); ctx.stroke(); }
        if (bantu.h) { ctx.beginPath(); ctx.moveTo(0, H * zoom / 2); ctx.lineTo(W * zoom, H * zoom / 2); ctx.stroke(); }
        ctx.restore();
    });

    // ================================================================ pembuat objek
    function tambah(o, tetapPosisi) {
        if (!tetapPosisi) o.set({ left: (W - o.getScaledWidth()) / 2, top: (H - o.getScaledHeight()) / 2 });
        canvas.add(o); o.setCoords(); canvas.setActiveObject(o); canvas.requestRenderAll();
        return o;
    }
    function teks(isi, opsi) {
        return new fabric.Textbox(isi, Object.assign({
            width: W * 0.7, fontSize: 24, fontFamily: 'Times New Roman', fill: NAVY, textAlign: 'center', lineHeight: 1.16
        }, opsi || {}));
    }
    // Teks rata tengah halaman pada ketinggian tertentu (y relatif 0–1)
    function teksTengah(isi, yRel, opsi) {
        var t = teks(isi, opsi);
        t.set({ left: (W - t.width) / 2, top: H * yRel });
        canvas.add(t); return t;
    }
    function buatQr(ukuran) {
        var s = ukuran || 100;
        var kotak = new fabric.Rect({ left: 0, top: 0, width: s, height: s, fill: '#ffffff', stroke: NAVY, strokeWidth: 2, strokeDashArray: [6, 4] });
        var label = new fabric.Text('QR\nverifikasi', { fontSize: s / 6.5, fontFamily: 'Arial', fill: NAVY, textAlign: 'center' });
        label.set({ left: (s - label.width) / 2, top: (s - label.height) / 2 });
        var g = new fabric.Group([kotak, label], { isQr: true, lockUniScaling: true });
        g.setControlsVisibility({ mt: false, mb: false, ml: false, mr: false });
        return g;
    }
    function muatSvg(nama) {
        return new Promise(function (res) {
            fabric.loadSVGFromURL(C.svgBase + nama + '.svg', function (objs, opt) {
                var g = fabric.util.groupSVGElements(objs, opt);
                g.set({ idKomp: nama });
                res({ g: g, w: opt.width, h: opt.height });
            });
        });
    }
    function tambahSvg(nama, opsi) {
        opsi = opsi || {};
        return muatSvg(nama).then(function (r) {
            var g = r.g;
            if (opsi.penuh) {
                g.set({ left: 0, top: 0, scaleX: W / r.w, scaleY: H / r.h });
            } else if (nama === 'gelombang') {
                g.scaleToWidth(W); g.set({ left: 0, top: H - g.getScaledHeight() });
            } else {
                g.scaleToWidth(opsi.lebar || Math.min(W, H) * 0.3);
            }
            if (opsi.set) g.set(opsi.set);
            if (opsi.diam) { canvas.add(g); g.setCoords(); return g; }
            return tambah(g, opsi.penuh || nama === 'gelombang' || opsi.tetap);
        });
    }
    function hapusLatar() { canvas.getObjects().filter(function (o) { return o.peran === 'latar'; }).forEach(function (o) { canvas.remove(o); }); }
    function latarGradasi(c1, c2) {
        hapusLatar();
        var r = new fabric.Rect({
            left: 0, top: 0, width: W, height: H, selectable: false, evented: false, peran: 'latar',
            fill: new fabric.Gradient({ type: 'linear', gradientUnits: 'pixels', coords: { x1: 0, y1: 0, x2: W, y2: H },
                colorStops: [{ offset: 0, color: c1 }, { offset: 1, color: c2 }] })
        });
        canvas.add(r); r.sendToBack(); canvas.requestRenderAll();
    }

    // ================================================================ template siap pakai
    function kosongkan(warna) { canvas.clear(); canvas.backgroundColor = warna || '#ffffff'; }

    function blokTtd(xRel, yRel, warna, font) {
        var lebar = W * 0.32, x = W * xRel;
        var o = { width: lebar, fontSize: 16, fill: warna, fontFamily: font, left: x };
        canvas.add(teks('{kota}, {tanggal_terbit}', Object.assign({}, o, { top: H * yRel })));
        canvas.add(teks('{jabatan_penandatangan},', Object.assign({}, o, { top: H * (yRel + 0.033), fontWeight: 'bold' })));
        canvas.add(teks('{penandatangan}', Object.assign({}, o, { top: H * (yRel + 0.135), fontWeight: 'bold', underline: true })));
        canvas.add(teks('{nip_penandatangan}', Object.assign({}, o, { top: H * (yRel + 0.165), fontSize: 14 })));
    }

    var PRESET = {
        umum: function () {
            // Tata Naskah Dinas Lampiran U – Bentuk dan Susunan Sertifikat.
            // Kop: logo berwarna (Lampiran C.4) + nama instansi kapital, huruf Figtree (Pasal 56 ayat 3).
            // Isi: Arial (Pasal 56 ayat 2 – naskah dinas khusus).
            kosongkan('#ffffff');
            var kop = fontPertama(['Figtree', 'Arial']);
            var isi = fontPertama(['Arial', 'Segoe UI', 'Calibri']);
            var garis = function (x, y, w, h, warna) {
                canvas.add(new fabric.Rect({ left: x, top: y, width: w, height: h, fill: warna, selectable: false, evented: false }));
            };
            canvas.add(new fabric.Rect({ left: 18, top: 18, width: W - 36, height: H - 36, fill: '', stroke: HIJAU_TUA, strokeWidth: 8, selectable: false, evented: false }));
            canvas.add(new fabric.Rect({ left: 32, top: 32, width: W - 64, height: H - 64, fill: '', stroke: EMAS, strokeWidth: 1.6, selectable: false, evented: false }));
            return new Promise(function (res) {
                if (!C.logoSrc) return res();
                fabric.Image.fromURL(C.logoSrc, function (img) {
                    img.scaleToHeight(70);
                    img.set({ left: (W - img.getScaledWidth()) / 2, top: 44 });
                    canvas.add(img);
                    res();
                });
            }).then(function () {
                // ---- Kepala ----
                teksTengah('{kementerian_kapital}', 0.153, { fontSize: 21, fontFamily: kop, fontWeight: 'bold', fill: HIJAU_TUA, width: W * 0.8 });
                teksTengah('{unit_kerja_kapital}', 0.19, { fontSize: 15, fontFamily: kop, fontWeight: 'bold', fill: HIJAU_TUA, width: W * 0.8 });
                teksTengah('{alamat}', 0.222, { fontSize: 10.5, fontFamily: kop, fill: '#333333', width: W * 0.8 });
                garis(80, H * 0.252, W - 160, 2, HIJAU_TUA);
                garis(80, H * 0.252 + 4, W - 160, 1, EMAS);
                teksTengah('SERTIFIKAT', 0.272, { fontSize: 40, fontFamily: isi, fontWeight: 'bold', charSpacing: 180, fill: HIJAU_TUA });
                teksTengah('NOMOR : {nomor}', 0.338, { fontSize: 15, fontFamily: isi, fill: '#111111', width: W * 0.8 });

                // ---- Batang tubuh ----
                var kiri = 147, label = 173, titik = 287, nilai = 300, lebarNilai = W - nilai - 147;
                canvas.add(teks('{jabatan_penandatangan}, menyatakan bahwa :', { left: kiri, top: H * 0.385, width: W - 2 * kiri, fontSize: 15, fontFamily: isi, fill: '#111111', textAlign: 'left' }));
                [['Nama', '{nama}', 0.425, true], ['NIP', '{nip_angka}', 0.462, false],
                 ['Jabatan', '{jabatan}', 0.494, false], ['Instansi', '{instansi}', 0.526, false]].forEach(function (b) {
                    canvas.add(teks(b[0], { left: label, top: H * b[2], width: 110, fontSize: 15, fontFamily: isi, fill: '#111111', textAlign: 'left' }));
                    canvas.add(teks(':', { left: titik, top: H * b[2], width: 10, fontSize: 15, fontFamily: isi, fill: '#111111', textAlign: 'left' }));
                    canvas.add(teks(b[1], { left: nilai, top: H * b[2] - (b[3] ? 2 : 0), width: lebarNilai, fontSize: b[3] ? 18 : 15,
                        fontFamily: isi, fontWeight: b[3] ? 'bold' : 'normal', fill: b[3] ? HIJAU_TUA : '#111111', textAlign: 'left' }));
                });
                canvas.add(teks('TELAH MENGIKUTI :', { left: kiri, top: H * 0.572, width: 400, fontSize: 15, fontFamily: isi, fontWeight: 'bold', fill: '#111111', textAlign: 'left' }));
                teksTengah('{kegiatan}', 0.61, { fontSize: 20, fontFamily: isi, fontWeight: 'bold', fill: HIJAU_TUA, width: W * 0.74 });
                teksTengah('yang diselenggarakan oleh {penyelenggara} pada {tanggal}{keterangan_jp}.', 0.666,
                    { fontSize: 14, fontFamily: isi, fill: '#111111', width: W * 0.74 });

                // ---- Kaki (kanan): tempat & tanggal; jabatan + koma; ttd; nama; NIP ----
                var fx = W * 0.6, fw = W * 0.32, o = { left: fx, width: fw, fontSize: 14, fontFamily: isi, fill: '#111111' };
                canvas.add(teks('{kota}, {tanggal_terbit}', Object.assign({}, o, { top: H * 0.735 })));
                canvas.add(teks('{jabatan_penandatangan},', Object.assign({}, o, { top: H * 0.762 })));
                canvas.add(teks('{penandatangan}', Object.assign({}, o, { top: H * 0.875, fontWeight: 'bold', underline: true })));
                canvas.add(teks('{nip_penandatangan}', Object.assign({}, o, { top: H * 0.902, fontSize: 13 })));

                // ---- Kaki (kiri bawah): pasfoto 3x4 (jika diperlukan) + QR verifikasi ----
                var pw = 113, ph = 151;   // 3 x 4 cm pada 96 dpi
                canvas.add(new fabric.Rect({ left: kiri, top: H - 62 - ph, width: pw, height: ph, fill: '', stroke: '#9CA3AF', strokeWidth: 1.2, strokeDashArray: [5, 4] }));
                canvas.add(teks('Pas foto\n3 x 4', { left: kiri, top: H - 62 - ph / 2 - 18, width: pw, fontSize: 11, fontFamily: isi, fill: '#9CA3AF' }));
                var q = buatQr(88); q.set({ left: kiri + pw + 24, top: H - 62 - 88 - 14 }); canvas.add(q);
                canvas.add(teks('Pindai untuk verifikasi', { left: kiri + pw + 4, top: H - 70, width: 128, fontSize: 8, fontFamily: isi, fill: '#6B7280' }));
                return true;
            });
        },
        klasik: function () {
            kosongkan('#fffdf5');
            var serif = fontPertama(['Book Antiqua', 'Palatino Linotype', 'Georgia', 'Times New Roman']);
            return tambahSvg('bingkai-klasik', { penuh: true, diam: true }).then(function () {
                teksTengah('SERTIFIKAT', 0.11, { fontSize: 62, fontWeight: 'bold', charSpacing: 450 });
                return tambahSvg('pembatas', { lebar: 340, diam: true, set: { left: (W - 340) / 2, top: H * 0.225 } });
            }).then(function () {
                teksTengah('Nomor: {nomor}', 0.26, { fontSize: 15, fill: '#444444' });
                teksTengah('diberikan kepada:', 0.32, { fontSize: 20, fontStyle: 'italic', fill: '#333333' });
                teksTengah('{nama}', 0.37, { fontSize: 44, fontFamily: serif, fontWeight: 'bold', fill: NAVY, width: W * 0.8 });
                teksTengah('{nip}', 0.475, { fontSize: 15, fill: '#444444' });
                teksTengah('{instansi}', 0.505, { fontSize: 15, fill: '#444444' });
                teksTengah('atas partisipasinya sebagai peserta {kategori}', 0.57, { fontSize: 18, fill: '#333333' });
                teksTengah('{kegiatan}', 0.615, { fontSize: 26, fontWeight: 'bold', width: W * 0.75 });
                teksTengah('yang dilaksanakan pada {tanggal} di {tempat} dengan jumlah {jp} Jam Pelajaran (JP).', 0.685, { fontSize: 16, fill: '#333333', width: W * 0.7 });
                blokTtd(0.6, 0.748, NAVY, 'Times New Roman');
                var q = buatQr(96); q.set({ left: W * 0.09, top: H * 0.765 }); canvas.add(q);
                return tambahSvg('medali', { lebar: 92, diam: true, set: { left: W * 0.2, top: H * 0.74 } });
            });
        },
        modern: function () {
            kosongkan('#ffffff');
            var sans = fontPertama(['Century Gothic', 'Segoe UI', 'Arial']);
            return tambahSvg('sudut-geometris', { penuh: true, diam: true }).then(function () {
                teksTengah('SERTIFIKAT', 0.12, { fontSize: 58, fontFamily: sans, fontWeight: 'bold', fill: NAVY, charSpacing: 300 });
                teksTengah('P E N G H A R G A A N', 0.225, { fontSize: 16, fontFamily: sans, fill: BIRU });
                teksTengah('No. {nomor}', 0.27, { fontSize: 13, fontFamily: sans, fill: '#6b7280' });
                teksTengah('Diberikan kepada', 0.34, { fontSize: 18, fontFamily: sans, fill: '#374151' });
                teksTengah('{nama}', 0.385, { fontSize: 44, fontFamily: sans, fontWeight: 'bold', fill: BIRU, width: W * 0.8 });
                var garis = new fabric.Line([W * 0.3, H * 0.475, W * 0.7, H * 0.475], { stroke: EMAS, strokeWidth: 3 }); canvas.add(garis);
                teksTengah('{instansi}', 0.49, { fontSize: 15, fontFamily: sans, fill: '#4b5563' });
                teksTengah('telah mengikuti {kategori}', 0.56, { fontSize: 17, fontFamily: sans, fill: '#374151' });
                teksTengah('{kegiatan}', 0.6, { fontSize: 24, fontFamily: sans, fontWeight: 'bold', fill: NAVY, width: W * 0.72 });
                teksTengah('{tanggal} · {tempat} · {jp} JP', 0.69, { fontSize: 15, fontFamily: sans, fill: '#4b5563' });
                blokTtd(0.58, 0.75, NAVY, sans);
                var q = buatQr(92); q.set({ left: W * 0.14, top: H * 0.76 }); canvas.add(q);
                return tambahSvg('perisai', { lebar: 70, diam: true, set: { left: W * 0.26, top: H * 0.765 } });
            });
        },
        elegan: function () {
            kosongkan('#ffffff');
            latarGradasi('#f6fbf7', '#dcefe2');
            var naskah = fontPertama(['Edwardian Script ITC', 'Vivaldi', 'Monotype Corsiva', 'Times New Roman']);
            var serif = fontPertama(['Book Antiqua', 'Palatino Linotype', 'Georgia', 'Times New Roman']);
            var hijau = '#32373f';
            return tambahSvg('bingkai-emas', { penuh: true, diam: true }).then(function () {
                return tambahSvg('daun-laurel', { lebar: 110, diam: true, set: { left: (W - 110) / 2, top: H * 0.06 } });
            }).then(function () {
                teksTengah('Sertifikat', 0.2, { fontSize: 66, fontFamily: naskah, fill: hijau });
                teksTengah('NOMOR {nomor}', 0.31, { fontSize: 13, fontFamily: serif, fill: '#555555', charSpacing: 150 });
                teksTengah('Dengan bangga diberikan kepada', 0.36, { fontSize: 18, fontFamily: serif, fontStyle: 'italic', fill: '#333333' });
                teksTengah('{nama}', 0.4, { fontSize: 46, fontFamily: serif, fontWeight: 'bold', fill: hijau, width: W * 0.8 });
                teksTengah('{nip} · {instansi}', 0.495, { fontSize: 14, fontFamily: serif, fill: '#555555' });
                teksTengah('atas keikutsertaannya dalam {kategori}', 0.555, { fontSize: 17, fontFamily: serif, fill: '#333333' });
                teksTengah('{kegiatan}', 0.6, { fontSize: 25, fontFamily: serif, fontWeight: 'bold', fill: '#1f2937', width: W * 0.74 });
                teksTengah('{tanggal} · {jp} Jam Pelajaran', 0.685, { fontSize: 16, fontFamily: serif, fill: '#333333' });
                blokTtd(0.6, 0.75, hijau, serif);
                var q = buatQr(92); q.set({ left: W * 0.1, top: H * 0.76 }); canvas.add(q);
            });
        },
        ceria: function () {
            kosongkan('#ffffff');
            var sans = fontPertama(['Segoe UI', 'Calibri', 'Arial']);
            return tambahSvg('gelombang', { diam: true }).then(function () {
                return tambahSvg('pita', { lebar: 520, diam: true, set: { left: (W - 520) / 2, top: H * 0.07 } });
            }).then(function (pita) {
                teksTengah('SERTIFIKAT', 0.098, { fontSize: 40, fontFamily: sans, fontWeight: 'bold', fill: '#ffffff', charSpacing: 350, width: 480 });
                teksTengah('Nomor: {nomor}', 0.245, { fontSize: 14, fontFamily: sans, fill: '#6b7280' });
                teksTengah('diberikan kepada', 0.3, { fontSize: 18, fontFamily: sans, fill: '#374151' });
                teksTengah('{nama}', 0.345, { fontSize: 42, fontFamily: sans, fontWeight: 'bold', fill: NAVY, width: W * 0.8 });
                teksTengah('{instansi}', 0.455, { fontSize: 15, fontFamily: sans, fill: '#4b5563' });
                teksTengah('sebagai peserta {kategori}', 0.51, { fontSize: 17, fontFamily: sans, fill: '#374151' });
                teksTengah('{kegiatan}', 0.555, { fontSize: 24, fontFamily: sans, fontWeight: 'bold', fill: BIRU, width: W * 0.72 });
                teksTengah('{tanggal} · {tempat} · {jp} JP', 0.64, { fontSize: 15, fontFamily: sans, fill: '#4b5563' });
                blokTtd(0.6, 0.665, NAVY, sans);
                var q = buatQr(86); q.set({ left: W * 0.1, top: H * 0.665 }); canvas.add(q);
                return tambahSvg('bintang', { lebar: 46, diam: true, set: { left: W * 0.2, top: H * 0.69 } });
            });
        }
    };
    function terapkanPreset(nama, tanya) {
        var tanyaJanji = (tanya && canvas.getObjects().length)
            ? (window.simaKonfirmasi
                ? simaKonfirmasi('Ganti desain saat ini dengan template "' + nama + '"?')
                : Promise.resolve(confirm('Ganti desain saat ini dengan template "' + nama + '"?')))
            : Promise.resolve(true);
        return tanyaJanji.then(function (oke) {
            if (!oke) return;
            setPratinjau(false);
            riw.kunci = true;
            var fam = ['Figtree', 'Arial', 'Times New Roman', 'Edwardian Script ITC', 'Monotype Corsiva', 'Segoe Script', 'Vivaldi',
                'Century Gothic', 'Segoe UI', 'Calibri', 'Arial', 'Book Antiqua', 'Palatino Linotype', 'Georgia'];
            return Promise.all(fam.map(muatFont)).then(function () { return PRESET[nama](); }).then(function () {
                canvas.discardActiveObject(); canvas.renderAll(); riw.kunci = false; snapshot(); kotor = true;
            });
        });
    }

    // ================================================================ panel kiri
    $('.tab-ikon button').on('click', function () {
        $('.tab-ikon button').removeClass('active'); $(this).addClass('active');
        $('[data-isi]').attr('hidden', true); $('[data-isi="' + $(this).data('tab') + '"]').removeAttr('hidden');
    });
    $('.preset').on('click', function () { terapkanPreset($(this).data('preset'), true); });
    $('#btnKosongkan').on('click', function () {
        var tanya = window.simaKonfirmasi
            ? simaKonfirmasi('Kosongkan kanvas?')
            : Promise.resolve(confirm('Kosongkan kanvas?'));
        tanya.then(function (oke) {
            if (oke) { kosongkan('#ffffff'); canvas.renderAll(); snapshot(); }
        });
    });

    $('.tambah-teks').on('click', function () {
        var g = $(this).data('gaya');
        var o = g === 'judul' ? { fontSize: 48, fontWeight: 'bold' } : g === 'subjudul' ? { fontSize: 26, fontWeight: 'bold' } : { fontSize: 18, fill: '#333333' };
        tambah(teks(g === 'judul' ? 'Judul' : g === 'subjudul' ? 'Subjudul' : 'Ketik teks di sini', o));
    });
    $('.chip-ph').on('click', function () {
        var ph = $(this).data('ph'), o = canvas.getActiveObject();
        if (adalahTeks(o) && o.isEditing) {
            o.insertChars(ph, null, o.selectionStart, o.selectionEnd);
            o.selectionStart = o.selectionEnd = o.selectionStart + ph.length;
            canvas.requestRenderAll(); catat(); return;
        }
        var besar = ph === '{nama}';
        tambah(teks(ph, { fontSize: besar ? 44 : 20, fontWeight: besar ? 'bold' : 'normal' }));
    });

    $('[data-svg]').on('click', function () { tambahSvg($(this).data('svg'), { penuh: !!$(this).data('penuh') }); });
    $('[data-bentuk]').on('click', function () {
        var b = $(this).data('bentuk'), o;
        if (b === 'persegi') o = new fabric.Rect({ width: 220, height: 140, fill: BIRU });
        else if (b === 'bulat') o = new fabric.Rect({ width: 220, height: 140, rx: 24, ry: 24, fill: EMAS });
        else if (b === 'lingkaran') o = new fabric.Circle({ radius: 80, fill: NAVY });
        else if (b === 'segitiga') o = new fabric.Triangle({ width: 160, height: 140, fill: EMAS });
        else if (b === 'garis') o = new fabric.Line([0, 0, 400, 0], { stroke: NAVY, strokeWidth: 3 });
        else if (b === 'qr') {
            if (canvas.getObjects().some(function (x) { return x.isQr; })) { toast('QR verifikasi sudah ada di kanvas.', 'info'); return; }
            o = buatQr(100);
        }
        tambah(o);
    });
    var IKON = { award: '', medal: '', trophy: '', star: '', 'graduation-cap': '', certificate: '',
        crown: '', gem: '', landmark: '', book: '', handshake: '', lightbulb: '' };
    $('[data-ikon]').on('click', function () {
        var ch = IKON[$(this).data('ikon')];
        document.fonts.load('900 64px "Font Awesome 5 Free"').then(function () {
            tambah(new fabric.Text(ch, { fontFamily: '"Font Awesome 5 Free"', fontWeight: 900, fontSize: 90, fill: EMAS, isIkon: true }));
        });
    });

    function bacaGambar(file, maks) {
        return new Promise(function (res, rej) {
            if (!/^image\/(png|jpeg|webp)$/.test(file.type)) return rej('Format harus PNG, JPG, atau WEBP.');
            if (file.size > 8 * 1024 * 1024) return rej('Ukuran gambar maksimal 8 MB.');
            var fr = new FileReader();
            fr.onload = function () {
                var img = new Image();
                img.onload = function () {
                    var s = Math.min(1, (maks || 1600) / Math.max(img.width, img.height));
                    var cv = document.createElement('canvas');
                    cv.width = Math.round(img.width * s); cv.height = Math.round(img.height * s);
                    cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
                    res(cv.toDataURL(file.type === 'image/jpeg' ? 'image/jpeg' : 'image/png', 0.92));
                };
                img.onerror = function () { rej('Gambar tidak dapat dibaca.'); };
                img.src = fr.result;
            };
            fr.readAsDataURL(file);
        });
    }
    function tambahGambar(url) {
        fabric.Image.fromURL(url, function (img) {
            var maks = Math.min(W, H) * 0.35;
            if (img.width > maks || img.height > maks) img.scale(maks / Math.max(img.width, img.height));
            tambah(img);
        });
    }
    $('#fileGambar').on('change', function () {
        Array.prototype.forEach.call(this.files, function (f) {
            bacaGambar(f).then(function (url) {
                tambahGambar(url);
                var b = $('<button class="elemen" title="Tambah lagi"><img alt=""></button>');
                b.find('img').attr('src', url); b.on('click', function () { tambahGambar(url); });
                $('#galeriUnggah').append(b);
            }).catch(function (e) { toast(e, 'danger'); });
        });
        this.value = '';
    });

    ['#ffffff', '#fffdf5', '#f5f9f5', '#f0f7f2', '#f1f5f9', '#f6f1e0', '#1e293b', '#475569', '#111827'].forEach(function (w) {
        $('<button></button>').css('background', w).attr('title', w).on('click', function () { hapusLatar(); canvas.backgroundColor = w; canvas.requestRenderAll(); catat(); }).appendTo('#swatchLatar');
    });
    [['#fdfbfb', '#ebedee'], ['#fffdf5', '#f3e7c4'], ['#f6fbf7', '#dcefe2'], ['#e8f5ec', '#d4d8df'], ['#fff7ed', '#fed7aa'], ['#1e293b', '#475569']].forEach(function (p) {
        $('<button></button>').css('background', 'linear-gradient(135deg,' + p[0] + ',' + p[1] + ')').on('click', function () { latarGradasi(p[0], p[1]); catat(); }).appendTo('#swatchGradasi');
    });
    $('#warnaLatar').on('input', function () { hapusLatar(); canvas.backgroundColor = this.value; canvas.requestRenderAll(); catat(); });
    $('#fileLatar').on('change', function () {
        var f = this.files[0]; this.value = '';
        if (!f) return;
        bacaGambar(f, 2600).then(function (url) {
            fabric.Image.fromURL(url, function (img) {
                hapusLatar();
                var s = Math.max(W / img.width, H / img.height);
                img.set({ left: (W - img.width * s) / 2, top: (H - img.height * s) / 2, scaleX: s, scaleY: s, selectable: false, evented: false, peran: 'latar' });
                canvas.add(img); img.sendToBack(); canvas.requestRenderAll();
            });
        }).catch(function (e) { toast(e, 'danger'); });
    });
    $('#btnHapusLatar').on('click', function () { hapusLatar(); canvas.requestRenderAll(); });

    // ================================================================ aksi objek
    function aksi(nama) {
        var o = canvas.getActiveObject();
        if (!o) return;
        if (nama === 'hapus') {
            (o.type === 'activeSelection' ? o.getObjects() : [o]).forEach(function (x) { canvas.remove(x); });
            canvas.discardActiveObject();
        } else if (nama === 'duplikat') {
            o.clone(function (k) {
                canvas.discardActiveObject();
                k.set({ left: o.left + 20, top: o.top + 20, evented: true });
                if (k.type === 'activeSelection') { k.canvas = canvas; k.forEachObject(function (x) { canvas.add(x); }); k.setCoords(); }
                else canvas.add(k);
                canvas.setActiveObject(k);
            }, PROPS);
        } else if (nama === 'depan') { o.bringForward(); catat(); }
        else if (nama === 'belakang') { o.sendBackwards(); catat(); }
        else if (nama === 'tengahH') { o.setPositionByOrigin(new fabric.Point(W / 2, o.getCenterPoint().y), 'center', 'center'); o.setCoords(); catat(); }
        else if (nama === 'tengahV') { o.setPositionByOrigin(new fabric.Point(o.getCenterPoint().x, H / 2), 'center', 'center'); o.setCoords(); catat(); }
        else if (nama === 'kunci') {
            var k = !o.lockMovementX;
            o.set({ lockMovementX: k, lockMovementY: k, lockScalingX: k, lockScalingY: k, lockRotation: k, hasControls: !k });
            toast(k ? 'Elemen dikunci.' : 'Kunci dibuka.', 'info'); catat();
        }
        canvas.requestRenderAll(); perbaruiProp();
    }
    $('[data-aksi]').on('click', function () { aksi($(this).data('aksi')); });

    $(document).on('keydown', function (e) {
        var tag = (document.activeElement || {}).tagName;
        var o = canvas.getActiveObject();
        if (['INPUT', 'TEXTAREA', 'SELECT'].indexOf(tag) >= 0 || (o && o.isEditing)) return;
        var ctrl = e.ctrlKey || e.metaKey;
        if (ctrl && e.key.toLowerCase() === 'z') { e.preventDefault(); lompat(riw.idx - 1); }
        else if (ctrl && e.key.toLowerCase() === 'y') { e.preventDefault(); lompat(riw.idx + 1); }
        else if (ctrl && e.key.toLowerCase() === 'd') { e.preventDefault(); aksi('duplikat'); }
        else if (ctrl && e.key.toLowerCase() === 's') { e.preventDefault(); simpan(); }
        else if (o && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); aksi('hapus'); }
        else if (o && e.key.indexOf('Arrow') === 0 && !o.lockMovementX) {
            e.preventDefault();
            var d = e.shiftKey ? 10 : 1;
            if (e.key === 'ArrowLeft') o.left -= d; if (e.key === 'ArrowRight') o.left += d;
            if (e.key === 'ArrowUp') o.top -= d; if (e.key === 'ArrowDown') o.top += d;
            o.setCoords(); canvas.requestRenderAll(); catat(); perbaruiProp();
        }
    });
    $('#btnUndo').on('click', function () { lompat(riw.idx - 1); });
    $('#btnRedo').on('click', function () { lompat(riw.idx + 1); });

    // ================================================================ panel properti
    function target() {
        var o = canvas.getActiveObject();
        if (!o) return [];
        return o.type === 'activeSelection' ? o.getObjects() : [o];
    }
    function warnaiGrup(g, warna) {
        g.getObjects().forEach(function (c) {
            var putih = function (v) { return /^(#fff|#ffffff|white|rgb\(255,\s*255,\s*255\))$/i.test(String(v)); };
            if (typeof c.fill === 'string' && c.fill && c.fill !== 'none' && !putih(c.fill)) c.set('fill', warna);
            if (typeof c.stroke === 'string' && c.stroke && c.stroke !== 'none' && !putih(c.stroke)) c.set('stroke', warna);
            if (c.type === 'group') warnaiGrup(c, warna);
        });
        g.dirty = true;
    }
    function terapkan(prop, nilai) {
        target().forEach(function (t) {
            if (prop === 'fill' && t.type === 'group' && !t.isQr) warnaiGrup(t, nilai);
            else if (prop === 'stroke' && t.type === 'group') warnaiGrup(t, nilai);
            else t.set(prop, nilai);
            if (t.initDimensions && ['fontSize', 'fontFamily', 'fontWeight', 'fontStyle', 'charSpacing', 'lineHeight'].indexOf(prop) >= 0) t.initDimensions();
            t.setCoords();
        });
        canvas.requestRenderAll(); catat();
    }
    function perbaruiProp() {
        var o = canvas.getActiveObject();
        $('#propKosong').attr('hidden', !!o); $('#propIsi').attr('hidden', !o);
        if (!o) { $('#labelObjek').text('Pilih elemen pada kanvas'); return; }
        var tunggal = o.type !== 'activeSelection';
        var nama = o.isQr ? 'QR verifikasi' : o.isIkon ? 'Ikon' : adalahTeks(o) ? 'Teks' : o.idKomp ? 'Elemen: ' + o.idKomp :
            o.type === 'image' ? 'Gambar' : o.type === 'activeSelection' ? o.getObjects().length + ' elemen' : 'Bentuk';
        $('#labelObjek').text(nama + (o.lockMovementX ? ' (terkunci)' : ''));
        var isTeks = tunggal && adalahTeks(o);
        $('#grpTeks').attr('hidden', !isTeks);
        $('#infoDinamis').attr('hidden', !(isTeks && RE_PH.test(o._asli || o.text)));
        $('#grpIsi').attr('hidden', isTeks || o.type === 'image' || o.isQr);
        var adaGaris = tunggal && (o.type === 'line' || (o.strokeWidth > 0 && o.type !== 'group'));
        $('#grpGaris').attr('hidden', o.type === 'image');
        $('#grpTebal').attr('hidden', !(tunggal && ['rect', 'circle', 'triangle', 'line'].indexOf(o.type) >= 0));
        if (isTeks) {
            $('#pFont').val(o.fontFamily); $('#pUkuran').val(Math.round(o.fontSize * (o.scaleY || 1)));
            $('#pWarnaTeks').val(keHex(o.fill));
            $('[data-gaya="bold"]').toggleClass('active', o.fontWeight === 'bold' || o.fontWeight >= 700);
            $('[data-gaya="italic"]').toggleClass('active', o.fontStyle === 'italic');
            $('[data-gaya="underline"]').toggleClass('active', !!o.underline);
            $('[data-rata]').each(function () { $(this).toggleClass('active', $(this).data('rata') === o.textAlign); });
            $('#pSpasi').val(o.charSpacing || 0); $('#vSpasi').text(o.charSpacing || 0);
            $('#pBaris').val(o.lineHeight); $('#vBaris').text(o.lineHeight);
        } else if (tunggal) {
            var isi = o.type === 'group' ? (o.getObjects().map(function (c) { return c.fill; }).find(function (f) { return typeof f === 'string' && f !== 'none' && !/^#fff(fff)?$/i.test(f); }) || '#000000') : o.fill;
            $('#pIsi').val(keHex(typeof isi === 'string' ? isi : '#000000'));
            $('#pGaris').val(keHex(o.stroke || '#000000'));
            $('#pTebal').val(o.strokeWidth || 0);
        }
        $('#pOpacity').val(o.opacity);
        $('#pX').val(Math.round(o.left)); $('#pY').val(Math.round(o.top));
        $('[data-aksi="kunci"] i').attr('class', o.lockMovementX ? 'fas fa-lock-open' : 'fas fa-lock');
    }
    canvas.on('selection:created', perbaruiProp);
    canvas.on('selection:updated', perbaruiProp);
    canvas.on('selection:cleared', perbaruiProp);
    canvas.on('object:modified', perbaruiProp);
    canvas.on('text:editing:entered', function () { setPratinjau(false); });

    $('#pFont').on('change', function () { var f = this.value; muatFont(f).then(function () { terapkan('fontFamily', f); }); });
    $('#pUkuran').on('input', function () {
        var v = parseFloat(this.value); if (!(v > 0)) return;
        target().forEach(function (t) { if (t.scaleY && t.scaleY !== 1) { t.set({ scaleX: 1, scaleY: 1 }); } });
        terapkan('fontSize', v);
    });
    $('#pWarnaTeks').on('input', function () { terapkan('fill', this.value); });
    $('[data-gaya]').on('click', function () {
        var o = canvas.getActiveObject(); if (!adalahTeks(o)) return;
        var g = $(this).data('gaya');
        if (g === 'bold') terapkan('fontWeight', (o.fontWeight === 'bold' || o.fontWeight >= 700) ? 'normal' : 'bold');
        if (g === 'italic') terapkan('fontStyle', o.fontStyle === 'italic' ? 'normal' : 'italic');
        if (g === 'underline') terapkan('underline', !o.underline);
        perbaruiProp();
    });
    $('[data-rata]').on('click', function () { terapkan('textAlign', $(this).data('rata')); perbaruiProp(); });
    $('#pSpasi').on('input', function () { $('#vSpasi').text(this.value); terapkan('charSpacing', parseInt(this.value, 10)); });
    $('#pBaris').on('input', function () { $('#vBaris').text(this.value); terapkan('lineHeight', parseFloat(this.value)); });
    $('#pIsi').on('input', function () { terapkan('fill', this.value); });
    $('#pGaris').on('input', function () { terapkan('stroke', this.value); });
    $('#pTebal').on('input', function () { terapkan('strokeWidth', parseInt(this.value, 10)); });
    $('#pOpacity').on('input', function () { terapkan('opacity', parseFloat(this.value)); });
    $('#pX, #pY').on('change', function () { terapkan(this.id === 'pX' ? 'left' : 'top', parseFloat(this.value) || 0); });

    // ================================================================ pratinjau data contoh
    function setPratinjau(aktif) {
        if (aktif === modePratinjau) return;
        canvas.getObjects().forEach(function (o) {
            if (!adalahTeks(o)) return;
            if (aktif && RE_PH.test(o.text)) { o._asli = o.text; o.set('text', ganti(o.text)); }
            else if (!aktif && o._asli !== undefined) { o.set('text', o._asli); delete o._asli; }
            if (o.initDimensions) o.initDimensions();
        });
        modePratinjau = aktif;
        $('#btnPratinjau').toggleClass('active btn-info', aktif).toggleClass('btn-outline-info', !aktif);
        canvas.requestRenderAll();
    }
    $('#btnPratinjau').on('click', function () { setPratinjau(!modePratinjau); });

    // ================================================================ simpan
    function simpan() {
        setPratinjau(false);
        canvas.discardActiveObject(); canvas.renderAll();
        var texts = [], qr = [], sembunyi = [], miring = false;
        canvas.getObjects().forEach(function (o) {
            if (o.isQr) {
                var b = o.getBoundingRect(true, true);
                qr.push({ left: b.left, top: b.top, size: Math.min(b.width, b.height) });
                sembunyi.push(o);
            } else if (adalahTeks(o) && RE_PH.test(o.text)) {
                if (o.angle) miring = true;
                var tl = o.aCoords.tl;
                texts.push({
                    text: o.text, left: tl.x, top: tl.y, width: o.width * o.scaleX, fontSize: o.fontSize * o.scaleY,
                    lineHeight: o.lineHeight, charSpacing: o.charSpacing || 0, fontFamily: o.fontFamily,
                    fontWeight: o.fontWeight, fontStyle: o.fontStyle, textAlign: o.textAlign,
                    fill: keHex(o.fill), underline: !!o.underline, opacity: o.opacity
                });
                sembunyi.push(o);
            }
        });
        var pesan = 'Desain belum memuat {nama}. Sertifikat tidak akan menampilkan nama peserta. Tetap simpan?';
        var janji = texts.some(function (t) { return t.text.indexOf('{nama}') >= 0; })
            ? Promise.resolve(true)
            : (window.simaKonfirmasi ? simaKonfirmasi(pesan) : Promise.resolve(confirm(pesan)));
        return janji.then(function (oke) {
        if (!oke) return;

        setPratinjau(true); canvas.renderAll();
        var thumb = canvas.toDataURL({ format: 'jpeg', quality: 0.8, multiplier: 420 / (W * zoom) });
        setPratinjau(false);
        sembunyi.forEach(function (o) { o.visible = false; });
        canvas.renderAll();
        var latar = canvas.toDataURL({ format: 'png', multiplier: 2.5 / zoom });   // ±2800 px, kualitas cetak
        sembunyi.forEach(function (o) { o.visible = true; });
        canvas.renderAll();

        var tombol = $('#btnSimpan').prop('disabled', true).html('<i class="fas fa-spinner fa-spin"></i> Menyimpan…');
        fetch(C.simpanUrl, {
            method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': C.csrf },
            body: JSON.stringify({ nama: $('#namaDesain').val(), orientasi: C.orientasi, design: canvas.toJSON(PROPS),
                fields: { texts: texts, qr: qr }, background: latar, thumbnail: thumb })
        }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
          .then(function () { kotor = false; toast('Desain disimpan. Sertifikat baru memakai desain ini.' + (miring ? ' (Teks dinamis yang diputar dicetak tegak.)' : '')); })
          .catch(function (e) { toast('Gagal menyimpan: ' + e.message, 'danger'); })
          .finally(function () { tombol.prop('disabled', false).html('<i class="fas fa-save"></i> Simpan'); });
        });
    }
    $('#btnSimpan').on('click', simpan);
    window.addEventListener('beforeunload', function (e) { if (kotor) { e.preventDefault(); e.returnValue = ''; } });

    // ================================================================ mulai
    $('body').addClass('sidebar-toggled'); $('.sidebar').addClass('toggled');
    fetch(C.fontsUrl).then(function (r) { return r.json(); }).then(function (f) {
        daftarFont = f;
        $('#pFont').html(f.map(function (x) { return '<option>' + $('<div>').text(x.family).html() + '</option>'; }).join(''));
        return muatFont('Times New Roman');
    }).then(function () {
        return fetch(C.dataUrl).then(function (r) { return r.json(); });
    }).then(function (d) {
        pasZoom();
        if (d.design && d.design.objects && d.design.objects.length) {
            return muatJSON(d.design, function () { snapshot(); kotor = false; });
        }
        return terapkanPreset('umum', false).then(function () { kotor = true; toast('Template "Instansi Anda" dimuat sebagai awal. Klik Simpan bila sudah sesuai.', 'info'); });
    }).catch(function (e) { toast('Gagal memuat desainer: ' + e.message, 'danger'); });
})();
