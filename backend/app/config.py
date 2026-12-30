"""Settings. Secrets have no default on purpose: the app stops at start-up if one is missing."""
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)
    redis_url: str = "redis://localhost:6379/0"
    bureau_url: str = "http://localhost:8090"
    mail_host: str = "localhost"
    mail_port: int = 1025
    mail_from: str = "loans@digitallending.example"
    storage_dir: Path = Path("storage")

    # Test mode loads sample data and opens the test tools and the practice bugs.
    test_mode: bool = False
    test_key: SecretStr | None = None
    seed_password: SecretStr | None = None

    @model_validator(mode="after")
    def test_mode_needs_its_secrets(self):
        if self.test_mode and not (self.test_key and self.test_key.get_secret_value()
                                   and self.seed_password and self.seed_password.get_secret_value()):
            raise ValueError("TEST_KEY and SEED_PASSWORD are needed when TEST_MODE is on. Run the setup script first.")
        return self


settings = Settings()

ZONE = ZoneInfo("Asia/Kolkata")
ANNUAL_RATE = Decimal("12")
MIN_AGE, MAX_AGE = 21, 60
MIN_INCOME = 25_000
MAX_EMI_SHARE = Decimal("40")
MIN_AMOUNT, MAX_AMOUNT = 50_000, 1_000_000
MIN_MONTHS, MAX_MONTHS = 6, 60
SCORE_PASS, SCORE_REJECT_BELOW = 700, 600
OFFICER_LIMIT = 500_000
OFFER_DAYS = 7
LATE_FEE = Decimal("500")
GRACE_DAYS = 3
CLOSURE_CHARGE_PERCENT = Decimal("2")
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 10_000
