"""Общая часть заглушек: модули, которых нет на телефоне (keyboard, mouse, psutil, AppOpener).

Импорт проходит, а вызов функции кидает PcOnly: команда отвечает пользователю
«это работает только на ПК», вместо того чтобы молча сделать вид, что получилось.
"""


class PcOnly(RuntimeError):
    def __init__(self, what="Эта команда"):
        super().__init__(f"{what} работает только на ПК")


def make_getattr(module_name):
    def __getattr__(name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _fn(*_a, **_k):
            raise PcOnly(f"{module_name}.{name}")
        return _fn
    return __getattr__
