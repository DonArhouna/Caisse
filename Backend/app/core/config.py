from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Caisse POS"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    debug: bool = True

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    # Port publié sur l'hôte (docker-compose). Le port interne du conteneur reste 8000.
    api_port: int = 8000
    workers: int = 2
    log_level: str = "INFO"
    log_format: str = "json"

    # Sécurité
    secret_key: str
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    password_hash_algorithm: str = "argon2"

    # Argon2 — paramètres configurables (correspondent à argon2-cffi)
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536  # 64 MiB
    argon2_parallelism: int = 4
    argon2_hash_len: int = 32
    argon2_salt_len: int = 16
    argon2_type: str = "ID"

    # Cookies : le refresh token n'est jamais exposé au JavaScript (HttpOnly).
    refresh_cookie_name: str = "caisse_refresh"
    refresh_cookie_secure: bool = False  # True obligatoire en production (HTTPS)
    refresh_cookie_samesite: str = "lax"

    # Authentification : verrouillage et limitation de débit
    max_failed_login_attempts: int = 5
    lockout_minutes: int = 15
    login_rate_limit_attempts: int = 10
    login_rate_limit_window_seconds: int = 60
    login_rate_limit_prefix: str = "rate:login:"
    password_reset_token_expire_minutes: int = 30
    password_min_length: int = 8

    # Base de données (URL complète pour SQLAlchemy async)
    # `DATABASE_URL` : rôle applicatif `casse_app` (API et worker arq).
    database_url: str
    # `MIGRATION_DATABASE_URL` : rôle propriétaire (Alembic, seed, scripts).
    # Si absente, on retombe sur `database_url` (compatibilité).
    migration_database_url: str | None = None

    # Le nom d'utilisateur / mot de passe de l'utilisateur DB (scripts d'init)
    postgres_user: str = "casse_user"
    postgres_password: str = "casse_pass"
    postgres_db: str = "casse_pos"

    # Redis (ARQ)
    redis_url: str = "redis://redis:6379/0"
    arq_redis_url: str = "redis://redis:6379/0"

    # Uploads / stockage
    upload_dir: str = "/app/uploads"
    upload_url_prefix: str = "/media"
    allowed_image_mime_types: str = "image/jpeg,image/png,image/webp"
    max_upload_size_mb: int = 10
    image_max_width: int = 1600
    image_max_height: int = 1600
    image_thumbnail_size: int = 320
    image_quality: int = 85
    # Protection « decompression bomb » : au-delà, Pillow refuse le décodage.
    image_max_pixels: int = 40_000_000

    # Imports tabulaires : taille et nombre de lignes maximaux (anti-DoS).
    import_max_rows: int = 5_000

    # Jobs d'arrière-plan : durée de vie des fichiers produits.
    jobs_ttl_hours: int = 24

    # Catalogue : codes-barres et étiquettes
    barcode_default_prefix: str = "20"  # préfixe EAN-13 interne (surchargé par société)
    labels_async_threshold: int = 200  # au-delà : génération en arrière-plan (arq)

    # CORS
    allowed_origins: str = "http://localhost:5173,http://localhost:3000"

    # Sage
    sage_sync_enabled: bool = False
    sage_default_journal_code: str = "VT"

    # Achats : autoriser une réception au-delà du restant dû (désactivé par défaut).
    allow_over_receipt: bool = False

    # Seed (super-admin + packs de configuration) — jamais de valeurs en dur dans le code.
    superadmin_email: str | None = None
    superadmin_password: str | None = None
    superadmin_full_name: str = "Super administrateur"
    seed_packs: str = "xof_tva18"
    seed_company_code: str = "DEMO"
    seed_company_name: str = "Société de démonstration"

    @property
    def migration_url(self) -> str:
        return self.migration_database_url or self.database_url

    @property
    def allowed_image_mime_types_list(self) -> list[str]:
        return [m.strip().lower() for m in self.allowed_image_mime_types.split(",") if m.strip()]

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def seed_packs_list(self) -> list[str]:
        return [p.strip() for p in self.seed_packs.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
