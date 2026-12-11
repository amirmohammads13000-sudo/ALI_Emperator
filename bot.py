import os, json, time, urllib.parse, requests
from pathlib import Path

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
API = f"https://api.telegram.org/bot{TOKEN}"
STATE_FILE = Path("data/state.json")
MAX_RUNTIME = int(os.getenv("MAX_RUNTIME_SECONDS", "230"))
POINTS_PER_REFERRAL = 2
POINTS_PER_JOIN = 1

def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"offset": 0, "users": {}, "groups": {}, "referrals": {}, "verified": {}}

state = load_state()
STATE_FILE.parent.mkdir(exist_ok=True)

def save():
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def api(method, **params):
    r = requests.post(f"{API}/{method}", data=params, timeout=35)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram API error"))
    return data["result"]

def send(chat_id, text, markup=None):
    params = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if markup:
        params["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    try:
        api("sendMessage", **params)
    except Exception as e:
        print("send failed:", e)

def is_admin(uid):
    return uid in ADMIN_IDS

def user_record(uid, username=None, first_name=None):
    key = str(uid)
    if key not in state["users"]:
        state["users"][key] = {
            "id": uid, "username": username or "", "name": first_name or "",
            "points": 0, "joined_at": int(time.time())
        }
    else:
        state["users"][key]["username"] = username or state["users"][key].get("username", "")
        state["users"][key]["name"] = first_name or state["users"][key].get("name", "")
    return state["users"][key]

def start_text(uid):
    return (
        "سلام! به MemberBoosterBot خوش اومدی 🌱\n\n"
        "از این ربات برای معرفی گروه‌ها، تبادل عضویت داوطلبانه و دعوت دوستان استفاده کن.\n\n"
        "دستورها:\n"
        "/groups - دیدن گروه‌های ثبت‌شده\n"
        "/points - امتیاز من\n"
        "/referral - لینک دعوت اختصاصی من\n"
        "/top - کاربران برتر\n"
        "/help - راهنما\n\n"
        "برای ثبت عضویت در یک گروه، بعد از عضویت از دستور /verify شناسه_گروه استفاده کن."
    )

def handle_message(msg):
    chat = msg.get("chat", {})
    if chat.get("type") != "private":
        return
    uid = msg["from"]["id"]
    user = user_record(uid, msg["from"].get("username"), msg["from"].get("first_name"))
    text = (msg.get("text") or "").strip()
    parts = text.split()
    cmd = parts[0].split("@")[0].lower() if parts else ""

    if cmd == "/start":
        if len(parts) > 1 and parts[1].startswith("r"):
            ref = parts[1][1:]
            if ref.isdigit() and int(ref) != uid and str(uid) not in state["referrals"]:
                if ref in state["users"]:
                    state["referrals"][str(uid)] = ref
                    state["users"][ref]["points"] += POINTS_PER_REFERRAL
                    send(uid, "دعوتت ثبت شد؛ بابت شروع ربات از لینک دعوت، به دعوت‌کننده امتیاز تعلق گرفت.")
        send(uid, start_text(uid))
    elif cmd == "/help":
        send(uid, start_text(uid) + "\n\nنکته: شمارش دعوت در نسخه فعلی با شروع ربات از لینک اختصاصی انجام می‌شود، نه صرفاً کلیک روی لینک.")
    elif cmd == "/groups":
        groups = state["groups"]
        if not groups:
            send(uid, "فعلاً گروهی ثبت نشده است.")
        else:
            lines = ["📚 گروه‌های ثبت‌شده:"]
            for gid, g in groups.items():
                lines.append(f"\n• {g['title']}\nشناسه: {gid}\nلینک: {g['url']}\nبرای بررسی عضویت: /verify {gid}")
            send(uid, "\n".join(lines))
    elif cmd == "/points":
        send(uid, f"⭐ امتیاز فعلی شما: {user['points']}")
    elif cmd == "/referral":
        me = api("getMe")
        link = f"https://t.me/{me['username']}?start=r{uid}"
        send(uid, f"🔗 لینک دعوت اختصاصی شما:\n{link}\n\nهر کاربر جدیدی که از این لینک ربات را Start کند، {POINTS_PER_REFERRAL} امتیاز برای شما ثبت می‌شود.")
    elif cmd == "/top":
        ranked = sorted(state["users"].values(), key=lambda x: x.get("points", 0), reverse=True)[:10]
        lines = ["🏆 جدول امتیازها:"]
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
            member = api("getChatMember", chat_id=group["chat_id"], user_id=uid)
            status = member.get("status")
            if status in ("member", "administrator", "creator") or (status == "restricted" and member.get("is_member")):
                key = f"{uid}:{gid}"
                if key not in state["verified"]:
                    state["verified"][key] = True
                    user["points"] += POINTS_PER_JOIN
                    send(uid, f"عضویت شما تأیید شد! 🎉 یک امتیاز دریافت کردید. امتیاز فعلی: {user['points']}")
                else:
                    send(uid, "عضویت قبلاً برای شما ثبت شده است.")
            else:
                send(uid, "هنوز عضو این گروه نیستید. ابتدا با لینک بالا عضو شوید و دوباره تلاش کنید.")
        except Exception as e:
            send(uid, "بررسی عضویت ناموفق بود. مدیر ربات باید ربات را در گروه مقصد ادمین کند و شناسه گروه صحیح باشد.\nجزئیات: " + str(e)[:250])
    elif cmd == "/addgroup":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر ربات فعال است.")
            return
        raw = text[len("/addgroup"):].strip()
        fields = [x.strip() for x in raw.split("|", 2)]
        if len(fields) != 3:
            send(uid, "استفاده:\n/addgroup شناسه_گروه | عنوان | لینک_دعوت\n\nنمونه:\n/addgroup -1001234567890 | گروه برنامه‌نویسی | https://t.me/+xxxx")
            return
        gid, title, url = fields
        if not gid.lstrip("-").isdigit() or not url.startswith("https://t.me/"):
            send(uid, "شناسه گروه یا لینک دعوت معتبر نیست.")
            return
        state["groups"][gid] = {"chat_id": gid, "title": title, "url": url}
        send(uid, "گروه ثبت شد. مطمئن شوید ربات در آن گروه ادمین است تا بررسی عضویت کار کند.")
    elif cmd == "/delgroup":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر ربات فعال است.")
            return
        if len(parts) < 2 or parts[1] not in state["groups"]:
            send(uid, "استفاده: /delgroup شناسه_گروه")
        else:
            del state["groups"][parts[1]]
            send(uid, "گروه حذف شد.")
    elif cmd == "/stats":
        if not is_admin(uid):
            send(uid, "این دستور فقط برای مدیر ربات فعال است.")
            return
        send(uid, f"کاربران: {len(state['users'])}\nگروه‌ها: {len(state['groups'])}\nعضویت‌های تأییدشده: {len(state['verified'])}\nدعوت‌ها: {len(state['referrals'])}")
    else:
        send(uid, "دستور شناخته نشد. /help را بزنید.")

def main():
    started = time.time()
    while time.time() - started < MAX_RUNTIME:
        try:
            updates = api("getUpdates", offset=state.get("offset", 0) + 1, timeout=20,
                          allowed_updates=json.dumps(["message"]))
            for update in updates:
                state["offset"] = update["update_id"]
                if "message" in update:
                    handle_message(update["message"])
                save()
        except Exception as e:
            print("poll error:", e)
            save()
            time.sleep(3)
    save()

if __name__ == "__main__":
    main()
