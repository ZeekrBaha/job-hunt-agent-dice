from agents.applier import resolve_dice_apply_confirmation


def _confirm(**overrides):
    defaults = dict(
        banner_found=False,
        current_url="https://www.dice.com/wizard/abc",
        url_before_submit="https://www.dice.com/wizard/abc",
        applied_button_found=False,
        submit_button_present=True,
        page_text="",
    )
    defaults.update(overrides)
    return resolve_dice_apply_confirmation(**defaults)


def test_confirmed_when_success_banner_appears():
    status, msg = _confirm(banner_found=True)
    assert status == "applied"
    assert "confirmed" in msg


def test_confirmed_when_url_changes_away_from_wizard():
    status, msg = _confirm(
        current_url="https://www.dice.com/job/abc?ref=applied",
        url_before_submit="https://www.dice.com/wizard/abc",
    )
    assert status == "applied"
    assert "url changed" in msg


def test_confirmed_when_apply_button_shows_applied():
    status, msg = _confirm(applied_button_found=True)
    assert status == "applied"
    assert "Applied" in msg


def test_confirmed_when_submit_button_disappears():
    status, msg = _confirm(submit_button_present=False)
    assert status == "applied"
    assert "disappeared" in msg


def test_confirmed_when_page_text_contains_success_phrase():
    status, msg = _confirm(page_text="Thanks for applying! We'll be in touch.")
    assert status == "applied"
    assert "page text" in msg


def test_page_text_match_is_case_insensitive():
    status, _ = _confirm(page_text="APPLICATION SUBMITTED successfully")
    assert status == "applied"


def test_unconfirmed_when_no_signal_matches():
    # This is the bug the repo engineering review flagged: an unconfirmed
    # submission was previously reported as "applied", inflating the
    # applied_count metric with submissions that were never verified.
    status, msg = _confirm()
    assert status == "applied_unconfirmed"
    assert "unconfirmed" in msg


def test_unconfirmed_is_distinct_from_applied():
    status, _ = _confirm()
    assert status != "applied"
