import re
from aiogram import Router, F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery
import config
import database as db
from keyboards.user_kb import menu_kb, MENU
from states.states import UserSt
from utils.helpers import render, send_card
from utils.viewers import (movie_view, series_view, catalog_view, list_view, open_item, send_movie_video,
                           send_episode)

router = Router()
ABOUT = ("â„¹ï¸ <b>Kino bot</b>\n\nBu bot orqali kino va seriallarni kod yoki katalog orqali topib, "
         "to'g'ridan-to'g'ri Telegramda ko'rishingiz mumkin.\n\nðŸ”Ž Kino kodini yuboring â€” video darrov chiqadi.")


# ---------- menyu tugmalari ----------
@router.message(F.text == MENU["code"])
async def ask_code(m: Message, state: FSMContext):
    await state.set_state(UserSt.code)
    await m.answer("ðŸ”Ž Kino yoki serial <b>kodini</b> (yoki nomini) yuboring:")


@router.message(F.text == MENU["cat"])
async def cat_m(m: Message, state: FSMContext):
    await state.clear()
    t, kb = catalog_view("m", 0)
    await m.answer(t, reply_markup=kb)


@router.message(F.text == MENU["ser"])
async def cat_s(m: Message, state: FSMContext):
    await state.clear()
    t, kb = catalog_view("s", 0)
    await m.answer(t, reply_markup=kb)


@router.message(F.text == MENU["new"])
async def newest(m: Message, state: FSMContext):
    await state.clear()
    rows, _ = db.all_content(0, 10)
    t, kb = list_view("ðŸ†• Yangi qo'shilganlar", rows)
    await m.answer(t, reply_markup=kb)


@router.message(F.text == MENU["pop"])
async def popular(m: Message, state: FSMContext):
    await state.clear()
    t, kb = list_view("ðŸ”¥ Mashhur kinolar", db.popular_movies(10))
    await m.answer(t, reply_markup=kb)


@router.message(F.text == MENU["about"])
async def about(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(db.get_setting("about", ABOUT))


# ---------- kod / nom bo'yicha qidirish ----------
@router.message(F.text, StateFilter(UserSt.search))
async def do_search(m: Message, state: FSMContext):
    k = (await state.get_data()).get("k")
    await state.clear()
    rows = db.search(m.text, k) if len(m.text.strip()) >= 1 else []
    t, kb = list_view(f"ðŸ” Natijalar: {m.text[:40]}", rows)
    await m.answer(t, reply_markup=kb)


@router.message(F.text, ~F.text.startswith("/"), StateFilter(None, UserSt.code))
async def by_code(m: Message, state: FSMContext):
    text = m.text.strip()
    f = db.find_code(text)
    if f:
        await state.clear()
        await open_item(m.bot, m.chat.id, m.from_user.id, f[0], f[1])
        return
    rows = db.search(text) if len(text) >= 2 else []
    if rows:
        await state.clear()
        t, kb = list_view(f"ðŸ” Â«{text[:40]}Â» bo'yicha natijalar", rows)
        await m.answer(t, reply_markup=kb)
    else:
        await m.answer("âŒ Bunday kod yoki nom topilmadi. Kodni tekshirib, qayta yuboring.")


# ---------- callbacklar ----------
@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer()


@router.callback_query(F.data == "home")
async def home(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    try:
        await cb.message.delete()
    except Exception:
        pass
    await cb.bot.send_message(cb.message.chat.id, "ðŸ  Bosh menyu", reply_markup=menu_kb(db.is_admin(cb.from_user.id)))


@router.callback_query(F.data.startswith("cat:"))
async def cat_page(cb: CallbackQuery):
    _, k, page = cb.data.split(":")
    t, kb = catalog_view(k, int(page))
    await cb.answer()
    await render(cb, t, kb)


@router.callback_query(F.data.startswith("cats:"))
async def cat_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(UserSt.search)
    await state.update_data(k=cb.data.split(":")[1])
    await cb.answer()
    await cb.message.answer("ðŸ” Qidirilayotgan nomni yoki kodni yozing:")


@router.callback_query(F.data.startswith("mv:"))
async def show_movie(cb: CallbackQuery):
    m = db.get_item("m", int(cb.data.split(":")[1]))
    if not m:
        return await cb.answer("Kino topilmadi", show_alert=True)
    t, p, kb = movie_view(m)
    await cb.answer()
    await render(cb, t, kb, p)


@router.callback_query(F.data.startswith("watch:"))
async def watch(cb: CallbackQuery):
    m = db.get_item("m", int(cb.data.split(":")[1]))
    if not m:
        return await cb.answer("Kino topilmadi", show_alert=True)
    await cb.answer("ðŸŽ¬ Yuborilmoqda...")
    await send_movie_video(cb.bot, cb.message.chat.id, cb.from_user.id, m)


@router.callback_query(F.data.startswith("sr:"))
async def show_series(cb: CallbackQuery):
    s = db.get_item("s", int(cb.data.split(":")[1]))
    if not s:
        return await cb.answer("Serial topilmadi", show_alert=True)
    t, p, kb = series_view(s)
    await cb.answer()
    await render(cb, t, kb, p)


@router.callback_query(F.data.startswith("sp:"))
async def series_page(cb: CallbackQuery):
    _, sid, page = cb.data.split(":")
    s = db.get_item("s", int(sid))
    if not s:
        return await cb.answer("Serial topilmadi", show_alert=True)
    t, p, kb = series_view(s, int(page))
    await cb.answer()
    await render(cb, t, kb, p, keep_photo=True)


@router.callback_query(F.data.startswith("ep:"))
async def episode(cb: CallbackQuery):
    ep = db.get_item("e", int(cb.data.split(":")[1]))
    if not ep:
        return await cb.answer("Qism topilmadi", show_alert=True)
    await cb.answer("ðŸŽž Yuborilmoqda...")
    await send_episode(cb.bot, cb.message.chat.id, cb.from_user.id, ep)


@router.callback_query()
async def fallback(cb: CallbackQuery):
    await cb.answer("â›” Ruxsat yo'q yoki tugma eskirgan.", show_alert=True)
