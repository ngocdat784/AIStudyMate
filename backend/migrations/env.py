
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import get_database_url, settings
from app.database.base import Base

# Import model để đăng ký metadata với SQLAlchemy.
from app.models import (  # noqa: F401
    AIAuditLog,
    Alert,
    AlertDelivery,
    AlertNotification,
    AlertRule,
    AlertStatusHistory,
    AuthSession,
    GovernedReport,
    GovernedReportEdit,
    GovernedReportVersion,
    HardwareAnalysisJob,
    HardwareTelemetryDataset,
    HardwareTelemetryRecord,
    IntegrationConnector,
    IntegrationSyncRun,
    AlertUserDepartment,
    AlertUserFactory,
    AlertUser,
    ApplicationSetting,
    AlertUserPlant,
    AnalysisHistory,
    ApiRateLimitBucket,
    Department,
    Factory,
    MonitoringDataset,
    Organization,
    PasswordResetToken,
    Plant,
    ProductionLine,
    UserActionAudit,
)


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not settings.DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL chưa được cấu hình trong file .env"
    )

database_url = get_database_url()

# Alembic sử dụng URL từ .env, không lấy mật khẩu từ alembic.ini.
config.set_main_option(
    "sqlalchemy.url",
    database_url.render_as_string(hide_password=False).replace("%", "%%"),
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
