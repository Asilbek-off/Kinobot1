from html import escape as e
import asyncio, logging
from aiogram import Router, F
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton as B, InlineKeyboardMarkup as M
import config
import database as db
from keyboards.admin_kb import btn, kb, cancel_kb, panel_kb, back_panel
from keyboards.user_kb import nav_row, pages_of
from states.states import AddSt, EditSt, AdminSt, BcSt
from utils.fields import FIELDS, SHORT, cols
from utils.filters import IsAdmin
from utils.helpers import render, send_card, send_file, parse_field, blank, bot_username, get_channel, check_channel
from utils.texts import card, episode_text, cut

log = logging.getLogger(__name__)
router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
_tasks = set()
TITLE = {"m": "Kino qo'shish", "s": "Serial qo'shish", "e": "Qism qo'shish"}
ICON = {"m": "ðŸŽ¬", "s": "ðŸ“º", "e": "ðŸŽž"}

# ==================== KONTENT QO'SHISH / TAHRIRLASH ====================
@router.callback_query(F.data == "cancel")
async def cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer("Bekor qilindi")
    await render(cb, "ðŸ›  <b>Admin panel</b>", panel_kb())


@router.callback_query(F.data == "ap")
async def panel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    await render(cb, "ðŸ›  <b>Admin panel</b>", panel_kb())


async def prompt(bot, chat_id, state):
    d = await state.get_data()
    kind, idx = d["kind"], d["idx"]
    key, label, typ, opt, _ = FIELDS[kind][idx]
    rows = []
    if typ == "code":
        rows.append([btn(f"ðŸ¤– Avto kod ({db.next_code()})", "auto")])
    if typ == "num":
        rows.append([btn(f"ðŸ¤– Avto ({db.next_episode_number(d['series_id'])})", "auto")])
    if opt:
        rows.append([btn("â­ O'tkazib yuborish", "skip")])
    nav = []
    if d.get("editing"):
        nav.append(btn("â†©ï¸ Tekshiruvga qaytish", "tocnf"))
    elif idx > 0:
        nav.append(btn("â¬…ï¸ Orqaga", "back"))
    nav.append(btn("âŒ Bekor qilish", "cancel"))
    rows.append(nav)
    extra = ""
    if kind == "e":
        s = db.get_item("s", d["series_id"])
        extra = f"\nðŸ“º Serial: <b>{e(s['title'])}</b>"
    await bot.send_message(chat_id, f"<b>{TITLE[kind]}</b> â€” {idx + 1}/{len(FIELDS[kind])}{extra}\n\n{label}:", reply_markup=kb(*rows))


async def preview(bot, chat_id, state):
    d = await state.get_data()
    kind, vals = d["kind"], d["vals"]
    if kind == "e":
        s = db.get_item("s", d["series_id"])
        text, poster = episode_text(s, vals), s["poster"]
    else:
        text, poster = card(kind, vals), vals.get("poster")
    if "file_id" in vals:
        text += "\n\nðŸŽ¥ Video: âœ… yuklangan"
    await state.set_state(AddSt.confirm)
    await send_card(bot, chat_id, "ðŸ“ <b>Tekshiring:</b>\n\n" + text, poster,
                    kb([btn("âœ… Saqlash", "save")], [btn("âœï¸ Tahrirlash", "editmenu")], [btn("âŒ Bekor qilish", "cancel")]))


async def store(bot, chat_id, state, part):
    d = await state.get_data()
    vals = d["vals"]
    vals.update(part)
    idx = d["idx"] + 1
    if d.get("editing") or idx >= len(FIELDS[d["kind"]]):
        await state.update_data(vals=vals, editing=False)
        await preview(bot, chat_id, state)
    else:
        await state.update_data(vals=vals, idx=idx)
        await prompt(bot, chat_id, state)


def cur_key(d):
    return FIELDS[d["kind"]][d["idx"]][0]


@router.callback_query(F.data.startswith("add:"))
async def add_start(cb: CallbackQuery, state: FSMContext):
    p = cb.data.split(":")
    data = dict(kind=p[1], idx=0, vals={}, editing=False)
    if p[1] == "e":
        if not db.get_item("s", int(p[2])):
            return await cb.answer("Serial topilmadi", show_alert=True)
        data["series_id"] = int(p[2])
    await state.clear()
    await state.set_state(AddSt.step)
    await state.update_data(**data)
    await cb.answer()
    await prompt(cb.bot, cb.message.chat.id, state)


@router.message(AddSt.step)
async def add_input(m: Message, state: FSMContext):
    d = await state.get_data()
    try:
        part = await parse_field(d["kind"], cur_key(d), m, {"series_id": d.get("series_id")})
    except ValueError as ex:
        return await m.answer(f"âš ï¸ {ex}")
    await store(m.bot, m.chat.id, state, part)


@router.callback_query(AddSt.step, F.data == "auto")
async def add_auto(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    key = cur_key(d)
    part = {"code": db.next_code()} if key == "code" else {"number": db.next_episode_number(d["series_id"])}
    await cb.answer()
    await store(cb.bot, cb.message.chat.id, state, part)


@router.callback_query(AddSt.step, F.data == "skip")
async def add_skip(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    key, _, _, opt, _ = FIELDS[d["kind"]][d["idx"]]
    if not opt:
        return await cb.answer("Bu maydon majburiy", show_alert=True)
    await cb.answer()
    await store(cb.bot, cb.message.chat.id, state, blank(d["kind"], key))


@router.callback_query(AddSt.step, F.data == "back")
async def add_back(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.update_data(idx=max(0, d["idx"] - 1))
    await cb.answer()
    await prompt(cb.bot, cb.message.chat.id, state)


@router.callback_query(AddSt.step, F.data == "tocnf")
async def to_confirm(cb: CallbackQuery, state: FSMContext):
    await state.update_data(editing=False)
    await cb.answer()
    await preview(cb.bot, cb.message.chat.id, state)


@router.callback_query(AddSt.confirm, F.data == "editmenu")
async def edit_menu(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    btns = [btn("âœï¸ " + SHORT[f[0]], f"ed:{i}") for i, f in enumerate(FIELDS[d["kind"]])]
    rows = [btns[i:i + 3] for i in range(0, len(btns), 3)]
    rows.append([btn("â†©ï¸ Tekshiruvga qaytish", "tocnf2")])
    await cb.answer()
    await cb.message.answer("Qaysi maydonni o'zgartiramiz?", reply_markup=kb(*rows))


@router.callback_query(AddSt.confirm, F.data == "tocnf2")
async def to_confirm2(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    await preview(cb.bot, cb.message.chat.id, state)


@router.callback_query(AddSt.confirm, F.data.startswith("ed:"))
async def edit_pick(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AddSt.step)
    await state.update_data(idx=int(cb.data.split(":")[1]), editing=True)
    await cb.answer()
    await prompt(cb.bot, cb.message.chat.id, state)


@router.callback_query(AddSt.confirm, F.data == "save")
async def save(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    kind, vals = d["kind"], dict(d["vals"])
    try:
        if kind == "e":
            vals["series_id"] = d["series_id"]
            if db.episode_number_taken(d["series_id"], vals["number"]):
                raise ValueError("Bu raqamli qism allaqachon bor. Raqamni o'zgartiring.")
            vals.setdefault("title", "")
        elif db.code_taken(vals["code"]):
            raise ValueError("Bu kod band bo'lib qoldi. Kodni o'zgartiring.")
        iid = db.add_item(kind, vals)
    except ValueError as ex:
        await cb.answer(str(ex), show_alert=True)
        await state.set_state(AddSt.step)
        await state.update_data(idx=0, editing=True)
        return await prompt(cb.bot, cb.message.chat.id, state)
    except Exception as ex:
        await cb.answer(f"Saqlashda xato: {ex}", show_alert=True)
        return
    await state.clear()
    await cb.answer("âœ… Saqlandi")
    await cb.message.answer("âœ… <b>Muvaffaqiyatli saqlandi!</b>")
    text, poster, k = manage_view(kind, iid)
    await send_card(cb.bot, cb.message.chat.id, text, poster, k)


def manage_view(kind, iid):
    r = db.get_item(kind, iid)
    if kind == "e":
        s = db.get_item("s", r["series_id"])
        text = episode_text(s, r) + f"\n\nðŸ‘ Ko'rishlar: {db.item_views('e', iid)}"
        poster, back = s["poster"], f"ael:{s['id']}:0"
    else:
        text = card(kind, r) + f"\n\nðŸ‘ Ko'rishlar: {db.item_views(kind, iid)}"
        if kind == "s":
            text += f"\nðŸŽž Qismlar: {db.count_episodes(iid)}"
        poster, back = r["poster"], f"al:{kind}:0"
    fb = [btn("âœï¸ " + SHORT[f[0]], f"ef:{kind}:{iid}:{f[0]}") for f in FIELDS[kind]]
    rows = [fb[i:i + 3] for i in range(0, len(fb), 3)]
    top = []
    if kind in ("m", "e"):
        top.append(btn("ðŸŽ¥ Videoni ko'rish", f"pv:{kind}:{iid}"))
    if kind == "s":
        top = [btn("âž• Qism qo'shish", f"add:e:{iid}"), btn("ðŸ“‹ Qismlar", f"ael:{iid}:0")]
    if kind == "e":
        rows.insert(0, [btn("âž• Keyingi qism", f"add:e:{r['series_id']}")])
    rows.insert(0, top)
    rows.append([btn("ðŸ“¢ Kanalga post", f"pp:{kind}:{iid}"), btn("ðŸ—‘ O'chirish", f"del:{kind}:{iid}")])
    rows.append([btn("â¬…ï¸ Ro'yxat", back), btn("ðŸ›  Panel", "ap")])
    return text, poster, kb(*rows)


@router.callback_query(F.data.startswith("mg:"))
async def manage(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    _, k, iid = cb.data.split(":")
    if not db.get_item(k, int(iid)):
        return await cb.answer("Topilmadi (o'chirilgan)", show_alert=True)
    text, poster, markup = manage_view(k, int(iid))
    await cb.answer()
    await render(cb, text, markup, poster)


@router.callback_query(F.data.startswith("pv:"))
async def pv(cb: CallbackQuery):
    _, k, iid = cb.data.split(":")
    r = db.get_item(k, int(iid))
    if not r:
        return await cb.answer("Topilmadi", show_alert=True)
    await cb.answer()
    try:
        await send_file(cb.bot, cb.message.chat.id, r, caption=f"ðŸŽ¥ {e(r['title'] or str(r.get('number', '')))}")
    except Exception as ex:
        await cb.message.answer(f"âš ï¸ Video yuborilmadi: {e(str(ex))}")


@router.callback_query(F.data.startswith("ef:"))
async def ef_start(cb: CallbackQuery, state: FSMContext):
    _, k, iid, key = cb.data.split(":")
    if not db.get_item(k, int(iid)):
        return await cb.answer("Topilmadi", show_alert=True)
    f = next(x for x in FIELDS[k] if x[0] == key)
    await state.set_state(EditSt.value)
    await state.update_data(kind=k, iid=int(iid), key=key)
    rows = ([[btn("â­ Tozalash (bo'sh qoldirish)", "eskip")]] if f[3] else []) + [[btn("âŒ Bekor qilish", f"mg:{k}:{iid}")]]
    await cb.answer()
    await cb.message.answer(f"âœï¸ <b>{SHORT[key]}</b> â€” yangi qiymat:\n{f[1]}", reply_markup=kb(*rows))


async def finish_edit(bot, chat_id, state, part):
    d = await state.get_data()
    db.update_item(d["kind"], d["iid"], part)
    await state.clear()
    await bot.send_message(chat_id, "âœ… Yangilandi.")
    text, poster, markup = manage_view(d["kind"], d["iid"])
    await send_card(bot, chat_id, text, poster, markup)


@router.message(EditSt.value)
async def ef_input(m: Message, state: FSMContext):
    d = await state.get_data()
    r = db.get_item(d["kind"], d["iid"])
    ctx = {"exclude": (d["kind"], d["iid"]), "exclude_ep": d["iid"], "series_id": r.get("series_id") if r else None}
    try:
        part = await parse_field(d["kind"], d["key"], m, ctx)
    except ValueError as ex:
        return await m.answer(f"âš ï¸ {ex}")
    await finish_edit(m.bot, m.chat.id, state, part)


@router.callback_query(EditSt.value, F.data == "eskip")
async def ef_skip(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await cb.answer()
    await finish_edit(cb.bot, cb.message.chat.id, state, blank(d["kind"], d["key"]))


@router.callback_query(F.data.startswith("del:"))
async def del_ask(cb: CallbackQuery):
    _, k, iid = cb.data.split(":")
    r = db.get_item(k, int(iid))
    if not r:
        return await cb.answer("Topilmadi", show_alert=True)
    extra = f"\nâš ï¸ Serialning {db.count_episodes(int(iid))} ta qismi ham o'chadi!" if k == "s" else ""
    await cb.answer()
    await render(cb, f"ðŸ—‘ <b>{e(r['title'] or str(r.get('number')))}</b> o'chirilsinmi?{extra}",
                 kb([btn("âœ… Ha, o'chirish", f"dely:{k}:{iid}")], [btn("âŒ Yo'q", f"mg:{k}:{iid}")]))


@router.callback_query(F.data.startswith("dely:"))
async def del_do(cb: CallbackQuery):
    _, k, iid = cb.data.split(":")
    r = db.get_item(k, int(iid))
    back = f"ael:{r['series_id']}:0" if (r and k == "e") else f"al:{k}:0"
    if r:
        db.delete_item(k, int(iid))
    await cb.answer("ðŸ—‘ O'chirildi")
    await render(cb, "ðŸ—‘ O'chirildi.", kb([btn("â¬…ï¸ Ro'yxat", back)], [btn("ðŸ›  Panel", "ap")]))


@router.callback_query(F.data.startswith("al:"))
async def al(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    _, k, page = cb.data.split(":")
    page = int(page)
    if k == "a":
        rows, total = db.all_content(page, config.ADMIN_PAGE)
    else:
        rows, total = db.list_items(k, page, config.ADMIN_PAGE)
    pages = pages_of(total, config.ADMIN_PAGE)
    btns = [[btn(f"{ICON[r.get('k', k)]} {r['code']} Â· {r['title']}"[:60], f"mg:{r.get('k', k)}:{r['id']}")] for r in rows]
    head = {"m": "ðŸŽ¬ Kinolar", "s": "ðŸ“º Seriallar", "a": "ðŸ“‹ Barcha kontent"}[k]
    add = [btn("âž• Kino", "add:m")] if k == "m" else [btn("âž• Serial", "add:s")] if k == "s" else [btn("âž• Kino", "add:m"), btn("âž• Serial", "add:s")]
    await cb.answer()
    await render(cb, f"<b>{head}</b> â€” jami {total} ta" + ("" if total else "\n\nHozircha bo'sh."),
                 kb(*btns, nav_row(f"al:{k}", page, pages), add, [btn("ðŸ›  Panel", "ap")]))


@router.callback_query(F.data.startswith("ael:"))
async def ael(cb: CallbackQuery):
    _, sid, page = cb.data.split(":")
    sid, page = int(sid), int(page)
    s = db.get_item("s", sid)
    if not s:
        return await cb.answer("Serial topilmadi", show_alert=True)
    total = db.count_episodes(sid)
    pages = pages_of(total, config.ADMIN_PAGE)
    eps = db.episodes_page(sid, page, config.ADMIN_PAGE)
    btns = [[btn(f"ðŸŽž {x['number']}-qism {x['title']}"[:60], f"mg:e:{x['id']}")] for x in eps]
    await cb.answer()
    await render(cb, f"ðŸ“º <b>{e(s['title'])}</b> â€” qismlar: {total}",
                 kb(*btns, nav_row(f"ael:{sid}", page, pages), [btn("âž• Qism qo'shish", f"add:e:{sid}")],
                    [btn("â¬…ï¸ Serial", f"mg:s:{sid}")]))


@router.callback_query(F.data == "asr")
async def asr(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminSt.search)
    await cb.answer()
    await cb.message.answer("ðŸ” Kod yoki nomni yuboring:", reply_markup=cancel_kb())


@router.message(AdminSt.search, F.text)
async def asr_do(m: Message, state: FSMContext):
    await state.clear()
    rows = db.search(m.text)
    btns = [[btn(f"{ICON[r['k']]} {r['code']} Â· {r['title']}"[:60], f"mg:{r['k']}:{r['id']}")] for r in rows]
    await m.answer(f"ðŸ” Natijalar: {len(rows)} ta" if rows else "âŒ Hech narsa topilmadi.",
                   reply_markup=kb(*btns, [btn("ðŸ›  Panel", "ap")]))

# ==================== STATISTIKA / FOYDALANUVCHILAR / XABAR ====================
@router.callback_query(F.data == "st")
async def stats(cb: CallbackQuery):
    s = db.stats()
    tm = "\n".join(f"  {i}. {e(r['title'])} â€” {r['vc']} ðŸ‘" for i, r in enumerate(s["top_movies"], 1)) or "  â€”"
    ts = "\n".join(f"  {i}. {e(r['title'])} â€” {r['vc']} ðŸ‘" for i, r in enumerate(s["top_series"], 1)) or "  â€”"
    text = (f"ðŸ“Š <b>Statistika</b>\n\nðŸ‘¥ Jami foydalanuvchilar: <b>{s['users']}</b>\n"
            f"ðŸ†• Bugun qo'shilgan: <b>{s['new_today']}</b>\nðŸŸ¢ Bugun faol: <b>{s['active_today']}</b>\n\n"
            f"ðŸŽ¬ Kinolar: <b>{s['movies']}</b>\nðŸ“º Seriallar: <b>{s['series']}</b>\nðŸŽž Qismlar: <b>{s['episodes']}</b>\n"
            f"ðŸ“¢ Kanal postlari: <b>{s['posts']}</b>\n\nðŸ‘ Jami ko'rishlar: <b>{s['views']}</b>\n"
            f"ðŸ‘ Bugungi ko'rishlar: <b>{s['views_today']}</b>\n\nðŸ”¥ <b>Top kinolar:</b>\n{tm}\n\nðŸ”¥ <b>Top seriallar:</b>\n{ts}")
    await cb.answer()
    await render(cb, text, kb([btn("ðŸ”„ Yangilash", "st")], [btn("â¬…ï¸ Admin panel", "ap")]))


@router.callback_query(F.data.startswith("ul:"))
async def users(cb: CallbackQuery):
    page = int(cb.data.split(":")[1])
    size = 15
    rows, total = db.users_page(page, size)
    pages = pages_of(total, size)
    lines = [f"{page * size + i}. <code>{r['user_id']}</code> Â· {e(r['full_name'] or '-')}"
             + (f" Â· @{e(r['username'])}" if r["username"] else "") + f" Â· {r['joined_at'][:10]}"
             for i, r in enumerate(rows, 1)]
    await cb.answer()
    await render(cb, f"ðŸ‘¥ <b>Foydalanuvchilar</b> â€” {total} ta\n\n" + ("\n".join(lines) or "Hozircha yo'q"),
                 kb(nav_row("ul", page, pages), [btn("âœ‰ï¸ Xabar yuborish", "bc")], [btn("â¬…ï¸ Admin panel", "ap")]))


@router.callback_query(F.data == "bc")
async def bc_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    await render(cb, "âœ‰ï¸ <b>Xabar yuborish</b>\nKimga yuboramiz?",
                 kb([btn("ðŸ“¢ Barcha foydalanuvchilarga", "bcall")], [btn("ðŸ‘¤ Bitta foydalanuvchiga", "bcone")],
                    [btn("â¬…ï¸ Admin panel", "ap")]))


@router.callback_query(F.data == "bcall")
async def bc_all(cb: CallbackQuery, state: FSMContext):
    await state.set_state(BcSt.msg)
    await state.update_data(target="all")
    await cb.answer()
    await cb.message.answer("âœï¸ Yuboriladigan xabarni jo'nating (matn, rasm, video â€” istalgan):", reply_markup=cancel_kb())


@router.callback_query(F.data == "bcone")
async def bc_one(cb: CallbackQuery, state: FSMContext):
    await state.set_state(BcSt.target)
    await cb.answer()
    await cb.message.answer("ðŸ‘¤ Foydalanuvchi ID raqamini yuboring:", reply_markup=cancel_kb())


@router.message(BcSt.target, F.text)
async def bc_target(m: Message, state: FSMContext):
    t = m.text.strip()
    if not t.isdigit() or not db.get_user(int(t)):
        return await m.answer("âš ï¸ Bunday foydalanuvchi bazada yo'q. ID ni tekshiring.")
    await state.update_data(target=int(t))
    await state.set_state(BcSt.msg)
    await m.answer("âœï¸ Endi xabarni yuboring:", reply_markup=cancel_kb())


@router.message(BcSt.msg)
async def bc_msg(m: Message, state: FSMContext):
    await state.update_data(src=m.chat.id, mid=m.message_id)
    await state.set_state(BcSt.confirm)
    d = await state.get_data()
    n = len(db.all_user_ids()) if d["target"] == "all" else 1
    await m.bot.copy_message(m.chat.id, m.chat.id, m.message_id)
    await m.answer(f"ðŸ‘† Xabar shunday ko'rinadi. <b>{n}</b> ta foydalanuvchiga yuborilsinmi?",
                   reply_markup=kb([btn("âœ… Yuborish", "bcy")], [btn("âŒ Bekor qilish", "cancel")]))


async def broadcast(bot, admin_id, ids, src, mid):
    ok = fail = 0
    for uid in ids:
        for _ in range(2):
            try:
                await bot.copy_message(uid, src, mid)
                ok += 1
                break
            except TelegramRetryAfter as ex:
                await asyncio.sleep(ex.retry_after + 1)
            except TelegramAPIError:
                fail += 1
                break
        await asyncio.sleep(0.04)
    try:
        await bot.send_message(admin_id, f"âœ… Yuborish tugadi.\nMuvaffaqiyatli: <b>{ok}</b>\nYetib bormadi: <b>{fail}</b>")
    except TelegramAPIError:
        pass


@router.callback_query(BcSt.confirm, F.data == "bcy")
async def bc_go(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    ids = db.all_user_ids() if d["target"] == "all" else [d["target"]]
    t = asyncio.create_task(broadcast(cb.bot, cb.from_user.id, ids, d["src"], d["mid"]))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    await cb.answer("Yuborish boshlandi")
    await cb.message.answer(f"â³ {len(ids)} ta foydalanuvchiga yuborish boshlandi. Tugagach xabar beraman.", reply_markup=back_panel())


# ==================== ADMINLAR / KANAL SOZLAMALARI ====================
def admins_view():
    rows = db.list_admins()
    lines, btns = [], []
    for r in rows:
        name = e(r.get("full_name") or "-")
        lines.append(f"{'ðŸ‘‘' if r['is_main'] else 'ðŸ‘®'} <code>{r['user_id']}</code> Â· {name}")
        if not r["is_main"]:
            btns.append([btn(f"ðŸ—‘ {r['user_id']} ni o'chirish", f"amd:{r['user_id']}")])
    return "ðŸ‘® <b>Adminlar</b>\n\n" + "\n".join(lines) + "\n\nðŸ‘‘ â€” asosiy admin (o'chirib bo'lmaydi)", kb(*btns, [btn("âž• Admin qo'shish", "amadd")], [btn("â¬…ï¸ Admin panel", "ap")])


@router.callback_query(F.data == "am")
async def am(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    t, k = admins_view()
    await cb.answer()
    await render(cb, t, k)


@router.callback_query(F.data == "amadd")
async def am_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminSt.add_admin)
    await cb.answer()
    await cb.message.answer("ðŸ‘® Yangi admin Telegram ID raqamini yuboring:", reply_markup=cancel_kb())


@router.message(AdminSt.add_admin, F.text)
async def am_add_do(m: Message, state: FSMContext):
    t = m.text.strip()
    if not t.isdigit():
        return await m.answer("âš ï¸ ID faqat raqamlardan iborat bo'lishi kerak.")
    await state.clear()
    db.add_admin(int(t))
    await m.answer(f"âœ… <code>{t}</code> admin qilindi.")
    text, k = admins_view()
    await m.answer(text, reply_markup=k)


@router.callback_query(F.data.startswith("amd:"))
async def am_del(cb: CallbackQuery):
    uid = int(cb.data.split(":")[1])
    if db.is_main(uid):
        return await cb.answer("â›” Asosiy adminni o'chirib bo'lmaydi", show_alert=True)
    db.remove_admin(uid)
    await cb.answer("O'chirildi")
    t, k = admins_view()
    await render(cb, t, k)


@router.callback_query(F.data == "cs")
async def cs(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    ch = get_channel()
    if ch:
        ok, info = await check_channel(cb.bot, ch)
        text = f"âš™ï¸ <b>Kanal sozlamalari</b>\n\nJoriy kanal: <code>{e(str(ch))}</code>\n{'' if ok else 'âŒ '}{e(info)}"
    else:
        text = "âš™ï¸ <b>Kanal sozlamalari</b>\n\nKanal hali sozlanmagan."
    await cb.answer()
    await render(cb, text, kb([btn("âœï¸ Kanalni o'zgartirish", "csset")], [btn("ðŸ”„ Huquqni tekshirish", "cs")],
                              [btn("â¬…ï¸ Admin panel", "ap")]))


@router.callback_query(F.data == "csset")
async def cs_set(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminSt.channel)
    await cb.answer()
    await cb.message.answer("ðŸ“¢ Avval botni kanalga <b>admin</b> qiling (post yuborish huquqi bilan).\n"
                            "Keyin kanal <code>@username</code> yoki ID (<code>-100...</code>) ni yuboring, "
                            "yoki kanaldan biror postni shu yerga forward qiling.", reply_markup=cancel_kb())


@router.message(AdminSt.channel)
async def cs_save(m: Message, state: FSMContext):
    ch = None
    fo = getattr(m, "forward_origin", None)
    if fo is not None and getattr(fo, "chat", None) is not None:
        ch = fo.chat.id
    elif m.text:
        t = m.text.strip()
        ch = int(t) if t.lstrip("-").isdigit() else (t if t.startswith("@") else "@" + t)
    if ch is None:
        return await m.answer("âš ï¸ Kanal @username, ID yoki forward post yuboring.")
    ok, info = await check_channel(m.bot, ch)
    if "topilmadi" in info:
        return await m.answer(f"âš ï¸ {e(info)}\nBoshqa qiymat yuboring.")
    try:
        chat = await m.bot.get_chat(ch)
        db.set_setting("channel_id", str(chat.id))
    except TelegramAPIError as ex:
        return await m.answer(f"âš ï¸ {e(str(ex))}")
    await state.clear()
    await m.answer(f"ðŸ’¾ Kanal saqlandi: <code>{chat.id}</code>\n{'' if ok else 'âŒ '}{e(info)}", reply_markup=back_panel())

# ==================== KANALGA POST ====================
async def build_post(bot, kind, iid):
    r = db.get_item(kind, iid)
    if not r:
        return None
    bn = await bot_username(bot)
    if kind == "e":
        s = db.get_item("s", r["series_id"])
        text = f"ðŸ“º <b>{e(s['title'])}</b>\nðŸŽž <b>{r['number']}-qism</b>" + (f" â€” {e(r['title'])}" if r["title"] else "")
        if r["description"]:
            text += "\n\nðŸ“ " + e(cut(r["description"], 400))
        poster, label, link = s["poster"], f"â–¶ï¸ {r['number']}-QISMNI KO'RISH", f"e_{iid}"
    else:
        L = [f"{'ðŸŽ¬' if kind == 'm' else 'ðŸ“º'} <b>{e(r['title'])}</b>", ""]
        if r["year"]:
            L.append(f"ðŸ“… Yili: {e(r['year'])}")
        if r["genre"]:
            L.append(f"ðŸŽ­ Janri: {e(r['genre'])}")
        if r["country"]:
            L.append(f"ðŸŒ Davlati: {e(r['country'])}")
        if r["description"]:
            L += ["", "ðŸ“ " + e(cut(r["description"], 450))]
        text = "\n".join(L)
        poster = r["poster"]
        label = "â–¶ï¸ KINONI KO'RISH" if kind == "m" else "â–¶ï¸ SERIALNI KO'RISH"
        link = f"{kind}_{r['code']}"
    markup = M(inline_keyboard=[[B(text=label, url=f"https://t.me/{bn}?start={link}")]])
    return text, poster, markup


@router.callback_query(F.data == "pc")
async def pc(cb: CallbackQuery):
    await cb.answer()
    await render(cb, "ðŸ“¢ <b>Kanalga post</b>\nNimani joylaymiz?",
                 kb([btn("ðŸŽ¬ Kino", "pl:m:0"), btn("ðŸ“º Serial", "pl:s:0")], [btn("ðŸŽž Serial qismi", "pls:0")],
                    [btn("ðŸ” Oldingi postlar (qayta post)", "ph:0")], [btn("â¬…ï¸ Admin panel", "ap")]))


@router.callback_query(F.data.startswith("pl:"))
async def pl(cb: CallbackQuery):
    _, k, page = cb.data.split(":")
    page = int(page)
    rows, total = db.list_items(k, page, config.ADMIN_PAGE)
    btns = [[btn(f"{ICON[k]} {r['code']} Â· {r['title']}"[:60], f"pp:{k}:{r['id']}")] for r in rows]
    await cb.answer()
    await render(cb, f"{ICON[k]} Postga tanlang ({total} ta):" if total else "Hozircha bo'sh.",
                 kb(*btns, nav_row(f"pl:{k}", page, pages_of(total, config.ADMIN_PAGE)), [btn("â¬…ï¸ Orqaga", "pc")]))


@router.callback_query(F.data.startswith("pls:"))
async def pls(cb: CallbackQuery):
    page = int(cb.data.split(":")[1])
    rows, total = db.list_items("s", page, config.ADMIN_PAGE)
    btns = [[btn(f"ðŸ“º {r['code']} Â· {r['title']}"[:60], f"ple:{r['id']}:0")] for r in rows]
    await cb.answer()
    await render(cb, "ðŸ“º Qaysi serialning qismi?" if total else "Hozircha serial yo'q.",
                 kb(*btns, nav_row("pls", page, pages_of(total, config.ADMIN_PAGE)), [btn("â¬…ï¸ Orqaga", "pc")]))


@router.callback_query(F.data.startswith("ple:"))
async def ple(cb: CallbackQuery):
    _, sid, page = cb.data.split(":")
    sid, page = int(sid), int(page)
    total = db.count_episodes(sid)
    eps = db.episodes_page(sid, page, config.ADMIN_PAGE)
    btns = [[btn(f"ðŸŽž {x['number']}-qism {x['title']}"[:60], f"pp:e:{x['id']}")] for x in eps]
    await cb.answer()
    await render(cb, f"ðŸŽž Qismni tanlang ({total} ta):" if total else "Bu serialda qism yo'q.",
                 kb(*btns, nav_row(f"ple:{sid}", page, pages_of(total, config.ADMIN_PAGE)), [btn("â¬…ï¸ Orqaga", "pls:0")]))


@router.callback_query(F.data.startswith("ph:"))
async def ph(cb: CallbackQuery):
    page = int(cb.data.split(":")[1])
    rows, total = db.posts_page(page, config.ADMIN_PAGE)
    btns, lines = [], []
    for r in rows:
        it = db.get_item(r["kind"], r["item_id"])
        if not it:
            continue
        name = it["title"] or f"{it['number']}-qism"
        if r["kind"] == "e":
            name = f"{db.get_item('s', it['series_id'])['title']} â€” {it['number']}-qism"
        btns.append([btn(f"ðŸ” {ICON[r['kind']]} {name} Â· {r['created_at'][5:16]}"[:60], f"pp:{r['kind']}:{r['item_id']}")])
    await cb.answer()
    await render(cb, f"ðŸ” <b>Oldingi postlar</b> ({total} ta). Qayta post qilish uchun tanlang:" if total else "Hali post qilinmagan.",
                 kb(*btns, nav_row("ph", page, pages_of(total, config.ADMIN_PAGE)), [btn("â¬…ï¸ Orqaga", "pc")]))


@router.callback_query(F.data.startswith("pp:"))
async def post_preview(cb: CallbackQuery):
    _, k, iid = cb.data.split(":")
    b = await build_post(cb.bot, k, int(iid))
    if not b:
        return await cb.answer("Topilmadi", show_alert=True)
    text, poster, markup = b
    await cb.answer()
    await send_card(cb.bot, cb.message.chat.id, text, poster, markup)
    ch = get_channel()
    await cb.message.answer("ðŸ‘† <b>Post ko'rinishi.</b>\n" + (f"Kanal: <code>{e(str(ch))}</code>\nKanalga yuborilsinmi?" if ch
                            else "âš ï¸ Kanal sozlanmagan â€” avval Â«Kanal sozlamalariÂ» ga kiring."),
                            reply_markup=kb([btn("âœ… Kanalga yuborish", f"ps:{k}:{iid}")], [btn("âŒ Bekor qilish", "ap")]))


@router.callback_query(F.data.startswith("ps:"))
async def post_send(cb: CallbackQuery):
    _, k, iid = cb.data.split(":")
    ch = get_channel()
    if not ch:
        return await cb.answer("Kanal sozlanmagan!", show_alert=True)
    ok, info = await check_channel(cb.bot, ch)
    if not ok:
        await cb.answer()
        return await render(cb, f"âŒ Post yuborilmadi.\n{e(info)}", kb([btn("âš™ï¸ Kanal sozlamalari", "cs")], [btn("ðŸ›  Panel", "ap")]))
    b = await build_post(cb.bot, k, int(iid))
    if not b:
        return await cb.answer("Kontent o'chirilgan", show_alert=True)
    text, poster, markup = b
    try:
        msg = await send_card(cb.bot, ch, text, poster, markup)
    except TelegramAPIError as ex:
        await cb.answer()
        return await render(cb, f"âŒ Xatolik: {e(str(ex))}", kb([btn("ðŸ›  Panel", "ap")]))
    db.add_post(k, int(iid), msg.chat.id, msg.message_id)
    await cb.answer("âœ… Yuborildi")
    await render(cb, "âœ… <b>Kanalga yuborildi!</b>", kb([btn("ðŸ” Yana post qilish", f"pp:{k}:{iid}")], [btn("ðŸ›  Panel", "ap")]))
