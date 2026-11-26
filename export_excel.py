"""Export data SI-APIK ke file Excel (.xlsx) dengan filter bulan & tahun."""
from datetime import datetime, date, timedelta, timezone
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BULAN_ID = [
    '', 'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
]

# Firestore menyimpan SERVER_TIMESTAMP dalam UTC. Sekolah di WIB (UTC+7),
# jadi data yang masuk dini hari tanggal 1 tidak boleh masuk ke bulan sebelumnya.
WIB = timezone(timedelta(hours=7))

HEADER_FILL = PatternFill('solid', start_color='4F5BD5')
HEADER_FONT = Font(bold=True, color='FFFFFF')
THIN = Side(style='thin', color='D1D5DB')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


# ---------------------------------------------------------------------------
# Helper tanggal & filter
# ---------------------------------------------------------------------------

def ke_tanggal(val):
    """Ubah nilai tanggal Firestore (date / datetime / string ISO) jadi date. None bila tak ada."""
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is not None:
            val = val.astimezone(WIB)
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        try:
            return datetime.strptime(val[:10], '%Y-%m-%d').date()
        except ValueError:
            return None
    return None


def parse_bulan_tahun(args):
    """Baca ?bulan= & ?tahun= dari query string. 0 = semua. Default: bulan & tahun berjalan."""
    today = date.today()
    try:
        bulan = int(args.get('bulan', today.month))
    except (TypeError, ValueError):
        bulan = today.month
    try:
        tahun = int(args.get('tahun', today.year))
    except (TypeError, ValueError):
        tahun = today.year
    if bulan < 0 or bulan > 12:
        bulan = today.month
    return bulan, tahun


def filter_bulan_tahun(rows, ambil_tanggal, bulan, tahun):
    """Saring rows berdasarkan bulan & tahun. bulan/tahun = 0 berarti tidak difilter."""
    if not bulan and not tahun:
        return list(rows)
    hasil = []
    for r in rows:
        tgl = ambil_tanggal(r)
        if tgl is None:
            continue
        if tahun and tgl.year != tahun:
            continue
        if bulan and tgl.month != bulan:
            continue
        hasil.append(r)
    return hasil


def tahun_tersedia(rows, ambil_tanggal):
    """Daftar tahun unik dari data (terbaru duluan), selalu menyertakan tahun berjalan."""
    tahun = {date.today().year}
    for r in rows:
        tgl = ambil_tanggal(r)
        if tgl:
            tahun.add(tgl.year)
    return sorted(tahun, reverse=True)


def label_periode(bulan, tahun):
    if bulan and tahun:
        return f'{BULAN_ID[bulan]} {tahun}'
    if tahun:
        return f'Tahun {tahun}'
    if bulan:
        return f'Bulan {BULAN_ID[bulan]} (semua tahun)'
    return 'Semua periode'


def nama_file_periode(bulan, tahun):
    if bulan and tahun:
        return f'{tahun}-{bulan:02d}'
    if tahun:
        return f'{tahun}'
    if bulan:
        return f'bulan-{bulan:02d}'
    return 'semua'


# ---------------------------------------------------------------------------
# Getter tanggal per jenis data
# ---------------------------------------------------------------------------

def tgl_perasaan(r):
    return ke_tanggal(r.get('tanggal')) or ke_tanggal(r.get('created_at'))


def tgl_praktik(r):
    return ke_tanggal(r.get('created_at'))


def tgl_aduan(r):
    return ke_tanggal(r.get('tanggal_kejadian')) or ke_tanggal(r.get('created_at'))


# ---------------------------------------------------------------------------
# Pembuat workbook
# ---------------------------------------------------------------------------

def _set_text(cell, value):
    """Isi sel sebagai teks murni (data dari siswa bisa diawali '=' dan akan
    dibaca Excel sebagai rumus, jadi dipaksa jadi string)."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = 's'


def _buat_sheet(judul_sheet, judul, info, kolom, baris):
    """kolom: list (nama, lebar, tipe) dengan tipe 'text' | 'date' | 'wrap'.
    baris : list of list nilai, urutannya sama dengan kolom (tanpa kolom No)."""
    wb = Workbook()
    ws = wb.active
    ws.title = judul_sheet

    jumlah_kol = len(kolom) + 1  # +1 untuk kolom No

    ws.cell(row=1, column=1, value=judul).font = Font(bold=True, size=14)
    ws.cell(row=2, column=1, value=info).font = Font(italic=True, color='6B7280')
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=jumlah_kol)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=jumlah_kol)

    header_row = 4
    semua_kolom = [('No', 6, 'text')] + list(kolom)
    for idx, (nama, lebar, _tipe) in enumerate(semua_kolom, start=1):
        c = ws.cell(row=header_row, column=idx, value=nama)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = BORDER
        ws.column_dimensions[get_column_letter(idx)].width = lebar

    for no, data in enumerate(baris, start=1):
        r = header_row + no
        c = ws.cell(row=r, column=1, value=no)
        c.alignment = Alignment(horizontal='center', vertical='top')
        c.border = BORDER
        for idx, (val, (_n, _w, tipe)) in enumerate(zip(data, kolom), start=2):
            c = ws.cell(row=r, column=idx)
            if tipe == 'date' and val:
                c.value = val
                c.number_format = 'DD/MM/YYYY'
                c.alignment = Alignment(horizontal='center', vertical='top')
            else:
                _set_text(c, '' if val is None else val)
                c.alignment = Alignment(vertical='top', wrap_text=(tipe == 'wrap'))
            c.border = BORDER

    if not baris:
        ws.cell(row=header_row + 1, column=1, value='Tidak ada data pada periode ini.')
        ws.merge_cells(start_row=header_row + 1, start_column=1,
                       end_row=header_row + 1, end_column=jumlah_kol)
    else:
        ws.auto_filter.ref = f'A{header_row}:{get_column_letter(jumlah_kol)}{header_row + len(baris)}'

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    return wb


def _ke_bytes(wb):
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _info(bulan, tahun, kelas=None, jumlah=0):
    teks = f'Periode: {label_periode(bulan, tahun)}'
    if kelas is not None:
        teks += f' | Kelas: {"Semua" if kelas == "semua" else kelas}'
    teks += f' | Jumlah data: {jumlah}'
    return teks


def workbook_perasaan(rows, bulan, tahun, kelas='semua'):
    kolom = [('Tanggal', 14, 'date'), ('Kelas', 8, 'text'),
             ('Nama Siswa', 34, 'text'), ('Perasaan', 16, 'text')]
    baris = [[tgl_perasaan(r), r.get('kelas'), r.get('nama_siswa'), r.get('perasaan')] for r in rows]
    wb = _buat_sheet('Perasaan', 'Data Perasaan Siswa', _info(bulan, tahun, kelas, len(baris)), kolom, baris)
    return _ke_bytes(wb)


def workbook_praktik(rows, bulan, tahun, kelas='semua'):
    kolom = [('Tanggal', 14, 'date'), ('Kelas', 8, 'text'),
             ('Nama Siswa', 34, 'text'), ('Praktik Baik', 40, 'wrap')]
    baris = [[tgl_praktik(r), r.get('kelas'), r.get('nama_siswa'), r.get('praktik')] for r in rows]
    wb = _buat_sheet('Praktik Baik', 'Data Bank Praktik Baik', _info(bulan, tahun, kelas, len(baris)), kolom, baris)
    return _ke_bytes(wb)


def workbook_aduan(rows, bulan, tahun):
    kolom = [('Tgl Kejadian', 14, 'date'), ('Tgl Lapor', 14, 'date'),
             ('Pelaku', 28, 'text'), ('Korban', 28, 'text'),
             ('Detail', 55, 'wrap'), ('Status', 12, 'text'), ('WA Terkirim', 13, 'text')]
    baris = [[
        ke_tanggal(r.get('tanggal_kejadian')),
        ke_tanggal(r.get('created_at')),
        r.get('nama_pelaku'),
        r.get('nama_korban'),
        r.get('detail'),
        r.get('status'),
        'Ya' if r.get('wa_terkirim') else 'Tidak',
    ] for r in rows]
    wb = _buat_sheet('Aduan Bully', 'Data Aduan Bully', _info(bulan, tahun, None, len(baris)), kolom, baris)
    return _ke_bytes(wb)


def workbook_siswa(rows, kelas='semua'):
    kolom = [('Kelas', 10, 'text'), ('Nama Siswa', 40, 'text')]
    baris = [[r.get('kelas'), r.get('nama')] for r in rows]
    info = f'Kelas: {"Semua" if kelas == "semua" else kelas} | Jumlah siswa: {len(baris)}'
    wb = _buat_sheet('Data Siswa', 'Data Siswa', info, kolom, baris)
    return _ke_bytes(wb)
