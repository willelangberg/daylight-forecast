import smtplib

import pytest

from daylight.mail import MailError, Recipient, build_email, load_recipients, parse_recipients, send

MESSAGE = "**Daylight forecast for Stockholm, week 51**\n\nSunrise 08:37.\n\nWeather data by Open-Meteo.com\n"
CREDENTIALS = {"GMAIL_ADDRESS": "sender@example.com", "GMAIL_APP_PASSWORD": "app-password"}


def test_parse_recipients_with_defaults_and_comments():
    text = """
    # people
    anna@example.com, Stockholm, sv
    ben@example.com            # defaults
    cleo@example.com, Umeå
    """
    assert parse_recipients(text) == [
        Recipient("anna@example.com", "Stockholm", "sv"),
        Recipient("ben@example.com", None, "en"),
        Recipient("cleo@example.com", "Umeå", "en"),
    ]


def test_bad_recipient_line_names_the_line():
    with pytest.raises(MailError, match="line 2"):
        parse_recipients("anna@example.com\nnot an address\n")


def test_environment_variable_wins_over_file(tmp_path):
    f = tmp_path / "recipients.txt"
    f.write_text("file@example.com\n", encoding="utf-8")
    assert load_recipients(f, {"DAYLIGHT_RECIPIENTS": "env@example.com, Malmö, sv"}) == [
        Recipient("env@example.com", "Malmö", "sv")
    ]
    assert load_recipients(f, {}) == [Recipient("file@example.com")]


def test_no_recipients_is_a_clear_error(tmp_path):
    with pytest.raises(MailError, match="recipients.example.txt"):
        load_recipients(tmp_path / "missing.txt", {})


def test_email_has_title_as_subject_and_plain_body():
    msg = build_email("sender@example.com", "anna@example.com", MESSAGE)
    assert msg["Subject"] == "Daylight forecast for Stockholm, week 51"
    assert msg["To"] == "anna@example.com"
    body = msg.get_content()
    assert "**" not in body and "Sunrise 08:37." in body and "Open-Meteo.com" in body


class FakeSMTP:
    instances = []

    def __init__(self, host, port, **kwargs):
        self.host, self.port, self.sent, self.login_args = host, port, [], None
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        self.login_args = (user, password)

    def send_message(self, msg):
        self.sent.append(msg)


def test_send_logs_in_once_and_sends_one_email_per_recipient():
    FakeSMTP.instances.clear()
    count = send([("a@example.com", MESSAGE), ("b@example.com", MESSAGE)], CREDENTIALS, FakeSMTP)
    smtp = FakeSMTP.instances[0]
    assert count == 2
    assert (smtp.host, smtp.port) == ("smtp.gmail.com", 465)
    assert smtp.login_args == ("sender@example.com", "app-password")
    assert [m["To"] for m in smtp.sent] == ["a@example.com", "b@example.com"]


def test_send_without_credentials_fails_before_connecting():
    FakeSMTP.instances.clear()
    with pytest.raises(MailError, match="GMAIL_ADDRESS and GMAIL_APP_PASSWORD"):
        send([("a@example.com", MESSAGE)], {}, FakeSMTP)
    assert not FakeSMTP.instances


def test_smtp_failure_becomes_mail_error():
    class Refusing(FakeSMTP):
        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")

    with pytest.raises(MailError, match="smtp.gmail.com failed"):
        send([("a@example.com", MESSAGE)], CREDENTIALS, Refusing)
