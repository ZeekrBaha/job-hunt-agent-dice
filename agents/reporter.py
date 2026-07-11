"""Daily email report via Resend. Jinja HTML template."""
from __future__ import annotations

from datetime import datetime
from jinja2 import Template
import resend

from agents.storage import Application, Job
from config import settings

TEMPLATE = Template(
    """
<!doctype html>
<html>
<body style="font-family: -apple-system, Segoe UI, Roboto, sans-serif; color:#222; max-width:720px; margin:auto;">
  <h2>Job-Hunt Daily Report — {{ date }}</h2>
  <p>Scraped <b>{{ scraped }}</b> jobs · Matched <b>{{ matched }}</b> · Applied <b>{{ applied }}</b></p>

  <h3>Top matches</h3>
  <table cellpadding="6" cellspacing="0" border="0" style="border-collapse:collapse; width:100%;">
    <thead style="background:#f4f4f5;">
      <tr><th align="left">Score</th><th align="left">Title</th><th align="left">Company</th><th align="left">Src</th><th align="left">Status</th></tr>
    </thead>
    <tbody>
    {% for row in rows %}
      <tr style="border-top:1px solid #eee;">
        <td>{{ '%.2f' % row.job.match_score }}</td>
        <td><a href="{{ row.job.url }}">{{ row.job.title }}</a></td>
        <td>{{ row.job.company }}</td>
        <td>{{ row.job.source }}</td>
        <td>{{ row.status }} — {{ row.message }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>

  <p style="color:#888; font-size:12px; margin-top:24px;">Auto-apply: {{ auto_apply }} · min score: {{ min_score }}</p>
</body>
</html>
"""
)


def send_report(
    jobs: list[Job],
    apps: list[Application],
    scraped: int,
    matched: int,
    applied: int,
) -> str | None:
    if not settings.resend_api_key or not settings.report_email_to:
        return None

    resend.api_key = settings.resend_api_key.get_secret_value()
    app_by_job = {a.job_id: a for a in apps}
    rows = [
        {
            "job": j,
            "status": app_by_job.get(j.id).status if app_by_job.get(j.id) else "-",
            "message": app_by_job.get(j.id).message if app_by_job.get(j.id) else "",
        }
        for j in jobs
    ]

    html = TEMPLATE.render(
        date=datetime.now().strftime("%Y-%m-%d"),
        rows=rows,
        scraped=scraped,
        matched=matched,
        applied=applied,
        auto_apply=settings.auto_apply,
        min_score=settings.min_match_score,
    )

    resp = resend.Emails.send(
        {
            "from": settings.report_email_from,
            "to": settings.report_email_to,
            "subject": f"Job-Hunt report — {datetime.now():%Y-%m-%d} — {matched} matches",
            "html": html,
        }
    )
    return resp.get("id") if isinstance(resp, dict) else None
