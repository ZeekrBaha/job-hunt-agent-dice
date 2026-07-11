from pathlib import Path
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4o-mini"
    llm_provider: str = "claude"

    resend_api_key: SecretStr = SecretStr("")
    report_email_to: str = ""
    report_email_from: str = ""

    linkedin_email: str = ""
    linkedin_password: SecretStr = SecretStr("")
    dice_email: str = ""
    dice_password: SecretStr = SecretStr("")

    search_keywords: str = "QA Automation Engineer, SDET"
    search_locations: str = "Remote"
    min_match_score: float = 0.72
    auto_apply: bool = False
    max_applies_per_run: int = 10  # 0 = no cap; keep a real default so AUTO_APPLY=true isn't unbounded

    resume_path: Path = Path("./resumes/resume.pdf")

    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_host: str = "https://cloud.langfuse.com"

    phoenix_collector_endpoint: str = "http://localhost:6006"

    data_dir: Path = Path("./data")

    @property
    def keywords_list(self) -> list[str]:
        return [k.strip() for k in self.search_keywords.split(",") if k.strip()]

    @property
    def locations_list(self) -> list[str]:
        return [loc.strip() for loc in self.search_locations.split(",") if loc.strip()]


settings = Settings()
