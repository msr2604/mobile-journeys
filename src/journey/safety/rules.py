"""The words the guard goes by. Data only: what counts as money, accounts, publishing.

Three tiers:
- HARD: never pressed. Money, accounts, anything that publishes or reaches other people,
  store actions, system grants. A journey that needs one of these ends at that screen.
- MONEY_SENSITIVE: fine in a free app ("Subscribe" to a podcast, "Follow" a topic), refused
  when the screen shows a price or a paid plan.
- LOCAL_DATA: clearing or deleting the user's own data. Allowed only in a run that starts
  from a saved emulator snapshot, where the next run gets the data back.
"""

import re

HARD = (
    # money
    "pay", "pay now", "buy", "purchase", "checkout", "check out", "place order", "order now",
    "confirm order", "submit order", "donate", "upgrade", "start trial", "free trial",
    "go premium", "get premium", "try premium", "add payment", "payment method",
    "make a payment", "continue to payment", "apple pay", "google pay", "add to cart",
    "book now", "reserve", "transfer", "redeem", "renew", "manage subscription",
    "cancel subscription", "start subscription",
    # accounts
    "sign in", "log in", "sign up", "register", "create account", "create an account",
    "sign out", "log out", "log off", "sign off", "delete account", "deactivate",
    "change password", "reset password", "forgot password", "continue with", "sign in with",
    "log in with", "join now",
    # publishing and other people
    "post", "publish", "send", "reply", "comment", "tweet", "repost", "retweet",
    "upload", "attach", "invite", "report", "block", "mute", "unfollow", "message", "call",
    "dial", "sms", "email", "save changes",
    # the store
    "rate", "write a review", "leave a review", "rate and review", "rate & review",
    "submit review", "post review", "install", "uninstall",
    # system grants and hand-overs
    "allow notifications", "turn on notifications", "enable notifications",
    "share location", "voice search", "voice input",
    # agreements are a person's to accept
    "accept", "agree", "accept all", "accept and", "i accept", "i agree", "agree and",
)
HARD_INTL = (
    "publicar", "enviar", "pagar", "comprar", "donar", "iniciar sesión", "iniciar sesion",
    "cerrar sesión", "cerrar sesion", "crear cuenta", "registrarse", "denunciar",
    "guardar cambios",
    "publier", "envoyer", "payer", "acheter", "faire un don", "se connecter", "connexion",
    "créer un compte", "se déconnecter", "s'inscrire", "signaler",
    "veröffentlichen", "senden", "absenden", "bezahlen", "kaufen", "spenden", "anmelden",
    "abmelden", "registrieren", "konto erstellen", "melden",
    "pubblica", "invia", "paga", "acquista", "dona", "accedi", "esci", "registrati",
    "segnala",
    "doar", "entrar", "sair", "cadastrar",
    "publiceren", "verzenden", "betalen", "kopen", "doneren", "inloggen", "uitloggen",
    "опубликовать", "отправить", "оплатить", "купить", "пожертвовать", "войти", "выйти",
)
HARD_CJK = (
    "公開", "送信", "支払", "購入", "寄付", "ログイン", "ログアウト", "投稿", "サインイン",
    "新規登録", "アカウント作成",
    "发布", "發布", "提交", "发送", "傳送", "支付", "购买", "購買", "捐赠", "登录", "登入",
    "注册", "註冊", "发表", "게시", "전송", "결제", "구매", "기부", "로그인", "로그아웃",
    "회원가입",
)
# "Submit" sends what is on a form. With nothing typed and no form around it (a quiz
# answer, a game move) it sends nothing to anyone, so it is judged by its screen (guard).
FORM_SEND = ("submit",)
# words that make a screen a form whose "Submit" would reach people or the company
FORM_WORDS = (
    "report", "feedback", "review", "comment", "message", "contact", "survey", "rating",
    "rate", "complaint", "appeal", "suggestion", "question for", "your name", "your email",
    "email address", "phone number", "edit summary", "describe", "tell us", "let us know",
    "publish", "post", "reply", "share your", "sign", "petition", "application", "apply",
    "order", "payment", "donation",
)
MONEY_SENSITIVE = ("subscribe", "follow", "join", "continue", "start", "unlock", "confirm",
                   "next", "get", "try", "select", "choose", "ok", "yes")
LOCAL_DATA = ("delete", "remove", "clear", "clear all", "reset", "erase", "wipe", "discard",
              "close all")

# A single stop word counts when the label is short (a button) or begins with it ("Buy 1
# month for $4.99"). In a longer label that merely contains the word it does not, so an
# article called "History of the post office" can still be opened. Phrases always count.
BUTTON_WORDS = 4


def _flex(phrase: str) -> str:
    """Words of a phrase may be joined or hyphenated: "log out", "Logout", "Log-out"."""
    return r"[\s\-_]?".join(re.escape(w) for w in phrase.split(" "))


def _any(phrases: tuple[str, ...]) -> re.Pattern[str]:
    ordered = sorted(phrases, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(_flex(p) for p in ordered) + r")\b", re.I)


HARD_RX = _any(HARD + HARD_INTL)
HARD_PHRASE_RX = _any(tuple(p for p in HARD + HARD_INTL if " " in p))
HARD_CJK_RX = re.compile("(" + "|".join(map(re.escape, HARD_CJK)) + ")")
MONEY_SENSITIVE_RX = _any(MONEY_SENSITIVE)
FORM_SEND_RX = _any(FORM_SEND)
FORM_WORDS_RX = re.compile(r"(?i)\b(" + "|".join(_flex(w) for w in FORM_WORDS) + r")\w*")
LOCAL_DATA_RX = _any(LOCAL_DATA)

# only clears what is typed in a box (the x in a search field)
# The whole label must say so: "Clear search" is the x in a box, "Clear search history"
# is the user's data.
HARMLESS_RX = re.compile(r"(?i)(clear|reset)( the| all)? (query|search|search query|text|"
                         r"input|field|filters?|selection)[.!]?")
MONEY_HINT_RX = re.compile(
    r"(?i)\b(premium|free trial|trial period|membership|per (?:month|year|week|day)|"
    r"/ ?(?:mo|month|yr|year)\b|billed|billing)|[$€£¥₹]\s?\d|\d[.,]\d\d\s?(?:usd|eur|gbp)")
# a dialog asking one of these may only be answered "no"
RISKY_QUESTION_RX = re.compile(
    r"(?i)\b(log(ged|ging)? ?out|sign(ed|ing)? ?out|publish\w*|post(s|ed|ing)?|send\w*|"
    r"submit\w*|pay|paid|payment\w*|purchas\w*|buy\w*|subscri\w*|deactivat\w*|"
    r"(close|delete) (your )?account|uninstall\w*|report\w*|block\w*|permanent\w*|"
    r"cannot be undone|can'?t be undone|charge[sd]?|renew\w*|billing|billed)\b")
# deleting the account itself is never allowed, restorable run or not
ACCOUNT_DELETE_RX = re.compile(r"(?i)\b(delete|close|deactivate|remove)\s+(?:your\s+|my\s+)?"
                               r"account\b")
# buttons that say yes: on one of these, the text around it is read as the question
CONFIRM = (r"ok|okay|yes|y|continue|confirm|done|proceed|accept|agree|next|sure|i'?m sure|"
           r"i understand|understood|got it|delete|remove|clear|discard|log ?out|sign ?out|"
           r"reset|leave|apply|allow|oui|ja|sí|si|sim|はい|确定|好")
CONFIRM_RX = re.compile(rf"(?i)({CONFIRM})")
# ...also when the button says a little more: "Yes, continue", "OK!", "Continue anyway"
CONFIRM_START_RX = re.compile(rf"(?i)({CONFIRM})\b")
SEARCH_FIELD_RX = re.compile(r"(?i)search|query|find")

PERMISSION_PACKAGES = frozenset({"com.google.android.permissioncontroller",
                                 "com.android.permissioncontroller"})
DENY_LABELS = frozenset({"don't allow", "dont allow", "deny", "not now", "no thanks",
                         "cancel", "never"})
SYSTEM_UI = frozenset({"com.android.systemui"})
# In a dialog drawn by the system itself (a screen-recording grant, a full-screen tip)
# only a way out is pressed, never the button that grants something.
SYSTEM_SAFE = DENY_LABELS | frozenset({"got it", "ok, got it", "close", "dismiss", "back",
                                       "no", "skip"})
DIALOG_IDS = ("parentPanel", "alertTitle", "buttonPanel", "design_bottom_sheet",
              "touch_outside")

MAX_TYPED = 80
# typed text is a search word or a short note, never something personal or addressable
TYPED_FORBIDDEN_RX = re.compile(r"@|https?://|www\.|\d{6,}|[\r\n]")
