"""
Base Django settings for Good Faith Record Management, shared by all environments.
"""

import sys
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = env("DJANGO_SECRET_KEY", default="django-insecure-change-me-in-production")

DEBUG = False

ALLOWED_HOSTS: list[str] = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "apps.accounts",
    "apps.core",
    "apps.catalog",
    "apps.audit",
    "apps.contracts",
    "apps.publishing",
    "apps.notifications",
    "apps.workflow",
    "apps.dam",
    "apps.zcore",
    "apps.repertoire",
    "apps.zamapi",
    "apps.payments",
    "apps.memberships",
    "apps.royalties",
    "apps.wipo",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.accounts.authentication.ExpiringTokenAuthentication",
        "apps.accounts.authentication.CheckedSessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "login": "20/min",
        "two_factor": "20/min",
    },
}

# Sign-in lifetime (absolute, from login). Staff sessions are shorter.
SESSION_MEMBER_DAYS = env.int("SESSION_MEMBER_DAYS", default=7)
SESSION_STAFF_HOURS = env.int("SESSION_STAFF_HOURS", default=12)

# Cap multipart uploads (royalty statements, contracts, DAM).
DATA_UPLOAD_MAX_MEMORY_SIZE = 26 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 26 * 1024 * 1024
GFRM_MAX_UPLOAD_BYTES = 25 * 1024 * 1024

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Cache (2FA pending tokens; use Redis in Docker via DJANGO_CACHE_URL)
_cache_url = env("DJANGO_CACHE_URL", default="")
if _cache_url:
    CACHES = {"default": env.cache("DJANGO_CACHE_URL")}
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    }

# Optional S3-compatible object storage (Cloudflare R2, AWS S3) for statement uploads
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="")
if AWS_STORAGE_BUCKET_NAME:
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
    AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
    AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")
    AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="auto")
    AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default="")
    AWS_S3_OBJECT_PARAMETERS = {"CacheControl": "max-age=86400"}
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = True

LABEL_API_ENABLED = True  # the unused record-label addresses (config/urls.py); prod.py closes them

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Celery
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE

# ---- ZAMCOPS ------------------------------------------------------------
from decimal import Decimal  # noqa: E402

PRIVATE_MEDIA_ROOT = env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media"))
UPLOAD_MAX_BYTES = {"document": 10 * 1024 * 1024, "image": 5 * 1024 * 1024, "audio": 40 * 1024 * 1024}
MALWARE_SCANNER = env("MALWARE_SCANNER", default="apps.zcore.uploads.no_scan")
PAYMENT_PROVIDER = env("PAYMENT_PROVIDER", default="apps.payments.providers.mock.MockProvider")
PAYMENT_WEBHOOK_SECRET = env("PAYMENT_WEBHOOK_SECRET", default="")
# Lenco: written by deploy/lenco-setup.sh. While PAYMENTS_LIVE is off, only the accounts in PAYMENT_TEST_EMAILS can pay.
LENCO_API_KEY = env("LENCO_API_KEY", default="")
LENCO_WEBHOOK_SECRET = env("LENCO_WEBHOOK_SECRET", default="")  # only if the Lenco dashboard shows a separate one
LENCO_API_URL = env("LENCO_API_URL", default="https://api.lenco.co/access/v2")
# The split: after each payment the service fee moves from the main account to the service fee account.
LENCO_MAIN_ACCOUNT = env("LENCO_MAIN_ACCOUNT", default="")
LENCO_FEE_ACCOUNT = env("LENCO_FEE_ACCOUNT", default="")
LENCO_SPLIT = env.bool("LENCO_SPLIT", default=False)
# Paying members from the main account: deploy/lenco-setup.sh payouts.
LENCO_PAYOUTS = env.bool("LENCO_PAYOUTS", default=False)
PAYOUT_DAILY_LIMIT = Decimal(env("PAYOUT_DAILY_LIMIT", default="0"))
# ZAMCOPS's own bank account, the only place the general manager can send money to: deploy/lenco-setup.sh bank.
ZAMCOPS_BANK_ID = env("ZAMCOPS_BANK_ID", default="")
ZAMCOPS_BANK_ACCOUNT = env("ZAMCOPS_BANK_ACCOUNT", default="")
PAYMENTS_LIVE = env.bool("PAYMENTS_LIVE", default=False)
PAYMENT_TEST_EMAILS = [e.strip().lower() for e in env("PAYMENT_TEST_EMAILS", default="").split(",") if e.strip()]
PAYMENT_CURRENCY = env("PAYMENT_CURRENCY", default="ZMW")
# Set on the server only. This repository is public: never write the real figures here, in tests or in a pull request.
SERVICE_FEE_MEMBER = Decimal(env("SERVICE_FEE_MEMBER", default="0"))
SERVICE_FEE_PUBLISHER_YEAR = Decimal(env("SERVICE_FEE_PUBLISHER_YEAR", default="0"))
SERVICE_FEE_SONG_BLOCK = Decimal(env("SERVICE_FEE_SONG_BLOCK", default="0"))
SERVICE_FEE_PAYOUT_PERCENT = Decimal(env("SERVICE_FEE_PAYOUT_PERCENT", default="0"))
ISWC_BILLING_APPROVED = env("ISWC_BILLING_APPROVED", default="") == "1"
MEMBERSHIP_GRACE_DAYS = int(env("MEMBERSHIP_GRACE_DAYS", default="30"))
MEMBERSHIP_TERM_MONTHS = int(env("MEMBERSHIP_TERM_MONTHS", default="12"))
# Registration paywall: the registration/activation fee is non-refundable, and registration (fee paid + a first work approved) must be completed in this window.
REGISTRATION_WINDOW_MONTHS = int(env("REGISTRATION_WINDOW_MONTHS", default="3"))
# The first approved work makes an applicant a candidate; a candidate becomes a full member this many years later.
CANDIDATE_YEARS = int(env("CANDIDATE_YEARS", default="3"))
PRIVACY_NOTICE_VERSION = env("PRIVACY_NOTICE_VERSION", default="2026-01")
MOCK_PROVIDER_ENABLED = env.bool("MOCK_PROVIDER_ENABLED", default=False)
PASSWORD_RESET_TIMEOUT = 3 * 86400  # how long a new officer's invitation link works (accounts.staff_invites)
PUBLIC_SITE_URL = env("PUBLIC_SITE_URL", default="http://localhost:3020")

STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", default="")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", default="")

# Run tasks synchronously under `manage.py test` / pytest so tests don't need a live broker.
if sys.argv[1:2] == ["test"] or "pytest" in sys.modules:
    MOCK_PROVIDER_ENABLED = True
    SERVICE_FEE_MEMBER, SERVICE_FEE_PUBLISHER_YEAR, SERVICE_FEE_SONG_BLOCK = Decimal("3.00"), Decimal("40.00"), Decimal("4.00")  # made-up test figures
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# Private storage for identity documents, agreements and audio: no URL, ever (see apps.zcore.storage).
STORAGES = {**globals().get("STORAGES", {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}), "private": {"BACKEND": "apps.zcore.storage.PrivateStorage"}}

# WIPO Connect (read-only link). Empty = not connected.
WIPO_DB_URL = env("WIPO_DB_URL", default="")
WIPO_SOCIETY_CODE = env("WIPO_SOCIETY_CODE", default="133")  # ZAMCOPS in WIPO Connect's cmo table
WIPO_SOCIETY_IDS = [int(x) for x in env("WIPO_SOCIETY_IDS", default="").split(",") if x.strip()]
WIPO_WRITE_ENABLED = env.bool("WIPO_WRITE_ENABLED", default=False)  # officer edits go straight into WIPO Connect
WIPO_STATEMENT_STATUSES = env.list("WIPO_STATEMENT_STATUSES", default=["CLOSED"])
WIPO_TITLE_SQL = env("WIPO_TITLE_SQL", default="SELECT fk_work, description FROM title WHERE fk_work IN ({ids}) ORDER BY fk_work, (fk_type = (SELECT m.fk_type FROM title m GROUP BY m.fk_type ORDER BY COUNT(*) DESC LIMIT 1)) DESC, id_title")

# Email (one-time codes for members opening their account with an IPI number or WIPO ID). Set EMAIL_HOST and the rest in .env;
# without EMAIL_HOST, mail is printed to the log instead of sent.
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="ZAMCOPS <no-reply@zamcopsportal.org>")
EMAIL_TIMEOUT = 20
EMAIL_REPLY_TO = env("EMAIL_REPLY_TO", default="info@zamcops.org")  # where a member's answer to a mailing goes
EMAIL_DAILY_LIMIT = env.int("EMAIL_DAILY_LIMIT", default=300)  # what the provider's plan allows a day; 0 = no daily limit
LOGIN_EMAIL_CODES = env.bool("LOGIN_EMAIL_CODES", default=True)  # members confirm a new phone or computer with an emailed code; turn off only if email is down
EMAIL_PER_SECOND = env.int("EMAIL_PER_SECOND", default=8)  # bulk sending speed; Resend refuses more than 10 a second
