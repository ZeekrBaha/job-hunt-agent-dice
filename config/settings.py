from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    llm_provider: str = "claude"

    resend_api_key: str = ""
    report_email_to: str = ""
    report_email_from: str = ""

    linkedin_email: str = ""
    linkedin_password: str = ""
    dice_email: str = ""
    dice_password: str = ""

    search_keywords: str = "QA Automation Engineer, SDET"
    search_locations: str = "Remote"
    min_match_score: float = 0.72
    auto_apply: bool = False
    max_applies_per_run: int = 0  # 0 = no cap

    resume_path: Path = Path("./resumes/resume.pdf")

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    phoenix_collector_endpoint: str = "http://localhost:6006"

    data_dir: Path = Path("./data")

    @property
    def keywords_list(self) -> list[str]:
        return [k.strip() for k in self.search_keywords.split(",") if k.strip()]

    @property
    def locations_list(self) -> list[str]:
        return [l.strip() for l in self.search_locations.split(",") if l.strip()]


settings = Settings()
