from jarvis_shared.speech_text import split_sentences, to_speech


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


def test_punctuation_only_list_item_does_not_crash():
    assert to_speech("- ...") == ""


def test_money_with_scale_word():
    assert to_speech("It is $2.5 million.") == "It is two point five million dollars."


def test_money_keeps_trailing_comma():
    assert to_speech("It costs $12, sir.") == "It costs twelve dollars, sir."


def test_comma_separated_digits_stay_separate():
    assert to_speech("1,2,3") == "one,two,three"


def test_thousands_separator():
    assert to_speech("1,200 items") == "one thousand, two hundred items"


def test_percent():
    assert to_speech("50% done") == "fifty percent done"


def test_split_basic():
    assert split_sentences("Right away. Anything else, sir? Splendid!") == [
        "Right away.", "Anything else, sir?", "Splendid!"]


def test_split_keeps_abbreviations():
    assert split_sentences("Dr. Patel and Mr. Shah arrived. Mrs. Lee left, e.g. early. Fine.") == [
        "Dr. Patel and Mr. Shah arrived.", "Mrs. Lee left, e.g. early.", "Fine."]


def test_split_keeps_decimals_and_trailing():
    assert split_sentences("It is 3.5 miles away. Ms. Kim says so") == [
        "It is 3.5 miles away.", "Ms. Kim says so"]


def test_split_empty():
    assert split_sentences("  ") == []


def test_split_odd_start_does_not_crash():
    assert split_sentences("  . Odd start") == [".", "Odd start"]


def test_split_keeps_am_pm():
    assert split_sentences("Portraits are at 10 a.m. on Friday. Bring a hoodie.") == [
        "Portraits are at 10 a.m. on Friday.", "Bring a hoodie."]
