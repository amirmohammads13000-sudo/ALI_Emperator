
import os
import json
import time
import logging
import requests
from pathlib import Path

# تنظیم گزارش‌ها
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
log = logging.getLogger(__name__)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip()
}

API = f"https://api.telegram.org/bot{TOKEN}"
STATE_FILE = Path("data/state.json")
MAX_RUNTIME = int(os.getenv("MAX_RUNTIME_SECONDS", "230"))

POINTS_PER_REFERRAL = 2
POINTS_PER_JOIN = 1

state = {}


def api(method, **params):
    response = requests.post(
        f"{API}/{method}",
        data=params,
        timeout=35
    )
    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result["result"]


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(
                STATE_FILE.read_text(encoding="utf-8")
            )
        except Exception as error:
            log.exception("State loading failed: %s", error)

    return {
        "offset": 0,
        "users": {},
        "groups": {},
        "referrals": {},
        "verified": {}
    }


def save():
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def send(chat_id, message, markup=None):
    params = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True
    }

    if markup:
        params["reply_markup"] = json.dumps(
            markup,
            ensure_ascii=False
        )

    try:
        api("sendMessage", **params)
        log.info("Message sent to %s", chat_id)
    except Exception:
        log.exception("Message sending failed")


def is_admin(uid):
    return uid in ADMIN_IDS


def user_record(uid, username=None, first_name=None):
    key = str(uid)

    if key not in state["users"]:
        state["users"][key] = {
            "id": uid,
            "username": username or "",
            "name": first_name or "",
            "points": 0,
            "joined_at": int(time.time())
        }
    else:
        state["users"][key]["username"] = (
            username or state["users"][key].get("username", "")
        )
        state["users"][key]["name"] = (
            first_name or state["users"][key].get("name", "")
        )

    return state["users"][key]


def start_text():
    return (
        "سلام! به MemberBoosterBot خوش اومدی 🌱\n\n"
        "از این ربات برای معرفی گروه‌ها، "
        "تبادل عضویت داوطلبانه و دعوت دوستان استفاده کن.\n\n"
        "دستورها:\n"
        "/groups - گروه‌های ثبت‌شده\n"
        "/points - امتیاز من\n"
        "/referral - لینک دعوت اختصاصی\n"
        "/top - کاربران برتر\n"
        "/help - راهنما\n"
    )


def handle_message(msg):
    chat = msg.get("chat", {})

    if chat.get("type") != "private":
        return

    uid = msg["from"]["id"]

    user = user_record(
        uid,
        msg["from"].get("username"),
        msg["from"].get("first_name")
    )

    text = (msg.get("text") or "").strip()
    parts = text.split()

    cmd = parts[0].split("@")[0].lower() if parts else ""

    log.info("Received command %s from user %s", cmd, uid)

    if cmd == "/start":
        if len(parts) > 1 and parts[1].startswith("r"):
            ref = parts[1][1:]

            if (
                ref.isdigit()
                and int(ref) != uid
                and str(uid) not in state["referrals"]
                and ref in state["users"]
            ):
                state["referrals"][str(uid)] = ref
                state["users"][ref]["points"] += POINTS_PER_REFERRAL

        send(uid, start_text())

    elif cmd == "/help":
        send(uid, start_text())

    elif cmd == "/groups":
        groups = state["groups"]

        if not groups:
            send(uid, "فعلاً گروهی ثبت نشده است.")
        else:
            lines = ["📚 گروه‌های ثبت‌شده:"]

            for gid, group in groups.items():
                lines.append(
                    f"\n• {group['title']}\n"
                    f"شناسه: {gid}\n"
                    f"لینک: {group['url']}\n"
                    f"بررسی عضویت: /verify {gid}"
                )

            send(uid, "\n".join(lines))

    elif cmd == "/points":
        send(uid, f"⭐ امتیاز شما: {user['points']}")

    elif cmd == "/referral":
        me = api("getMe")
        link = f"https://t.me/{me['username']}?start=r{uid}"

        send(
            uid,
            f"🔗 لینک دعوت اختصاصی شما:\n{link}\n\n"
            f"هر دعوت موفق {POINTS_PER_REFERRAL} امتیاز دارد."
        )

    elif cmd == "/top":
        ranked = sorted(
            state["users"].values(),
            key=lambda x: x.get("points", 0),
            reverse=True
        )[:10]

        lines = ["🏆 کاربران برتر:"]

        for i, u in enumerate(ranked, 1):
            name = u.get("name") or u.get("username") or str(u["id"])
            lines.append(f"{i}. {name}: {u.get('points', 0)}")

        send(uid, "\n".join(lines))

    elif cmd == "/verify":
        if len(parts) < 2:
            send(uid, "استفاده: /verify شناسه_گروه")
            return

        gid = parts[1]
        group = state["groups"].get(gid)

        if not group:
            send(uid, "این گروه ثبت نشده است.")
            return

        try:
            member = api(
                "getChatMember",
                chat_id=group["chat_id"],
                user_id=uid
            )

            status = member.get("status")

            if status in ("member", "administrator", "creator") or (
                status == "restricted" and member.get("is_member")
            ):
                key = f"{uid}:{gid}"

                if key not in state["verified"]:
                    state["verified"][key] = True
                    user["points"] += POINTS_PER_JOIN

                    send(
                        uid,
                        f"عضویت تأیید شد! 🎉\n"
                        f"یک امتیاز دریافت کردی.\n"
                        f"امتیاز فعلی: {user['points']}"
                    )
                else:
                    send(uid, "عضویت قبلاً ثبت شده است.")
            else:
                send(uid, "هنوز عضو این گروه نیستی.")

        except Exception:
            log.exception("Membership verification failed")
            send(uid, "بررسی عضویت ناموفق بود. تنظیمات ربات در گروه را بررسی کنید.")

    elif cmd == "/addgroup":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر فعال است.")
            return

        raw = text[len("/addgroup"):].strip()
        fields = [x.strip() for x in raw.split("|", 2)]

        if len(fields) != 3:
            send(
                uid,
                "استفاده:\n"
                "/addgroup شناسه گروه | عنوان | لینک دعوت"
            )
            return

        gid, title, url = fields

        if not gid.lstrip("-").isdigit() or not url.startswith("https://t.me/"):
            send(uid, "شناسه گروه یا لینک معتبر نیست.")
            return

        state["groups"][gid] = {
            "chat_id": gid,
            "title": title,
            "url": url
        }

        send(uid, "گروه ثبت شد.")

    elif cmd == "/delgroup":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر فعال است.")
            return

        if len(parts) < 2 or parts[1] not in state["groups"]:
            send(uid, "استفاده: /delgroup شناسه گروه")
            return

        del state["groups"][parts[1]]
        send(uid, "گروه حذف شد.")

    elif cmd == "/stats":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر فعال است.")
            return

        send(
            uid,
            f"کاربران: {len(state['users'])}\n"
            f"گروه‌ها: {len(state['groups'])}\n"
            f"عضویت‌های تأییدشده: {len(state['verified'])}\n"
            f"دعوت‌ها: {len(state['referrals'])}"
        )

    else:
        send(uid, "دستور شناخته نشد. /help را بزنید.")


def main():
    global state

    state = load_state()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

    log.info("Bot is starting")

    me = api("getMe")
    log.info("Connected to bot: @%s", me.get("username"))

    api("deleteWebhook", drop_pending_updates=False)
    log.info("Webhook checked")

    started = time.time()
    offset = state.get("offset", 0) + 1

    while time.time() - started < MAX_RUNTIME:
        try:
            updates = api(
                "getUpdates",
                offset=offset,
                timeout=15,
                allowed_updates=json.dumps(["message"])
            )

            log.info("Updates received: %s", len(updates))

            for update in updates:
                log.info("Update ID: %s", update["update_id"])

                offset = update["update_id"] + 1
                state["offset"] = update["update_id"]

                if "message" in update:
                    handle_message(update["message"])

                save()

        except Exception:
            log.exception("Polling error")
            time.sleep(3)

    save()
    log.info("Bot stopped after runtime limit")


if __name__ == "__main__":
    main()
