from app.agents.services.session_title import session_needs_title, title_from_message


def test_blank_and_placeholder_titles_need_a_name():
    assert session_needs_title(None, 100) is True
    assert session_needs_title("   ", 100) is True
    assert session_needs_title("New Conversation", 100) is True
    assert session_needs_title("Session #100", 100) is True
    assert session_needs_title("Permit auto-expiry", 100) is False


def test_title_uses_the_first_line_and_stops_at_80_characters():
    text = "Expire submitted permits\nwhen valid_to has passed"
    assert title_from_message(text) == "Expire submitted permits when valid_to has passed"
    assert len(title_from_message("x" * 120)) == 80
