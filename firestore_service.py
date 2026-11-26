from datetime import datetime, date

from firebase_admin import firestore

from firebase_db import get_db
from admin_model import AdminUser


def _doc_to_dict(doc, date_fields=None):
    data = doc.to_dict() or {}
    data['id'] = doc.id
    if date_fields:
        for f in date_fields:
            val = data.get(f)
            if isinstance(val, str):
                try:
                    data[f] = datetime.strptime(val, '%Y-%m-%d').date()
                except ValueError:
                    pass
    return data


# ---------------------------------------------------------------------------
# Siswa (data master untuk dropdown Kelas & Nama Siswa)
# ---------------------------------------------------------------------------

def get_all_kelas():
    docs = get_db().collection('siswa').stream()
    kelas_set = {d.to_dict().get('kelas') for d in docs if d.to_dict().get('kelas')}
    return sorted(kelas_set, key=lambda k: (len(k), k))


def get_siswa_by_kelas(kelas):
    docs = get_db().collection('siswa').where('kelas', '==', kelas).stream()
    result = [{'id': d.id, 'nama': d.to_dict().get('nama')} for d in docs]
    result.sort(key=lambda s: s['nama'])
    return result


def get_all_siswa():
    docs = get_db().collection('siswa').stream()
    result = [_doc_to_dict(d) for d in docs]
    result.sort(key=lambda s: (s.get('kelas', ''), s.get('nama', '')))
    return result


def add_siswa(nama, kelas):
    get_db().collection('siswa').add({'nama': nama, 'kelas': kelas})

def add_siswa_bulk(daftar):
    """Tambah banyak siswa sekaligus dari hasil parsing spreadsheet.
    daftar: list berisi tuple (nama, kelas).
    Siswa yang (nama, kelas)-nya sudah ada di database otomatis dilewati
    supaya tidak dobel. Return (jumlah_ditambahkan, jumlah_dilewati)."""
    existing = {
        (s.get('nama', '').strip().lower(), str(s.get('kelas', '')).strip())
        for s in get_all_siswa()
    }
    col = get_db().collection('siswa')
    ditambahkan = 0
    dilewati = 0
    batch = get_db().batch()
    pending = 0

    for nama, kelas in daftar:
        nama = (nama or '').strip()
        kelas = str(kelas or '').strip()
        if not nama or not kelas:
            continue
        key = (nama.lower(), kelas)
        if key in existing:
            dilewati += 1
            continue
        doc_ref = col.document()
        batch.set(doc_ref, {'nama': nama, 'kelas': kelas})
        existing.add(key)  # cegah duplikat dalam file yang sama
        ditambahkan += 1
        pending += 1
        if pending >= 400:  # batas aman ukuran batch Firestore (maks 500)
            batch.commit()
            batch = get_db().batch()
            pending = 0

    if pending:
        batch.commit()

    return ditambahkan, dilewati

def delete_siswa(item_id):
    get_db().collection('siswa').document(item_id).delete()


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

def get_admin_by_username(username):
    docs = get_db().collection('admins').where('username', '==', username).limit(1).stream()
    for d in docs:
        return AdminUser.from_doc(d)
    return None


def get_admin_by_id(doc_id):
    doc = get_db().collection('admins').document(doc_id).get()
    return AdminUser.from_doc(doc)


def create_admin(username, password, nama='Admin'):
    existing = list(get_db().collection('admins').where('username', '==', username).limit(1).stream())
    if existing:
        return False, 'Username sudah dipakai.'
    get_db().collection('admins').add({
        'username': username,
        'password_hash': AdminUser.hash_password(password),
        'nama': nama,
    })
    return True, 'Admin berhasil dibuat.'


# ---------------------------------------------------------------------------
# Perasaan (Perasaanku Hari Ini)
# ---------------------------------------------------------------------------

def add_perasaan(kelas, nama_siswa, perasaan):
    get_db().collection('perasaan').add({
        'kelas': kelas,
        'nama_siswa': nama_siswa,
        'perasaan': perasaan,
        'tanggal': date.today().isoformat(),
        'created_at': firestore.SERVER_TIMESTAMP,
    })


def get_perasaan(kelas_filter=None):
    docs = get_db().collection('perasaan').stream()
    rows = [_doc_to_dict(d, date_fields=['tanggal']) for d in docs]
    if kelas_filter and kelas_filter != 'semua':
        rows = [r for r in rows if r.get('kelas') == kelas_filter]
    rows.sort(key=lambda r: (r.get('tanggal') or date.min), reverse=True)
    return rows


def count_perasaan():
    return len(list(get_db().collection('perasaan').stream()))


def delete_perasaan(item_id):
    get_db().collection('perasaan').document(item_id).delete()


# ---------------------------------------------------------------------------
# Aduan Bully
# ---------------------------------------------------------------------------

def add_aduan(tanggal_kejadian, nama_pelaku, nama_korban, detail):
    doc_ref = get_db().collection('aduan').document()
    doc_ref.set({
        'tanggal_kejadian': tanggal_kejadian.isoformat(),
        'nama_pelaku': nama_pelaku,
        'nama_korban': nama_korban,
        'detail': detail,
        'status': 'Baru',
        'wa_terkirim': False,
        'created_at': firestore.SERVER_TIMESTAMP,
    })
    return doc_ref.id


def set_aduan_wa_status(item_id, terkirim):
    get_db().collection('aduan').document(item_id).update({'wa_terkirim': terkirim})


def get_aduan():
    docs = get_db().collection('aduan').stream()
    rows = [_doc_to_dict(d, date_fields=['tanggal_kejadian']) for d in docs]
    rows.sort(key=lambda r: (r.get('created_at') is not None, r.get('created_at')), reverse=True)
    return rows


def count_aduan():
    return len(list(get_db().collection('aduan').stream()))


def delete_aduan(item_id):
    get_db().collection('aduan').document(item_id).delete()


def update_status_aduan(item_id, status):
    get_db().collection('aduan').document(item_id).update({'status': status})


# ---------------------------------------------------------------------------
# Bank Praktik Baik
# ---------------------------------------------------------------------------

def add_praktik_baik(kelas, nama_siswa, praktik):
    get_db().collection('praktik_baik').add({
        'kelas': kelas,
        'nama_siswa': nama_siswa,
        'praktik': praktik,
        'created_at': firestore.SERVER_TIMESTAMP,
    })


def get_praktik_baik(kelas_filter=None):
    docs = get_db().collection('praktik_baik').stream()
    rows = [_doc_to_dict(d) for d in docs]
    if kelas_filter and kelas_filter != 'semua':
        rows = [r for r in rows if r.get('kelas') == kelas_filter]
    rows.sort(key=lambda r: (r.get('created_at') is not None, r.get('created_at')), reverse=True)
    return rows


def count_praktik_baik():
    return len(list(get_db().collection('praktik_baik').stream()))


def delete_praktik_baik(item_id):
    get_db().collection('praktik_baik').document(item_id).delete()

def count_praktik_baik_siswa(nama_siswa, kelas):
    """Hitung total praktik baik yang tercatat untuk satu siswa (semua waktu)."""
    rows = get_praktik_baik()
    return sum(1 for r in rows if r.get('nama_siswa') == nama_siswa and r.get('kelas') == kelas)

def get_tahun_tersedia_som():
    """Daftar tahun unik yang punya data Student of the Month, terbaru duluan."""
    rows = get_db().collection('student_of_month').stream()
    tahun_set = {r.to_dict().get('tahun') for r in rows if r.to_dict().get('tahun')}
    if not tahun_set:
        tahun_set = {date.today().year}
    return sorted(tahun_set, reverse=True)
# ---------------------------------------------------------------------------
# Class of the Month (rekap otomatis dari data Bank Praktik Baik)
# ---------------------------------------------------------------------------

def _praktik_baik_pada_bulan(tahun, bulan):
    """Ambil semua entri praktik baik yang created_at-nya jatuh pada bulan & tahun tertentu."""
    rows = get_praktik_baik()
    hasil = []
    for r in rows:
        ts = r.get('created_at')
        if ts and ts.year == tahun and ts.month == bulan:
            hasil.append(r)
    return hasil


def get_bulan_tahun_tersedia():
    """Daftar (tahun, bulan) unik yang punya data praktik baik, terbaru duluan.
    Dipakai untuk isi dropdown filter Class of the Month."""
    rows = get_praktik_baik()
    pasangan = set()
    for r in rows:
        ts = r.get('created_at')
        if ts:
            pasangan.add((ts.year, ts.month))
    if not pasangan:
        today = date.today()
        pasangan.add((today.year, today.month))
    return sorted(pasangan, reverse=True)

def get_tahun_tersedia_praktik():
    """Daftar tahun unik dari data praktik baik (dipakai untuk filter tahun
    di Class of the Month, independen dari filter bulan)."""
    rows = get_praktik_baik()
    tahun_set = {r['created_at'].year for r in rows if r.get('created_at')}
    if not tahun_set:
        tahun_set = {date.today().year}
    return sorted(tahun_set, reverse=True)

def rekap_kelas_bulan(tahun, bulan):
    """Ranking kelas berdasarkan jumlah praktik baik terbanyak pada bulan tertentu."""
    from collections import Counter
    rows = _praktik_baik_pada_bulan(tahun, bulan)
    counter = Counter(r['kelas'] for r in rows if r.get('kelas'))
    ranked = counter.most_common()
    guru_map = get_guru_map()
    return [{'kelas': kelas, 'jumlah': jumlah, 'guru': guru_map.get(str(kelas), '')}
            for kelas, jumlah in ranked]


def rekap_siswa_bulan(tahun, bulan, limit=10):
    """Ranking siswa paling banyak berbuat baik pada bulan tertentu."""
    from collections import Counter
    rows = _praktik_baik_pada_bulan(tahun, bulan)
    counter = Counter((r.get('nama_siswa'), r.get('kelas')) for r in rows if r.get('nama_siswa'))
    ranked = counter.most_common(limit)
    return [{'nama_siswa': nama, 'kelas': kelas, 'jumlah': jumlah} for (nama, kelas), jumlah in ranked]


def praktik_terakhir_siswa_bulan(nama_siswa, kelas, tahun, bulan):
    """Ambil deskripsi praktik baik paling baru milik satu siswa pada bulan tertentu.
    Dipakai untuk kutipan kecil di kartu Student of the Month, mis. 'Membantu guru'."""
    rows = [
        r for r in _praktik_baik_pada_bulan(tahun, bulan)
        if r.get('nama_siswa') == nama_siswa and r.get('kelas') == kelas
    ]
    if not rows:
        return ''
    rows.sort(key=lambda r: r.get('created_at') or date.min, reverse=True)
    return rows[0].get('praktik', '')

# ---------------------------------------------------------------------------
# Student of the Month
# ---------------------------------------------------------------------------

def add_student_of_month(kelas, nama_siswa, bulan, tahun, alasan=''):
    get_db().collection('student_of_month').add({
        'kelas': kelas,
        'nama_siswa': nama_siswa,
        'bulan': bulan,
        'tahun': tahun,
        'alasan': alasan,
        'created_at': firestore.SERVER_TIMESTAMP,
    })


def get_student_of_month(tahun=None, bulan=None):
    docs = get_db().collection('student_of_month').stream()
    rows = [_doc_to_dict(d) for d in docs]
    if tahun:
        rows = [r for r in rows if r.get('tahun') == tahun]
    if bulan:
        bulan_norm = bulan.strip().lower()
        rows = [r for r in rows if (r.get('bulan') or '').strip().lower() == bulan_norm]
    rows.sort(key=lambda r: (r.get('created_at') is not None, r.get('created_at')), reverse=True)
    return rows


def count_student_of_month():
    return len(list(get_db().collection('student_of_month').stream()))


def delete_student_of_month(item_id):
    get_db().collection('student_of_month').document(item_id).delete()

def add_siswa_bulk(daftar):
    """Tambah banyak siswa sekaligus dari hasil parsing spreadsheet.
    daftar: list berisi tuple (nama, kelas).
    Siswa yang (nama, kelas)-nya sudah ada di database otomatis dilewati
    supaya tidak dobel. Return (jumlah_ditambahkan, jumlah_dilewati)."""
    existing = {
        (s.get('nama', '').strip().lower(), str(s.get('kelas', '')).strip())
        for s in get_all_siswa()
    }
    col = get_db().collection('siswa')
    ditambahkan = 0
    dilewati = 0
    batch = get_db().batch()
    pending = 0

    for nama, kelas in daftar:
        nama = (nama or '').strip()
        kelas = str(kelas or '').strip()
        if not nama or not kelas:
            continue
        key = (nama.lower(), kelas)
        if key in existing:
            dilewati += 1
            continue
        doc_ref = col.document()
        batch.set(doc_ref, {'nama': nama, 'kelas': kelas})
        existing.add(key)  # cegah duplikat dalam file yang sama
        ditambahkan += 1
        pending += 1
        if pending >= 400:  # batas aman ukuran batch Firestore (maks 500)
            batch.commit()
            batch = get_db().batch()
            pending = 0

    if pending:
        batch.commit()

    return ditambahkan, dilewati


# ---------------------------------------------------------------------------
# Guru kelas (satu guru kelas per kelas)
# ---------------------------------------------------------------------------

def get_all_guru():
    docs = get_db().collection('guru').stream()
    result = [_doc_to_dict(d) for d in docs]
    result.sort(key=lambda g: (len(str(g.get('kelas', ''))), str(g.get('kelas', '')), g.get('nama', '')))
    return result


def get_guru_map():
    """Peta {kelas: nama guru} dipakai untuk menampilkan nama guru di Class of the Month."""
    return {str(g.get('kelas', '')).strip(): g.get('nama', '') for g in get_all_guru() if g.get('kelas')}


def set_guru(nama, kelas):
    """Simpan guru kelas. Bila kelas itu sudah punya guru, namanya diganti (satu guru per kelas).
    Return True bila data lama diganti, False bila data baru."""
    kelas = str(kelas).strip()
    nama = nama.strip()
    col = get_db().collection('guru')
    existing = list(col.where('kelas', '==', kelas).limit(1).stream())
    if existing:
        existing[0].reference.update({'nama': nama})
        return True
    col.add({'nama': nama, 'kelas': kelas})
    return False


def delete_guru(item_id):
    get_db().collection('guru').document(item_id).delete()
