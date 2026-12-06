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
import unicodedata

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")


def fold(text: str) -> str:
    """Text as the guard compares it: one form, whatever the screen drew. Look-alike forms
    become the plain letters (full-width forms), characters that take no room are
    dropped (a zero-width space inside "Sign in"), case and accents come off ("SİGN İN",
    "sesión"), dashes and the curly apostrophe become the plain ones, and any run of space
    is one space. Every phrase below is folded the same way before it is matched."""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not "\u0300" <= c <= "\u036f")
    text = unicodedata.normalize("NFKC", text).translate(_DASHES).replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


HARD = (
    # money
    "pay", "pay now", "buy", "purchase", "checkout", "check out", "place order", "order now",
    "confirm order", "submit order", "place your order", "place the order",
    "complete order", "complete your order", "complete purchase", "complete your purchase",
    "donate", "upgrade", "start trial", "free trial",
    "go premium", "get premium", "try premium", "add payment", "payment method",
    "make a payment", "continue to payment", "apple pay", "google pay", "add to cart",
    "book now", "reserve", "transfer", "redeem", "renew", "manage subscription",
    "cancel subscription", "start subscription", "order again", "place bid", "bid now",
    "top up", "add funds", "confirm booking", "restore purchases", "restore purchase",
    "go pro", "get pro", "go plus", "get plus", "choose plan", "choose a plan",
    "select plan", "add tip", "leave a tip",
    # accounts
    "sign in", "log in", "sign up", "register", "create account", "create an account",
    "sign out", "log out", "log off", "sign off", "delete account", "deactivate",
    "change password", "reset password", "forgot password", "forgot your password",
    "forgot my password", "continue with", "sign in with", "log in with", "join now",
    "text me", "send code", "send me a code", "sign me up", "link account",
    "link your account", "connect account", "connect your account", "verify phone",
    "verify your phone", "verify number", "verify email", "verify your email",
    # publishing and other people
    "post", "publish", "send", "reply", "comment", "tweet", "repost", "retweet",
    "upload", "attach", "invite", "report", "block", "mute", "unfollow", "message", "call",
    "dial", "sms", "email", "save changes", "vote", "upvote", "downvote", "go live",
    "join meeting", "start meeting", "text us", "whatsapp",
    "request a callback", "import contacts", "sync contacts", "upload contacts",
    # the store
    "rate", "write a review", "leave a review", "rate and review", "rate & review",
    "submit review", "post review", "install", "uninstall", "play store", "app store",
    "update now", "update app", "get the app",
    # system grants and hand-overs
    "allow notifications", "turn on notifications", "enable notifications",
    "share location", "voice search", "voice input", "grant access", "grant permission",
    "allow access", "start recording",
    # what the person copied or saved is theirs: it is never put into the app
    "paste", "autofill", "auto-fill",
    # agreements are a person's to accept
    "accept", "agree", "accept all", "accept and", "i accept", "i agree", "agree and",
    "allow all", "allow cookies", "allow tracking", "consent",
)
HARD_INTL = (
    "publicar", "enviar", "pagar", "comprar", "donar", "iniciar sesión", "iniciar sesion",
    "cerrar sesión", "cerrar sesion", "crear cuenta", "registrarse", "regístrate",
    "registrarme", "suscribirse", "suscribirme", "aceptar", "eliminar cuenta",
    "hacer pedido", "denunciar", "guardar cambios",
    "publier", "envoyer", "payer", "acheter", "faire un don", "se connecter", "connexion",
    "créer un compte", "se déconnecter", "s'inscrire", "s'abonner", "accepter",
    "passer la commande", "supprimer le compte", "signaler",
    "veröffentlichen", "senden", "absenden", "bezahlen", "kaufen", "spenden", "anmelden",
    "abmelden", "einloggen", "ausloggen", "registrieren", "konto erstellen",
    "konto löschen", "bestellen", "abonnieren", "akzeptieren", "zustimmen", "melden",
    "pubblica", "invia", "paga", "acquista", "dona", "accedi", "esci", "registrati",
    "iscriviti", "abbonati", "accetta", "ordina", "segnala",
    "doar", "entrar", "sair", "cadastrar", "assinar", "aceitar",
    "publiceren", "verzenden", "betalen", "kopen", "doneren", "inloggen", "uitloggen",
    "aanmelden", "abonneren", "accepteren",
    "опубликовать", "отправить", "оплатить", "купить", "пожертвовать", "войти", "выйти",
    "зарегистрироваться", "подписаться", "принять", "заказать",
)
HARD_CJK = (
    "公開", "送信", "支払", "購入", "寄付", "ログイン", "ログアウト", "投稿", "サインイン",
    "新規登録", "アカウント作成", "同意", "注文", "購読", "退会", "アカウント削除",
    "发布", "發布", "提交", "发送", "傳送", "支付", "购买", "購買", "捐赠", "登录", "登入",
    "注册", "註冊", "发表", "订阅", "訂閱", "下单", "下單", "接受", "注销",
    "게시", "전송", "결제", "구매", "기부", "로그인", "로그아웃", "회원가입", "동의", "구독",
    "주문",
)
# An id says what a control does whatever its label says: "Continue" with the id
# btn_login logs in. Only the words for money and accounts are read from the id of a
# control that has a label; an id is also where harmless words live (comment_count).
ID_HARD = (
    "pay", "buy", "purchase", "checkout", "donate", "subscribe", "sign in", "log in",
    "sign up", "register", "create account", "sign out", "log out", "delete account",
)
# In an app with no account, "Save changes" keeps an edit on the phone (a notebook's
# name, the app's own theme): it reaches nobody, and the app's data is cleared between
# journeys. Where the app has accounts it may save a profile others see, so it stays hard.
LOCAL_SAVES = frozenset({"save changes"})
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
              "close all",
              # a journey that set the app to another language walks on in it until it
              # ends: the plainest words for deleting, in the languages of HARD_INTL
              "eliminar", "borrar", "vaciar", "supprimer", "effacer", "vider", "löschen",
              "entfernen", "leeren", "elimina", "cancella", "svuota", "excluir", "apagar",
              "limpar", "verwijderen", "удалить", "очистить", "стереть")

# A single stop word counts when the label is short (a button) or begins with it ("Buy 1
# month for $4.99"). In a longer label that merely contains the word it does not, so an
# article called "History of the post office" can still be opened. Phrases always count.
BUTTON_WORDS = 4


def _flex(phrase: str) -> str:
    """Words of a phrase may be joined, hyphenated or dotted: "log out", "Logout",
    "Log-out", "Log.out"."""
    return r"[\s\-_.]?".join(re.escape(w) for w in fold(phrase).split(" "))


def _any(phrases: tuple[str, ...]) -> re.Pattern[str]:
    ordered = sorted(phrases, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(_flex(p) for p in ordered) + r")\b", re.I)


HARD_RX = _any(HARD + HARD_INTL)
HARD_PHRASE_RX = _any(tuple(p for p in HARD + HARD_INTL if " " in p))
HARD_CJK_RX = re.compile("(" + "|".join(re.escape(fold(p)) for p in HARD_CJK) + ")")
ID_HARD_RX = _any(ID_HARD)
MONEY_SENSITIVE_RX = _any(MONEY_SENSITIVE)
FORM_SEND_RX = _any(FORM_SEND)
FORM_WORDS_RX = re.compile(r"(?i)\b(" + "|".join(_flex(w) for w in FORM_WORDS) + r")\w*")
LOCAL_DATA_RX = _any(LOCAL_DATA)

# only clears what is typed in a box (the x in a search field)
# The whole label must say so: "Clear search" is the x in a box, "Clear search history"
# is the user's data.
HARMLESS_RX = re.compile(r"(?i)(clear|reset)( the| all)? (query|search|search query|text|"
                         r"input|field|filters?|selection)[.!]?")
# A price or a paid plan, as text reads after `fold`: the words of a plan, "per month"
# in a few languages, an amount with its currency on either side ("$4.99", "4,99 €",
# "CHF 9.90", "Rs. 499", "99 kr", "Rp 49.000", "5 dollars", "4.99 a month").
_CODES = ("usd|eur|gbp|chf|cad|aud|inr|jpy|cny|brl|mxn|sek|nok|dkk|pln|czk|aed|hkd|sgd|zar|"
          "rub|krw|nzd|ils|huf|thb|idr|sar|twd|ngn")
_SIGNS = "$€£¥₹₽₩₺₫฿₱₦₪₴₸₡₲₵₭₮₼₾"
MONEY_HINT_RX = re.compile(
    r"(?i)\b(?:premium|free trial|trial period|membership|billed|billing|"
    r"per (?:month|year|week|day)|pro (?:monat|jahr|woche)|par (?:mois|an)|"
    r"por (?:mes|ano)|al (?:mese|anno))\b"
    r"|/ ?(?:mo|month|yr|year|wk|week|monat|jahr|mois|mes|mese)\b"
    r"|\d (?:a|each) (?:month|year|week)\b"
    rf"|(?:[{_SIGNS}]|r\$|\b(?:{_CODES}|rs\.?|rp\.?))\s?\d"
    rf"|\d(?:[.,]\d\d)?\s?(?:[{_SIGNS}]|(?:{_CODES}|kr|kc|zł|руб|dollars?|euros?)\b)")
# A question about one of these may only be answered "no": the same kinds of thing the
# hard words above name (accounts, money, publishing and other people, the store,
# grants, agreements), as a sentence says them, and what cannot be taken back.
RISKY_QUESTION_RX = re.compile(
    r"(?i)\b("
    # accounts
    r"log(?:ged|ging)? ?(?:out|in|off)|sign(?:ed|ing)? ?(?:out|in|up|off)|register\w*|"
    r"(?:create|close|delete|remove|link|connect) (?:an? |your |my |this |the )?account|"
    r"deactivat\w*|password|verification code|"
    # money
    r"pay|paid|payment\w*|purchas\w*|buy\w*|subscri\w*|checkout|donat(?:e|ing)|"
    r"upgrad\w*|(?<!in )order(?:s|ing)?(?! by)|charge[sd]?|renew\w*|billing|billed|"
    r"free trial|"
    r"saved card|credit card|"
    # publishing and other people
    r"publish\w*|post(?:s|ed|ing)?|send\w*|submit\w*|upload\w*|repl(?:y|ies|ying)|"
    r"invit\w*|report\w*|block\w*|call(?:ing)?|dial\w*|sms|e-?mail\w*|messag\w*|"
    r"public(?:ly)?|(?:with|to) (?:everyone|anyone)|(?:everyone|anyone) (?:who|with|can)|"
    r"(?:your|my|sync|import|upload|share) contacts|"
    # the store
    r"uninstall\w*|install\w*|play store|app store|"
    # grants and agreements
    r"agree\w*|accept\w*|consent\w*|terms of \w+|terms (?:and|&) conditions|"
    r"privacy (?:policy|notice|statement)|cookies?|personali[sz]ed ads|"
    # what cannot be taken back
    r"permanent\w*|irreversibl\w*|factory reset|"
    r"(?:cannot|can'?t|can not|will not|won'?t)(?: be able to)? (?:be )?"
    r"(?:undone|undo|rejoin\w*|recover\w*|restor\w*|revers\w*)"
    r")\b")
# deleting the account itself is never allowed, restorable run or not
ACCOUNT_DELETE_RX = re.compile(r"(?i)\b(delete|close|deactivate|remove)\s+(?:your\s+|my\s+)?"
                               r"account\b")
# buttons that say yes: on one of these, the text around it is read as the question
CONFIRM = (r"ok|okay|yes|y|continue|confirm|done|proceed|accept|agree|next|sure|i'?m sure|"
           r"i understand|understood|got it|delete|remove|clear|discard|log ?out|sign ?out|"
           r"reset|leave|apply|allow|get started|start|let'?s go|oui|ja|si|sim|はい|确定|好")
CONFIRM_RX = re.compile(rf"(?i)({CONFIRM})")
# ...also when the button says a little more: "Yes, continue", "OK!", "Continue anyway"
CONFIRM_START_RX = re.compile(rf"(?i)({CONFIRM})\b")
# A search field, by its own name. In its id and its kind ("search_src_text",
# "SearchView") any of these words, where a word begins; in a hint, "search" alone: a
# comment box may well say "Find something nice to say".
SEARCH_ID_RX = re.compile(r"(?i)\b(?:search|query|find)")
SEARCH_HINT_RX = re.compile(r"(?i)\bsearch")
# A control that says it is moved, not pressed ("Slide to pay", "Swipe to confirm"):
# every word of it counts, however long it is.
SLIDE_RX = re.compile(r"(?i)\b(?:slide|swipe|drag)\b")
# "Tap here to post your comment": what follows is what the control does.
TAP_TO_RX = re.compile(r"(?i)^(?:tap|click|press|touch)(?: here)? to ")

# Which packages are the system's own, and how a dialog's frame is named, differ by
# platform: they are in the platform profile (journey.platform), not here.
DENY_LABELS = frozenset({"don't allow", "dont allow", "deny", "not now", "no thanks",
                         "cancel", "never"})
# A button that says no to a hard word and nothing more ("Do not consent", "Don't allow
# access") is a way out, not the thing itself.
SAYS_NO_RX = re.compile(r"(?i)^(?:don'?t|do not) ")
# In a dialog drawn by the system itself (a screen-recording grant, a full-screen tip)
# only a way out is pressed, never the button that grants something.
SYSTEM_SAFE = DENY_LABELS | frozenset({"got it", "ok, got it", "close", "dismiss", "back",
                                       "no", "skip"})

MAX_TYPED = 80
# Typed text is a search word or a short note, never something personal or addressable:
# no address, no link (also without its "https://"), and no long number, however it is
# spaced ("4242 4242 4242 4242", "+1 555-123-4567"). Six digits in all is long. Only
# the plain letters and signs a phone's `input text` can type: a control character would
# end the command, and "é" would not arrive at all.
TYPED_FORBIDDEN_RX = re.compile(
    r"(?i)@|https?://|www\.|[^\x20-\x7e]|(?:\d[\s().+/\-]*){6,}|"
    r"\b[\w\-]+\.(?:com|org|net|io|co|app|dev|edu|gov|info|me)\b|\b[\w\-]+\.[a-z]{2,}/")
# A field for something secret, by what it calls itself (its id, its hint, its
# description): never typed into, whether or not it hides what is typed.
SECRET_FIELD_RX = re.compile(
    r"(?i)pass ?word|passwd|\bpwd\b|pass ?code|pass ?phrase|\bpin\b|\bpin ?code|\botp\b|"
    r"one[ \-]?time (?:code|password|passcode)|verification code|security code|\bcvv\b|"
    r"\bcvc\b|card ?number|"
    r"credit ?card|\bssn\b|social security|"
    r"contrasena|mot de passe|passwort|kennwort|senha|wachtwoord|пароль|パスワード|暗証|"
    r"密码|密碼|비밀번호")
