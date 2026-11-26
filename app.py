import os
from datetime import datetime, date

import requests
import openpyxl
from flask import (Flask, render_template, request, redirect, url_for,
                    flash, jsonify, abort, send_file)
from flask_login import (LoginManager, login_user, logout_user,
                          login_required, current_user)

from config import Config
from firebase_db import init_firebase
from admin_model import AdminUser, PERASAAN_CHOICES
import firestore_service as fs
import export_excel as xl

app = Flask(__name__)
app.config.from_object(Config)

init_firebase(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'admin_login'
login_manager.login_message = 'Silakan login terlebih dahulu.'
login_manager.login_message_category = 'warning'


@login_manager.user_loader
def load_user(user_id):
    return fs.get_admin_by_id(user_id)


# ---------------------------------------------------------------------------
# WhatsApp (Fonnte) helper
# ---------------------------------------------------------------------------

def kirim_notifikasi_wa(pesan: str) -> bool:
    """Kirim notifikasi WhatsApp lewat Fonnte. Mengembalikan True bila sukses.
    Tidak pernah melempar exception ke pemanggil supaya form tetap tersimpan
    walau WA gagal terkirim (mis. token belum diisi / kuota habis)."""
    if not app.config.get('FONNTE_ENABLED'):
        return False
    token = app.config.get('FONNTE_TOKEN')
    target = app.config.get('ADMIN_WA_NUMBER')
    if not token or not target:
        app.logger.warning('FONNTE_TOKEN atau ADMIN_WA_NUMBER belum diset di .env')
        return False
    try:
        resp = requests.post(
            'https://api.fonnte.com/send',
            headers={'Authorization': token},
            data={'target': target, 'message': pesan, 'countryCode': '62'},
            timeout=10,
        )
        data = resp.json()
        return bool(data.get('status', False))
    except Exception as exc:  # noqa: BLE001
        app.logger.error(f'Gagal mengirim notifikasi WA: {exc}')
        return False


# ---------------------------------------------------------------------------
# Halaman umum (siswa)
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template('index.html', school_name=app.config['SCHOOL_NAME'])


@app.route('/api/siswa/<kelas>')
def api_siswa(kelas):
    return jsonify(fs.get_siswa_by_kelas(kelas))


@app.route('/perasaan', methods=['GET', 'POST'])
def perasaan():
    kelas_list = fs.get_all_kelas()
    if request.method == 'POST':
        kelas = request.form.get('kelas')
        nama_siswa = request.form.get('nama_siswa')
        rasa = request.form.get('perasaan')
        if not (kelas and nama_siswa and rasa):
            flash('Lengkapi semua data terlebih dahulu ya.', 'danger')
        else:
            fs.add_perasaan(kelas, nama_siswa, rasa)
            flash('Terima kasih sudah bercerita hari ini! 🌟', 'success')
            return redirect(url_for('perasaan'))
    return render_template('perasaan.html', kelas_list=kelas_list, perasaan_choices=PERASAAN_CHOICES)


@app.route('/aduan', methods=['GET', 'POST'])
def aduan():
    if request.method == 'POST':
        tanggal_kejadian = request.form.get('tanggal_kejadian')
        nama_pelaku = request.form.get('nama_pelaku', '').strip()
        nama_korban = request.form.get('nama_korban', '').strip()
        detail = request.form.get('detail', '').strip()

        if not (tanggal_kejadian and nama_pelaku and nama_korban and detail):
            flash('Lengkapi semua data laporan terlebih dahulu ya.', 'danger')
            return render_template('aduan.html', today=date.today().isoformat())

        try:
            tgl = datetime.strptime(tanggal_kejadian, '%Y-%m-%d').date()
        except ValueError:
            flash('Format tanggal tidak valid.', 'danger')
            return render_template('aduan.html', today=date.today().isoformat())

        item_id = fs.add_aduan(tgl, nama_pelaku, nama_korban, detail)

        pesan = (
            f"🚨 *ADUAN BULLY BARU* - {app.config['SCHOOL_NAME']}\n"
            f"Tanggal kejadian: {tgl.strftime('%d/%m/%Y')}\n"
            f"Nama pelaku: {nama_pelaku}\n"
            f"Nama korban: {nama_korban}\n"
            f"Detail: {detail}\n\n"
            f"Segera ditindaklanjuti oleh admin/guru BK."
        )
        terkirim = kirim_notifikasi_wa(pesan)
        fs.set_aduan_wa_status(item_id, terkirim)

        if terkirim:
            flash('Laporan berhasil dikirim dan admin sudah diberi tahu lewat WhatsApp.', 'success')
        else:
            flash('Laporan berhasil disimpan. (Notifikasi WhatsApp belum terkirim, cek pengaturan Fonnte)', 'warning')
        return redirect(url_for('aduan'))

    return render_template('aduan.html', today=date.today().isoformat())


EKSTENSI_VIDEO = {'mp4', 'mov', 'webm', 'avi', 'mkv'}
EKSTENSI_FOTO = {'jpg', 'jpeg', 'png', 'gif', 'webp'}
EKSTENSI_LAGU = {'mp3', 'wav', 'ogg', 'm4a'}


def rapikan_nama_file(fname):
    """Ubah nama file jadi judul yang lebih enak dibaca, mis. 'VIDIO_ANTI_BULLYING.mp4' -> 'VIDIO ANTI BULLYING'."""
    nama = os.path.splitext(fname)[0]
    return nama.replace('_', ' ').replace('-', ' ').strip()


def get_media_edukasi():
    """Baca semua file di static/media/ dan kelompokkan jadi video, foto, dan lagu.
    Cukup taruh file baru di folder itu, otomatis muncul di halaman Edukasi tanpa ubah kode."""
    media_dir = os.path.join(app.static_folder, 'media')
    hasil = {'video': [], 'foto': [], 'lagu': []}
    if not os.path.isdir(media_dir):
        return hasil
    for fname in sorted(os.listdir(media_dir)):
        if fname.startswith('.'):
            continue
        ext = fname.rsplit('.', 1)[-1].lower() if '.' in fname else ''
        item = {'file': fname, 'judul': rapikan_nama_file(fname)}
        if ext in EKSTENSI_VIDEO:
            hasil['video'].append(item)
        elif ext in EKSTENSI_FOTO:
            hasil['foto'].append(item)
        elif ext in EKSTENSI_LAGU:
            hasil['lagu'].append(item)
    return hasil


@app.route('/edukasi')
def edukasi():
    materi = [
        {
            'judul': 'Apa itu Bullying?',
            'icon': '📘',
            'isi': 'Bullying adalah perilaku menyakiti orang lain secara berulang, baik secara fisik, '
                   'verbal (ejekan/hinaan), sosial (dikucilkan), maupun online (cyberbullying).'
        },
        {
            'judul': 'Kenali Ciri-Cirinya',
            'icon': '🔍',
            'isi': 'Korban bullying sering terlihat murung, takut ke sekolah, menghindar dari teman, '
                   'atau tiba-tiba nilai turun. Kenali perubahan sikap teman-temanmu.'
        },
        {
            'judul': 'Berani Bercerita',
            'icon': '🗣️',
            'isi': 'Jika kamu atau temanmu mengalami perundungan, jangan diam. Ceritakan ke guru, '
                   'orang tua, atau laporkan lewat menu Aduan Bully di aplikasi ini.'
        },
        {
            'judul': 'Jadilah Sahabat Anti Bullying',
            'icon': '🤝',
            'isi': 'Bela teman yang di-bully, jangan ikut menertawakan, dan ajak dia bermain bersama. '
                   'Sikap kecilmu bisa jadi pertolongan besar.'
        },
        {
            'judul': 'Empati Itu Kekuatan',
            'icon': '💛',
            'isi': 'Sebelum bertindak atau berkomentar, bayangkan jika hal itu terjadi padamu. '
                   'Empati membantu kita menciptakan sekolah yang ramah dan aman.'
        },
    ]
    return render_template('edukasi.html', materi=materi, media=get_media_edukasi())


GAMES = [
    {
        'id': 1,
        'judul': 'Tangkap Kata Baik',
        'subjudul': 'Persahabatan',
        'deskripsi': 'Tangkap kata baik, sebarkan kebaikan!',
        'deskripsi_lengkap': 'Tangkap Kata Baik, Sebarkan Kebaikan!',
        'warna': 'blue',
        'tipe': 'tangkap_kata',
    },
    {
        'id': 2,
        'judul': 'Rasakan & Pahami',
        'subjudul': 'Empati',
        'deskripsi': 'Pilih respons paling peduli di tiap cerita',
        'deskripsi_lengkap': 'Bantu karaktermu memilih respons paling berempati di setiap cerita!',
        'warna': 'purple',
        'tipe': 'empati_meter',
    },
    {
        'id': 3,
        'judul': 'Jalur Pemberani',
        'subjudul': 'Keberanian',
        'deskripsi': 'Ambil keputusan berani sebelum waktu habis',
        'deskripsi_lengkap': 'Setiap tantangan punya batas waktu. Pilih tindakan paling berani dan aman!',
        'warna': 'yellow',
        'tipe': 'jalur_berani',
    },
]

GAME_TANGKAP_KATA = {
    'topik': 'Persahabatan',
    'durasi': 45,
    'kata_baik': [
        'Silakan', 'Terima kasih', 'Tolong', 'Maaf', 'Permisi',
        'Semangat', 'Pintar', 'Hebat', 'Baik hati', 'Sabar',
        'Jujur', 'Ramah', 'Rajin', 'Peduli', 'Sopan',
    ],
    'kata_buruk': [
        'Bodoh', 'Pemalas', 'Jelek', 'Bego', 'Nakal',
        'Curang', 'Sombong', 'Cengeng', 'Culas', 'Malas',
    ],
}

GAME_EMPATI = {
    'topik': 'Empati',
    'skenario': [
        {
            'situasi': 'Kamu melihat temanmu diejek karena bentuk tubuhnya. Bagaimana perasaan dia kira-kira?',
            'emosi_awal': '😟',
            'pilihan': [
                {'teks': 'Pasti biasa saja, tidak masalah', 'empati': False, 'reaksi': '😔',
                 'feedback': 'Banyak korban bullying sebenarnya menyembunyikan kesedihannya. Jangan anggap remeh perasaan orang lain.'},
                {'teks': 'Sedih dan malu, meskipun berpura-pura tertawa', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Tepat sekali! Memahami perasaan orang lain adalah langkah awal dari empati.'},
                {'teks': 'Senang jadi pusat perhatian', 'empati': False, 'reaksi': '😔',
                 'feedback': 'Diejek jarang membuat seseorang senang, walau ia tertawa di depan orang lain.'},
            ],
        },
        {
            'situasi': 'Temanmu baru saja diejek di depan kelas. Apa yang sebaiknya kamu katakan padanya?',
            'emosi_awal': '😢',
            'pilihan': [
                {'teks': '"Sudahlah, jangan baper"', 'empati': False, 'reaksi': '😔',
                 'feedback': 'Kalimat ini meremehkan perasaannya dan bisa membuatnya makin sedih.'},
                {'teks': '"Aku di sini kalau kamu mau cerita"', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Benar! Kalimat yang mendukung membuat temanmu merasa tidak sendirian.'},
                {'teks': 'Diam saja dan pergi', 'empati': False, 'reaksi': '😔',
                 'feedback': 'Membiarkannya sendirian membuat ia merasa tidak ada yang peduli.'},
            ],
        },
        {
            'situasi': 'Sahabatmu tiba-tiba jadi pendiam dan sering menyendiri akhir-akhir ini. Apa yang kamu lakukan?',
            'emosi_awal': '😐',
            'pilihan': [
                {'teks': 'Menanyakan dengan lembut apakah dia baik-baik saja', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Tepat! Menunjukkan perhatian membuat temanmu merasa diperhatikan.'},
                {'teks': 'Mengabaikannya karena mungkin cuma mood jelek', 'empati': False, 'reaksi': '😔',
                 'feedback': 'Perubahan sikap bisa jadi tanda ia sedang kesulitan. Jangan diabaikan.'},
                {'teks': 'Menertawakannya di depan teman lain', 'empati': False, 'reaksi': '😢',
                 'feedback': 'Ini justru bisa memperburuk perasaannya, bukan membantu.'},
            ],
        },
        {
            'situasi': 'Ada anak baru di kelasmu yang terlihat gugup dan belum punya teman. Apa sikap paling peduli?',
            'emosi_awal': '😳',
            'pilihan': [
                {'teks': 'Membiarkannya saja, nanti juga dapat teman sendiri', 'empati': False, 'reaksi': '😐',
                 'feedback': 'Sedikit sapaan darimu bisa sangat berarti bagi anak yang baru dan belum kenal siapa-siapa.'},
                {'teks': 'Menyapa dan mengajaknya berkenalan', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Keren! Menyambut teman baru dengan hangat adalah bentuk empati yang sederhana tapi berarti.'},
                {'teks': 'Menggodanya karena caranya bicara berbeda', 'empati': False, 'reaksi': '😢',
                 'feedback': 'Menggoda perbedaan hanya membuatnya makin tidak nyaman.'},
            ],
        },
        {
            'situasi': 'Temanmu menangis karena barangnya disembunyikan sebagai "bercandaan". Bagaimana responmu?',
            'emosi_awal': '😭',
            'pilihan': [
                {'teks': '"Namanya juga bercanda, jangan lebay"', 'empati': False, 'reaksi': '😢',
                 'feedback': 'Bercandaan yang membuat orang lain menangis sudah bukan bercandaan lagi.'},
                {'teks': 'Membantu mencari barangnya dan menenangkannya', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Tepat! Bertindak membantu menunjukkan kamu peduli pada perasaannya.'},
                {'teks': 'Ikut tertawa bersama yang lain', 'empati': False, 'reaksi': '😢',
                 'feedback': 'Ikut tertawa membuatnya merasa semua orang menertawakannya.'},
            ],
        },
        {
            'situasi': 'Kamu tahu seorang teman sering diejek lewat pesan grup chat kelas. Apa langkah paling peduli?',
            'emosi_awal': '😟',
            'pilihan': [
                {'teks': 'Diam saja, itu bukan urusanmu', 'empati': False, 'reaksi': '😐',
                 'feedback': 'Diam saat melihat temanmu tersakiti bukan sikap peduli.'},
                {'teks': 'Menghubunginya secara pribadi untuk memberi dukungan', 'empati': True, 'reaksi': '🙂',
                 'feedback': 'Bagus sekali! Dukungan pribadi membuatnya merasa ada yang membelanya.'},
                {'teks': 'Ikut mengirim pesan bercanda di grup', 'empati': False, 'reaksi': '😢',
                 'feedback': 'Ikut serta, meski hanya bercanda, tetap menambah beban perasaannya.'},
            ],
        },
    ],
}

GAME_KEBERANIAN = {
    'topik': 'Keberanian',
    'waktu_per_soal': 12,
    'tantangan': [
        {
            'situasi': 'Kamu melihat seorang siswa dipalak temannya di kantin. Apa langkah paling aman?',
            'pilihan': [
                {'teks': 'Melawan sendirian di tempat', 'benar': False,
                 'feedback': 'Melawan sendirian berisiko. Keberanian sejati juga berarti tahu kapan minta bantuan.'},
                {'teks': 'Segera memberi tahu guru piket terdekat', 'benar': True,
                 'feedback': 'Tepat! Melapor ke orang dewasa adalah tindakan berani sekaligus aman.'},
                {'teks': 'Merekam video lalu pergi tanpa lapor', 'benar': False,
                 'feedback': 'Merekam saja tanpa melapor tidak menghentikan kejadian tersebut.'},
            ],
        },
        {
            'situasi': 'Kamu sendiri pernah diejek tapi takut cerita ke orang tua. Apa yang sebaiknya kamu lakukan?',
            'pilihan': [
                {'teks': 'Memendamnya sendiri terus-menerus', 'benar': False,
                 'feedback': 'Memendam masalah sendirian hanya membuatmu makin terbebani.'},
                {'teks': 'Cerita ke guru BK atau orang dewasa yang dipercaya', 'benar': True,
                 'feedback': 'Tepat! Berani bercerita ke orang dewasa yang dipercaya adalah langkah hebat.'},
                {'teks': 'Membalas dengan mengejek balik', 'benar': False,
                 'feedback': 'Membalas ejekan biasanya membuat masalah makin besar.'},
            ],
        },
        {
            'situasi': 'Teman sekelompokmu diejek karena jawabannya salah saat presentasi. Apa tindakan paling berani?',
            'pilihan': [
                {'teks': 'Ikut tertawa supaya tidak dianggap aneh', 'benar': False,
                 'feedback': 'Ikut tertawa hanya menambah beban temanmu yang sudah malu.'},
                {'teks': 'Membelanya dengan sopan di depan kelas', 'benar': True,
                 'feedback': 'Keren! Membela teman dengan sopan menunjukkan keberanian sejati.'},
                {'teks': 'Diam saja karena takut ikut diejek', 'benar': False,
                 'feedback': 'Rasa takut itu wajar, tapi diam terus membiarkan bullying terjadi.'},
            ],
        },
        {
            'situasi': 'Kamu diminta teman untuk ikut menjauhi salah satu anak di kelas. Apa keputusan paling berani?',
            'pilihan': [
                {'teks': 'Ikut menjauhinya supaya tetap punya teman', 'benar': False,
                 'feedback': 'Ikut-ikutan menjauhi orang lain tetap termasuk tindakan bullying.'},
                {'teks': 'Menolak dengan baik dan tetap berteman dengan semua', 'benar': True,
                 'feedback': 'Tepat sekali! Berani menolak ajakan buruk adalah bentuk keberanian nyata.'},
                {'teks': 'Berpura-pura setuju tapi diam-diam tetap berteman', 'benar': False,
                 'feedback': 'Berpura-pura setuju tetap mendukung perilaku yang salah di depan orang lain.'},
            ],
        },
        {
            'situasi': 'Kamu melihat pesan ejekan dikirim berulang kali ke satu temanmu di grup chat. Apa langkahmu?',
            'pilihan': [
                {'teks': 'Screenshot lalu laporkan ke guru atau orang tua', 'benar': True,
                 'feedback': 'Tepat! Bukti dan laporan membantu masalah cepat ditangani orang dewasa.'},
                {'teks': 'Keluar dari grup supaya tidak terlibat', 'benar': False,
                 'feedback': 'Keluar dari grup tidak menghentikan ejekan yang terus terjadi pada temanmu.'},
                {'teks': 'Membalas pengirim pesan dengan kata-kata kasar', 'benar': False,
                 'feedback': 'Membalas dengan kasar hanya memperbesar konflik, bukan menyelesaikannya.'},
            ],
        },
        {
            'situasi': 'Kamu ingin menegur temanmu yang sering mengejek orang lain, tapi takut dijauhi. Apa langkah beraninya?',
            'pilihan': [
                {'teks': 'Menegurnya secara pribadi dengan baik-baik', 'benar': True,
                 'feedback': 'Bagus! Menegur secara pribadi dan baik adalah cara berani yang bijaksana.'},
                {'teks': 'Membiarkan saja supaya tidak ikut dijauhi', 'benar': False,
                 'feedback': 'Diam saja membuat kebiasaan mengejek terus berlanjut.'},
                {'teks': 'Menegurnya dengan keras di depan banyak orang', 'benar': False,
                 'feedback': 'Menegur di depan umum bisa mempermalukan dan memicu pertengkaran baru.'},
            ],
        },
    ],
}




@app.route('/games')
def games():
    return render_template('games.html', games=GAMES)


@app.route('/games/<int:game_id>')
def game_play(game_id):
    game_info = next((g for g in GAMES if g['id'] == game_id), None)
    if not game_info:
        abort(404)

    tipe = game_info.get('tipe')

    if tipe == 'tangkap_kata':
        return render_template('game1_tangkap.html', data=GAME_TANGKAP_KATA, game=game_info)

    if tipe == 'empati_meter':
        return render_template('game2_empati.html', data=GAME_EMPATI, game=game_info)

    if tipe == 'jalur_berani':
        return render_template('game3_keberanian.html', data=GAME_KEBERANIAN, game=game_info)

    data = GAME_QUESTIONS.get(game_id)
    if not data:
        abort(404)
    return render_template('game_play.html', data=data, game=game_info)


@app.route('/bank-praktik-baik', methods=['GET', 'POST'])
def bank_praktik_baik():
    kelas_list = fs.get_all_kelas()
    if request.method == 'POST':
        kelas = request.form.get('kelas')
        nama_siswa = request.form.get('nama_siswa')
        praktik = request.form.get('praktik')
        if not (kelas and nama_siswa and praktik):
            flash('Lengkapi semua data terlebih dahulu ya.', 'danger')
        else:
            fs.add_praktik_baik(kelas, nama_siswa, praktik)
            flash('Praktik baik berhasil disimpan. Terima kasih sudah berbuat baik! 🌟', 'success')
            return redirect(url_for('bank_praktik_baik'))

    praktik_choices = [
        'Membantu guru', 'Menolong teman', 'Menjaga kebersihan kelas',
        'Berbagi bekal', 'Mengajak teman bermain bersama', 'Melerai pertengkaran',
        'Mengembalikan barang temuan', 'Muraja’ah pagi','Membaca buku cerita','Mendengarkan curhatan teman dengan baik'
    ]
    return render_template('bank_praktik_baik.html', kelas_list=kelas_list, praktik_choices=praktik_choices)


BULAN_ID = [
    '', 'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
]


@app.route('/class-of-the-month')
def class_of_the_month():
    tersedia = fs.get_bulan_tahun_tersedia()
    today = date.today()

    try:
        tahun = int(request.args.get('tahun', today.year))
        bulan = int(request.args.get('bulan', today.month))
    except ValueError:
        tahun, bulan = today.year, today.month

    if (tahun, bulan) not in tersedia and tersedia:
        tahun, bulan = tersedia[0]

    rekap_kelas = fs.rekap_kelas_bulan(tahun, bulan)

    opsi_bulan = [
        {'tahun': t, 'bulan': b, 'label': f'{BULAN_ID[b]} {t}'}
        for t, b in tersedia
    ]

    return render_template(
        'class_of_month.html',
        rekap_kelas=rekap_kelas,
        bulan_label=f'{BULAN_ID[bulan]} {tahun}',
        opsi_bulan=opsi_bulan,
        tahun_terpilih=tahun,
        bulan_terpilih=bulan,
    )


@app.route('/student-of-the-month')
def student_of_the_month():
    """Rekap otomatis siswa paling banyak berbuat baik bulan berjalan,
    dihitung langsung dari data Bank Praktik Baik (bukan input manual admin)."""
    tersedia = fs.get_bulan_tahun_tersedia()
    today = date.today()

    try:
        tahun = int(request.args.get('tahun', today.year))
        bulan = int(request.args.get('bulan', today.month))
    except ValueError:
        tahun, bulan = today.year, today.month

    if (tahun, bulan) not in tersedia and tersedia:
        tahun, bulan = tersedia[0]

    rekap_siswa = fs.rekap_siswa_bulan(tahun, bulan, limit=20)
    if rekap_siswa:
        rekap_siswa[0]['praktik_terakhir'] = fs.praktik_terakhir_siswa_bulan(
            rekap_siswa[0]['nama_siswa'], rekap_siswa[0]['kelas'], tahun, bulan
        )

    opsi_bulan = [
        {'tahun': t, 'bulan': b, 'label': f'{BULAN_ID[b]} {t}'}
        for t, b in tersedia
    ]
    tahun_tersedia = sorted({t for t, _b in tersedia} | {today.year}, reverse=True)

    return render_template(
        'student_of_month.html',
        rekap_siswa=rekap_siswa,
        bulan_label=f'{BULAN_ID[bulan]} {tahun}',
        opsi_bulan=opsi_bulan,
        tahun_tersedia=tahun_tersedia,
        tahun_terpilih=tahun,
        bulan_terpilih=bulan,
    )


# ---------------------------------------------------------------------------
# Admin: login / logout
# ---------------------------------------------------------------------------

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for('admin_dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        admin = fs.get_admin_by_username(username)
        if admin and admin.check_password(password):
            login_user(admin)
            flash(f'Selamat datang kembali, {admin.nama}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('admin_dashboard'))
        flash('Username atau password salah.', 'danger')
    return render_template('admin_login.html')


@app.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    flash('Kamu telah logout.', 'success')
    return redirect(url_for('admin_login'))


# ---------------------------------------------------------------------------
# Admin: dashboard
# ---------------------------------------------------------------------------

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    tab = request.args.get('tab', 'perasaan')
    kelas_filter = request.args.get('kelas', 'semua')
    kelas_list = fs.get_all_kelas()

    if tab == 'perasaan':
        rows = fs.get_perasaan(kelas_filter)
        total = fs.count_perasaan()
        semua_rows = rows if kelas_filter == 'semua' else fs.get_perasaan('semua')
        ambil_tgl = xl.tgl_perasaan
    elif tab == 'praktik':
        rows = fs.get_praktik_baik(kelas_filter)
        total = fs.count_praktik_baik()
        semua_rows = rows if kelas_filter == 'semua' else fs.get_praktik_baik('semua')
        ambil_tgl = xl.tgl_praktik
    elif tab == 'aduan':
        rows = fs.get_aduan()
        total = fs.count_aduan()
        semua_rows = rows
        ambil_tgl = xl.tgl_aduan
    elif tab == 'student_of_month':
        rows = fs.get_student_of_month()
        total = fs.count_student_of_month()
        semua_rows = []
        ambil_tgl = lambda r: None  # noqa: E731
    else:
        abort(404)

    today = date.today()
    return render_template(
        'admin_dashboard.html', tab=tab, rows=rows, total=total,
        ditampilkan=len(rows), kelas_list=kelas_list, kelas_filter=kelas_filter,
        bulan_names=xl.BULAN_ID, tahun_list=xl.tahun_tersedia(semua_rows, ambil_tgl),
        bulan_default=today.month, tahun_default=today.year,
    )


# ---------------------------------------------------------------------------
# Admin: export Excel (filter bulan & tahun)
# ---------------------------------------------------------------------------

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@app.route('/admin/export/<tab>')
@login_required
def admin_export(tab):
    """Unduh data tab tertentu sebagai .xlsx.
    Query string: bulan (0=semua, 1-12), tahun (0=semua), kelas (hanya perasaan & praktik)."""
    bulan, tahun = xl.parse_bulan_tahun(request.args)
    kelas = request.args.get('kelas', 'semua')

    if tab == 'perasaan':
        rows = xl.filter_bulan_tahun(fs.get_perasaan(kelas), xl.tgl_perasaan, bulan, tahun)
        rows.sort(key=lambda r: (xl.tgl_perasaan(r) or date.min, r.get('kelas', ''), r.get('nama_siswa', '')))
        buf = xl.workbook_perasaan(rows, bulan, tahun, kelas)
    elif tab == 'praktik':
        rows = xl.filter_bulan_tahun(fs.get_praktik_baik(kelas), xl.tgl_praktik, bulan, tahun)
        rows.sort(key=lambda r: (xl.tgl_praktik(r) or date.min, r.get('kelas', ''), r.get('nama_siswa', '')))
        buf = xl.workbook_praktik(rows, bulan, tahun, kelas)
    elif tab == 'aduan':
        kelas = None
        rows = xl.filter_bulan_tahun(fs.get_aduan(), xl.tgl_aduan, bulan, tahun)
        rows.sort(key=lambda r: xl.tgl_aduan(r) or date.min)
        buf = xl.workbook_aduan(rows, bulan, tahun)
    else:
        abort(404)

    nama = f'{tab}_{xl.nama_file_periode(bulan, tahun)}'
    if kelas and kelas != 'semua':
        nama += f'_kelas-{kelas}'
    return send_file(buf, mimetype=XLSX_MIME, as_attachment=True, download_name=f'{nama}.xlsx')


@app.route('/admin/perasaan/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_perasaan(item_id):
    fs.delete_perasaan(item_id)
    flash('Data perasaan dihapus.', 'success')
    return redirect(url_for('admin_dashboard', tab='perasaan'))


@app.route('/admin/praktik-baik/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_praktik(item_id):
    fs.delete_praktik_baik(item_id)
    flash('Data praktik baik dihapus.', 'success')
    return redirect(url_for('admin_dashboard', tab='praktik'))


@app.route('/admin/aduan/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_aduan(item_id):
    fs.delete_aduan(item_id)
    flash('Data aduan dihapus.', 'success')
    return redirect(url_for('admin_dashboard', tab='aduan'))


@app.route('/admin/aduan/<item_id>/status', methods=['POST'])
@login_required
def update_status_aduan(item_id):
    status = request.form.get('status')
    if status in ('Baru', 'Diproses', 'Selesai'):
        fs.update_status_aduan(item_id, status)
        flash('Status aduan diperbarui.', 'success')
    return redirect(url_for('admin_dashboard', tab='aduan'))


@app.route('/admin/student-of-month/tambah', methods=['POST'])
@login_required
def tambah_student_of_month():
    kelas = request.form.get('kelas')
    nama_siswa = request.form.get('nama_siswa')
    bulan = request.form.get('bulan')
    alasan = request.form.get('alasan', '')
    if kelas and nama_siswa and bulan:
        fs.add_student_of_month(kelas, nama_siswa, bulan, date.today().year, alasan)
        flash('Student of the Month berhasil ditambahkan.', 'success')
    return redirect(url_for('admin_dashboard', tab='student_of_month'))


@app.route('/admin/student-of-month/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_student_of_month(item_id):
    fs.delete_student_of_month(item_id)
    flash('Data Student of the Month dihapus.', 'success')
    return redirect(url_for('admin_dashboard', tab='student_of_month'))

def _cari_kolom_header_siswa(row_cells):
    """Cari kolom 'Nama Siswa' dan 'Kelas' pada satu baris, tanpa peduli
    baris keberapa header itu berada atau kolom apa saja di sekitarnya
    (fleksibel untuk format spreadsheet sekolah yang beda-beda)."""
    kolom_nama = kolom_kelas = None

    # tahap 1: cocokkan frasa spesifik dulu ("nama siswa", "kelas" persis)
    for cell in row_cells:
        val = str(cell.value or '').strip().lower()
        if not val:
            continue
        if kolom_nama is None and 'nama siswa' in val:
            kolom_nama = cell.column
        if kolom_kelas is None and val == 'kelas':
            kolom_kelas = cell.column

    # tahap 2: fallback lebih longgar kalau tahap 1 belum ketemu semua
    if kolom_nama is None or kolom_kelas is None:
        for cell in row_cells:
            val = str(cell.value or '').strip().lower()
            if not val:
                continue
            if kolom_nama is None and 'nama' in val and 'orang tua' not in val and 'ortu' not in val:
                kolom_nama = cell.column
            if kolom_kelas is None and 'kelas' in val:
                kolom_kelas = cell.column

    return kolom_nama, kolom_kelas

@app.route('/admin/siswa/import', methods=['POST'])
@login_required
def import_siswa():
    file = request.files.get('file_excel')
    if not file or file.filename == '':
        flash('Pilih file Excel (.xlsx) terlebih dahulu.', 'danger')
        return redirect(url_for('admin_siswa'))

    if not file.filename.lower().endswith('.xlsx'):
        flash('Format file harus .xlsx (Excel).', 'danger')
        return redirect(url_for('admin_siswa'))

    try:
        wb = openpyxl.load_workbook(file, data_only=True)
        ws = wb.active
    except Exception:
        flash('File Excel tidak bisa dibaca. Pastikan file tidak rusak/terkunci password.', 'danger')
        return redirect(url_for('admin_siswa'))

    kolom_nama = kolom_kelas = None
    daftar_baru = []

    for row in ws.iter_rows():
        if kolom_nama is None or kolom_kelas is None:
            kn, kk = _cari_kolom_header_siswa(row)
            if kn and kk:
                kolom_nama, kolom_kelas = kn, kk
            continue  # baris header (atau baris judul sebelum header) dilewati

        nama = row[kolom_nama - 1].value if kolom_nama - 1 < len(row) else None
        kelas = row[kolom_kelas - 1].value if kolom_kelas - 1 < len(row) else None
        nama = str(nama).strip() if nama is not None else ''
        kelas = str(kelas).strip() if kelas is not None else ''
        if nama and kelas:
            daftar_baru.append((nama, kelas))

    if kolom_nama is None or kolom_kelas is None:
        flash('Kolom "Nama Siswa" dan "Kelas" tidak ditemukan di file. Pastikan ada baris header dengan nama kolom tersebut.', 'danger')
        return redirect(url_for('admin_siswa'))

    if not daftar_baru:
        flash('Tidak ada baris data siswa yang terbaca dari file.', 'danger')
        return redirect(url_for('admin_siswa'))

    ditambahkan, dilewati = fs.add_siswa_bulk(daftar_baru)
    if ditambahkan:
        pesan = f'{ditambahkan} siswa baru berhasil diimpor.'
        if dilewati:
            pesan += f' {dilewati} baris dilewati karena datanya sudah ada.'
        flash(pesan, 'success')
    else:
        flash(f'Tidak ada siswa baru yang ditambahkan (semua {dilewati} baris sudah ada di database).', 'warning')

    return redirect(url_for('admin_siswa'))

@app.route('/admin/siswa', methods=['GET', 'POST'])
@login_required
def admin_siswa():
    if request.method == 'POST':
        nama = request.form.get('nama', '').strip()
        kelas = request.form.get('kelas', '').strip()
        if nama and kelas:
            fs.add_siswa(nama, kelas)
            flash('Siswa berhasil ditambahkan.', 'success')
        return redirect(url_for('admin_siswa', kelas=request.args.get('kelas', 'semua')))

    kelas_filter = request.args.get('kelas', 'semua')
    semua_siswa = fs.get_all_siswa()
    kelas_list = sorted({str(s.get('kelas', '')) for s in semua_siswa if s.get('kelas')},
                        key=lambda k: (len(k), k))
    if kelas_filter != 'semua':
        daftar_siswa = [s for s in semua_siswa if str(s.get('kelas', '')) == kelas_filter]
    else:
        daftar_siswa = semua_siswa
    return render_template('admin_siswa.html', daftar_siswa=daftar_siswa, kelas_list=kelas_list,
                           kelas_filter=kelas_filter, total=len(semua_siswa))


@app.route('/admin/siswa/export')
@login_required
def export_siswa():
    kelas = request.args.get('kelas', 'semua')
    rows = fs.get_all_siswa()
    if kelas != 'semua':
        rows = [s for s in rows if str(s.get('kelas', '')) == kelas]
    buf = xl.workbook_siswa(rows, kelas)
    nama = 'data_siswa' if kelas == 'semua' else f'data_siswa_kelas-{kelas}'
    return send_file(buf, mimetype=XLSX_MIME, as_attachment=True, download_name=f'{nama}.xlsx')


@app.route('/admin/guru', methods=['GET', 'POST'])
@login_required
def admin_guru():
    if request.method == 'POST':
        nama = request.form.get('nama', '').strip()
        kelas = request.form.get('kelas', '').strip()
        if nama and kelas:
            diganti = fs.set_guru(nama, kelas)
            if diganti:
                flash(f'Guru kelas {kelas} diperbarui menjadi {nama}.', 'success')
            else:
                flash('Guru kelas berhasil ditambahkan.', 'success')
        else:
            flash('Nama guru dan kelas wajib diisi.', 'danger')
        return redirect(url_for('admin_guru'))
    return render_template('admin_guru.html', daftar_guru=fs.get_all_guru(), kelas_list=fs.get_all_kelas())


@app.route('/admin/guru/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_guru(item_id):
    fs.delete_guru(item_id)
    flash('Data guru dihapus.', 'success')
    return redirect(url_for('admin_guru'))


@app.route('/admin/siswa/<item_id>/hapus', methods=['POST'])
@login_required
def hapus_siswa(item_id):
    fs.delete_siswa(item_id)
    flash('Siswa dihapus.', 'success')
    return redirect(url_for('admin_siswa', kelas=request.args.get('kelas', 'semua')))


# ---------------------------------------------------------------------------
# CLI: buat akun admin awal + data contoh
# ---------------------------------------------------------------------------

@app.cli.command('create-admin')
def create_admin_cmd():
    """Buat akun login admin. Contoh: flask create-admin"""
    username = input('Username admin: ').strip()
    password = input('Password admin: ').strip()
    nama = input('Nama tampilan admin [Admin]: ').strip() or 'Admin'
    ok, msg = fs.create_admin(username, password, nama)
    print(msg)


@app.cli.command('seed-data')
def seed_data_cmd():
    """Isi data contoh siswa supaya dropdown Kelas/Nama tidak kosong."""
    contoh = {
        '1': ['Nur Afifah Khairunisa', 'Alvian Rizki Rahmadani', 'Bagas Setiawan'],
        '2': ['Alvaro Risky Saputra', 'Arjuna Jagad Pradana', 'Abyan Nandana Shaquille'],
        '3': ['Athalla Hafiz Alfarizki', 'Citra Ayu Lestari'],
        '4': ['Alyara Orlin Parigi', 'Damar Wulan Sari'],
        '5': ['Aqila Zahwa Hanisa Zahin', 'Eka Putra Nugraha'],
        '6': ['Muhammad Trias Agristiyawan', 'Farah Nur Aini'],
    }
    existing = {(s['nama'], s['kelas']) for s in fs.get_all_siswa()}
    added = 0
    for kelas, siswa_list in contoh.items():
        for nama in siswa_list:
            if (nama, kelas) not in existing:
                fs.add_siswa(nama, kelas)
                added += 1
    print(f'{added} data contoh siswa berhasil ditambahkan.')


if __name__ == '__main__':
    app.run(debug=True)
