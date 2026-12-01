from aiogram.filters import BaseFilter
import database as db


class IsAdmin(BaseFilter):
    async def __call__(self, event) -> bool:
        u = getattr(event, "from_user", None)
        return bool(u and db.is_admin(u.id))
