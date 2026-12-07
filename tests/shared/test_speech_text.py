from jarvis_shared.speech_text import to_speech


def test_money():
    assert to_speech("Renewal is $89.99.") == "Renewal is eighty-nine dollars and ninety-nine cents."


def test_money_whole():
    assert to_speech("It costs $12.") == "It costs twelve dollars."


def test_decimal():
    assert to_speech("You have 3.5 hours.") == "You have three point five hours."


def test_time_minutes():
    assert to_speech("Leave at 6:42 am.") == "Leave at six forty-two am."


def test_time_oh():
    assert to_speech("Leave at 6:05 am.") == "Leave at six oh five am."


def test_time_oclock():
    assert to_speech("Leave at 6:00 pm.") == "Leave at six o'clock pm."


def test_integer():
    assert to_speech("You have 42 mails.") == "You have forty-two mails."


def test_url():
    assert to_speech("Open https://arkia.buzz/admin") == "Open the link"


def test_list_three():
    assert to_speech("- trash\n- laundry\n- water") == "Trash, laundry, and water."


def test_list_two_and_one():
    assert to_speech("* tea\n* toast") == "Tea and toast."
    assert to_speech("1. tea") == "Tea."


def test_no_special_chars():
    out = to_speech("**Done.** Saved to `C:\\x\\y.md` and ./run.sh # ok")
    assert not set(out) & set("/\\`*#")
