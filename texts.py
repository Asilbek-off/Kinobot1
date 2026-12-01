from html import escape as e


def cut(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def card(kind, r, desc_len=500):
    icon = "🎬" if kind == "m" else "📺"
    L = [f"{icon} <b>{e(r.get('title', ''))}</b>", ""]
    if r.get("year"):
        L.append(f"📅 Yili: {e(str(r['year']))}")
    if r.get("country"):
        L.append(f"🌍 Davlati: {e(r['country'])}")
    if r.get("genre"):
        L.append(f"🎭 Janri: {e(r['genre'])}")
    L.append(f"🔑 Kod: <code>{e(r.get('code', ''))}</code>")
    if r.get("description"):
        L += ["", "📝 " + e(cut(r["description"], desc_len))]
    return "\n".join(L)


def episode_text(series, ep, desc_len=500):
    t = f"📺 <b>{e(series['title'])}</b>\n🎞 <b>{ep.get('number', '?')}-qism</b>"
    if ep.get("title"):
        t += f" — {e(ep['title'])}"
    if ep.get("description"):
        t += "\n\n📝 " + e(cut(ep["description"], desc_len))
    return t
