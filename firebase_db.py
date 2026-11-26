import firebase_admin
from firebase_admin import credentials, firestore

_db = None


def init_firebase(app):
    """Inisialisasi Firebase Admin SDK & Cloud Firestore client.
    Dipanggil sekali saat aplikasi Flask dibuat."""
    global _db

    cred_path = app.config['FIREBASE_CREDENTIALS_PATH']
    if not firebase_admin._apps:
        if not os_path_exists(cred_path):
            raise RuntimeError(
                f'File kredensial Firebase tidak ditemukan di: {cred_path}\n'
                'Unduh service account JSON dari Firebase Console '
                '(Project Settings > Service Accounts > Generate new private key), '
                'lalu simpan sesuai path di FIREBASE_CREDENTIALS_PATH pada .env'
            )
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred)

    _db = firestore.client()
    return _db


def os_path_exists(path):
    import os
    return os.path.exists(path)


def get_db():
    """Ambil instance Firestore client yang sudah diinisialisasi."""
    if _db is None:
        raise RuntimeError('Firebase belum diinisialisasi. Panggil init_firebase(app) terlebih dahulu.')
    return _db
