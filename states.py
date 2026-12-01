from aiogram.fsm.state import State, StatesGroup


class AddSt(StatesGroup):
    step = State()
    confirm = State()


class EditSt(StatesGroup):
    value = State()


class AdminSt(StatesGroup):
    search = State()
    add_admin = State()
    channel = State()


class BcSt(StatesGroup):
    target = State()
    msg = State()
    confirm = State()


class UserSt(StatesGroup):
    code = State()
    search = State()
