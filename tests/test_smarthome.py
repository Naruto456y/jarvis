"""Умный дом: поиск по именам, комнаты, группы, сценарии, статус. API подменён, ничего настоящего не переключается."""
import pytest

import commands
import core
import smarthome


def _light(i, name, aliases, room, on=True):
    return {
        "id": i, "name": name, "aliases": aliases, "type": "devices.types.light", "room": room,
        "capabilities": [
            {"type": "devices.capabilities.on_off", "state": {"instance": "on", "value": on}},
            {"type": "devices.capabilities.range", "parameters": {"instance": "brightness"},
             "state": {"instance": "brightness", "value": 75}},
            {"type": "devices.capabilities.color_setting",
             "parameters": {"temperature_k": {"min": 2700, "max": 6500}, "color_scene": {"scenes": [{"id": "sunset"}]}},
             "state": {"instance": "temperature_k", "value": 4000}},
        ],
    }


def _data():
    return {
        "rooms": [{"id": "r1", "name": "Моя комната"}, {"id": "r2", "name": "Комната систры \n"},
                  {"id": "r3", "name": "Зал"}],
        "devices": [
            {"id": "spk", "name": "Яндекс Лайт", "aliases": None, "type": "devices.types.smart_speaker",
             "room": "r1", "capabilities": [{"type": "devices.capabilities.audio_player"}]},   # aliases: null, как в API
            _light("a", "Саске", ["Светильник", "Шаринган", "Свет"], "r1"),
            _light("b", "Сакура", ["Лампа"], "r2", on=False),
            {"id": "tv", "name": "Яндекс ТВ", "aliases": None, "type": "devices.types.media_device.tv",
             "room": None, "capabilities": None},
        ],
        "groups": [{"id": "g", "name": "Верхний свет", "aliases": None, "devices": ["a", "b"], "capabilities": None}],
        "scenarios": [{"id": "s1", "name": "Я дома", "is_active": True},
                      {"id": "s2", "name": "Пора в школу", "is_active": False}],
    }


class FakeHome:
    def __init__(self):
        self._data = _data()
        self.sent = []
        self.ran = []

    def custom_action(self, cmds):
        self.sent.append(cmds)

    def refresh(self):
        return self

    def scenario(self, name):
        home = self

        class S:
            def run(self):
                home.ran.append(name)
        return S()


@pytest.fixture
def home(monkeypatch):
    h = FakeHome()
    monkeypatch.setattr(smarthome, "_home", h)
    monkeypatch.setattr(smarthome, "_stamp", 1e18)          # данные «свежие», сети нет
    return h


def _ids(h):
    return sorted(i for cmds in h.sent for i, _ in cmds)


def test_null_aliases_do_not_crash(home):
    assert commands.light_on("включи свет") == "Включаю Саске"        # раньше TypeError на «Яндекс Лайт»
    assert _ids(home) == ["a"]


def test_default_and_names(home):
    commands.light_off("выключи сакуру")
    assert _ids(home) == ["b"]
    commands.light_off("выключи свет в сазке")                        # ослышка GigaAM
    assert home.sent[-1][0][0] == "a"


def test_group_room_and_all(home):
    commands.light_on("включи верхний свет")
    assert _ids(home) == ["a", "b"]
    home.sent.clear()
    commands.light_off("погаси свет у сестры")
    assert _ids(home) == ["b"]
    home.sent.clear()
    commands.light_off("выключи свет в моей комнате")
    assert _ids(home) == ["a"]
    home.sent.clear()
    commands.light_off("выключи весь свет")
    assert _ids(home) == ["a", "b"]


def test_unknown_target_is_not_default(home):
    assert "Не нашёл" in commands.light_off("выключи свет в подвале")
    assert home.sent == []


def test_brightness_temperature_scene(home):
    assert commands.light_brightness("яркость 50 на саске") == "Яркость 50% на Саске"
    on, br = home.sent[-2][0][1][0], home.sent[-1][0][1][0]
    assert on["state"]["value"] is True and br["state"]["value"] == 50
    commands.light_warmth("тёплый свет")
    assert home.sent[-1][0][1][0]["state"] == {"instance": "temperature_k", "value": 2700}
    commands.light_temperature("цветовая температура 9000")           # за пределами лампы -> 6500
    assert home.sent[-1][0][1][0]["state"]["value"] == 6500
    commands.light_scene("включи сцену закат")
    assert home.sent[-1][0][1][0]["state"] == {"instance": "scene", "value": "sunset"}
    commands.light_relative("сделай свет ярче")
    assert home.sent[-1][0][1][0]["state"]["relative"] is True and home.sent[-1][0][1][0]["state"]["value"] == 20
    commands.light_relative("сделай потусклее")
    assert home.sent[-1][0][1][0]["state"]["value"] == -20


def test_unsupported_device(home):
    assert "так не умеет" in commands.light_on("включи яндекс тв")


def test_status_overview_lists(home):
    assert "Саске (моя комната): включён, яркость 75%" in commands.light_status("горит ли свет")
    assert commands.home_overview("что включено") == "Сейчас включено: Саске"
    assert "Я дома" in commands.scenario_list("какие сценарии")
    assert "Верхний свет" in commands.smarthome_list("список устройств")


def test_scenarios(home):
    assert commands.scenario_run("запусти сценарий я дома") == "Запускаю сценарий «Я дома»"
    assert home.ran == ["Я дома"]
    assert "выключен" in commands.scenario_run("запусти сценарий пора в школу")
    assert "Не нашёл" in commands.scenario_run("запусти сценарий марс")


def test_unavailable(monkeypatch):
    def boom(*a, **k):
        raise smarthome.SmartHomeUnavailable("сеть")
    monkeypatch.setattr(smarthome, "get_home", boom)
    assert "недоступен" in commands.light_on("включи свет")


@pytest.mark.parametrize("phrase,cmd", [
    ("включи свет", "light_on"), ("погаси свет у сестры", "light_off"), ("сделай свет ярче", "light_relative"),
    ("теплый свет", "light_warmth"), ("включи сцену закат", "light_scene"), ("что включено дома", "home_overview"),
    ("какие сценарии", "scenario_list"), ("запусти сценарий я дома", "scenario_run"),
    ("горит ли свет в зале", "light_status"), ("выключи сакуру", "light_off"),
])
def test_phrases(phrase, cmd):
    assert next(core._matching(phrase))["name"] == cmd
