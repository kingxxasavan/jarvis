from jarvis_shared.redact import redact


def test_redacts_one_time_code_with_dash():
    assert redact("Your Discord code is 482-913") == "Your Discord code is [redacted]"


def test_redacts_code_with_colon_and_space_split():
    assert redact("Your verification code: 4829 13") == "Your verification code: [redacted]"


def test_redacts_nvapi_key():
    assert redact("my key is nvapi-AbC123xyz987LongKeyValue000") == "my key is [redacted]"


def test_redacts_password_value():
    assert redact("password is hunter2") == "password is [redacted]"


def test_redacts_long_hex_run():
    assert redact("token " + "a1b2c3d4" * 4 + " end") == "token [redacted] end"


def test_redacts_sk_and_ghp_tokens():
    assert redact("use sk-abcdef123456 now") == "use [redacted] now"
    assert redact("use ghp_abcdef123456 now") == "use [redacted] now"


def test_keeps_date_and_time():
    assert redact("the essay is due at 11 on 16 Dec 2026") == "the essay is due at 11 on 16 Dec 2026"


def test_keeps_money():
    assert redact("renewal is $89.99") == "renewal is $89.99"


def test_keeps_call_time():
    assert redact("call me at 3:30") == "call me at 3:30"


def test_redacts_password_is_colon():
    assert redact("password is: hunter2") == "password is: [redacted]"


def test_redacts_quoted_multiword_password():
    assert redact('password is "my secret phrase"') == "password is [redacted]"
