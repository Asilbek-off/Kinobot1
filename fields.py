# (kalit, savol, tur, ixtiyoriy, maks. uzunlik)
FIELDS = {
    "m": [
        ("code", "Kino kodi (lotin harf/raqam, masalan 101)", "code", False, 20),
        ("title", "Kino nomi", "text", False, 150),
        ("poster", "Poster rasmini yuboring", "photo", True, 0),
        ("video", "Kino videosini yuboring", "video", False, 0),
        ("year", "Chiqqan yili (masalan 2023)", "year", True, 0),
        ("country", "Davlati", "text", True, 60),
        ("genre", "Janri", "text", True, 100),
        ("description", "Tavsifi", "text", True, 3000),
    ],
    "s": [
        ("code", "Serial kodi (lotin harf/raqam, masalan 201)", "code", False, 20),
        ("title", "Serial nomi", "text", False, 150),
        ("poster", "Poster rasmini yuboring", "photo", True, 0),
        ("year", "Chiqqan yili (masalan 2023)", "year", True, 0),
        ("country", "Davlati", "text", True, 60),
        ("genre", "Janri", "text", True, 100),
        ("description", "Tavsifi", "text", True, 3000),
    ],
    "e": [
        ("number", "Qism raqami", "num", False, 0),
        ("title", "Qism nomi", "text", True, 150),
        ("video", "Qism videosini yuboring", "video", False, 0),
        ("description", "Qism tavsifi", "text", True, 1500),
    ],
}
SHORT = {"code": "Kod", "title": "Nom", "poster": "Poster", "video": "Video", "year": "Yil", "country": "Davlat",
         "genre": "Janr", "description": "Tavsif", "number": "Raqam"}
KEY_COLS = {"video": ["file_id", "vtype"]}


def cols(key):
    return KEY_COLS.get(key, [key])


def field(kind, key):
    return next(f for f in FIELDS[kind] if f[0] == key)
