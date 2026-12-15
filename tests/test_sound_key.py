"""Слова, где GigaAM смешал русские и латинские буквы: узнаём по звучанию. Примеры — из живого лога."""
import pytest

from nlu import fix_mixed_script, sound_key


@pytest.mark.parametrize("heard", ["юoutube", "юuтube", "юouтuбe", "юouтube", "туb", "ютub", "tуb", "юuтуb", "юouтub", "youтube"])
def test_youtube_in_any_letters(heard):
    assert fix_mixed_script(f"открой {heard}") == "открой youtube"


@pytest.mark.parametrize("heard, name", [
    ("вhaтsapp", "ватсап"), ("whaтсаpп", "ватсап"), ("ватсapп", "ватсап"), ("selfиe", "селфи"), ("еlфи", "селфи"),
    ("broуser", "браузер"), ("cloуd", "клод"), ("kloуd", "клод"), ("bлутuot", "блютуз"), ("стоp", "стоп"),
    ("telegrаm", "telegram")])
def test_known_names_by_sound(heard, name):
    assert fix_mixed_script(heard) == name


@pytest.mark.parametrize("text", ["тут", "туб", "открой тут", "youtube", "привет world", "сон", "клуб"])
def test_pure_words_untouched(text):
    assert fix_mixed_script(text) == text


def test_unknown_mixed_word_keeps_old_rule():
    assert fix_mixed_script("музыкy") == "музыку" and fix_mixed_script("ruтube") == "rutube"


def test_same_sound_same_key():
    assert sound_key("ютуб") == sound_key("youtube") == sound_key("юouтub")
    assert sound_key("ватсап") == sound_key("whatsapp")


@pytest.mark.parametrize("heard, fixed", [
    ("открой клодкот", "открой клод код"), ("открой кодкот", "открой клод код"), ("открой кино поиск", "открой кинопоиск"),
    ("открой sкотт", "открой vs код"), ("закрыв вкладку", "закрой вкладку"), ("нажми нтер", "нажми энтер"),
    ("выключи bluetoot", "выключи блютуз"), ("запусти доoту", "запусти доту"), ("режим не беспокой", "режим не беспокоить")])
def test_misheard_phrases(heard, fixed):
    assert fix_mixed_script(heard) == fixed


@pytest.mark.parametrize("text", ["открой вс код", "открой vs кот", "найди кота", "открой код", "скот пасётся",
                                  "закрыв дверь он ушёл", "меня не беспокоит"])
def test_misheard_rules_do_not_touch_normal_phrases(text):
    assert fix_mixed_script(text) == text


@pytest.mark.parametrize("raw, words", [
    ("Сколько будет 2+2?", "сколько будет 2 плюс 2"), ("Сколько будет 1 000- 7?", "сколько будет 1000 минус 7"),
    ("Сколько будет$100 в рублях?", "сколько будет 100 долларов в рублях"), ("Громкость 70%.", "громкость 70 процентов"),
    ("Найди iPhone 5-6", "найди iphone 5-6"), ("Напомни в 18:30", "напомни в 18 30")])
def test_signs_from_gigaam_become_words(raw, words):
    from voice.gigaam_recognizer import normalize
    assert normalize(raw) == words


def test_tiktok_and_max_open_sites():
    import commands
    assert commands._closest_site("тик тик")[0] == "TikTok" and commands._closest_site("макс")[0] == "MAX"
    assert commands._closest_site("зюзюблик") is None
