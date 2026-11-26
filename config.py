import os
from dotenv import load_dotenv

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'ganti-secret-key-ini-sebelum-production')

    # ---- Firebase / Cloud Firestore ----
    # Path ke file service account JSON yang diunduh dari Firebase Console
    # (Project Settings > Service Accounts > Generate new private key)
    FIREBASE_CREDENTIALS_PATH = os.environ.get(
        'FIREBASE_CREDENTIALS_PATH',
        os.path.join(basedir, 'firebase-credentials.json')
    )

    # ---- Fonnte WhatsApp API (https://fonnte.com) ----
    FONNTE_TOKEN = os.environ.get('FONNTE_TOKEN', 'token')
    ADMIN_WA_NUMBER = os.environ.get('ADMIN_WA_NUMBER', '6282264472677')  # contoh: 6281234567890
    FONNTE_ENABLED = os.environ.get('FONNTE_ENABLED', 'true').lower() == 'true'

    SCHOOL_NAME = os.environ.get('SCHOOL_NAME', 'SDN Nongkodono')
