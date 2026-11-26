from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


PERASAAN_CHOICES = [
    ('Sangat Senang', '🤩'),
    ('Senang', '😊'),
    ('Biasa', '😐'),
    ('Sedih', '😢'),
    ('Marah', '😠'),
]


class AdminUser(UserMixin):
    """Wrapper ringan supaya dokumen Firestore koleksi 'admins' bisa
    dipakai oleh Flask-Login (yang mengharapkan objek, bukan dict)."""

    def __init__(self, doc_id, username, password_hash, nama='Admin'):
        self.id = doc_id
        self.username = username
        self.password_hash = password_hash
        self.nama = nama

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @staticmethod
    def hash_password(password):
        return generate_password_hash(password)

    @staticmethod
    def from_doc(doc):
        if doc is None or not doc.exists:
            return None
        data = doc.to_dict()
        return AdminUser(
            doc_id=doc.id,
            username=data.get('username'),
            password_hash=data.get('password_hash'),
            nama=data.get('nama', 'Admin'),
        )
