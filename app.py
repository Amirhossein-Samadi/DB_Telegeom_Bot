import os
import random
import re
from datetime import datetime
from functools import wraps

import psycopg2
from psycopg2 import Error
import telebot
from telebot import types

BOT_TOKEN = os.environ.get("BOT_TOKEN")
DB_URI = os.environ.get("DB_URI")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

bot = telebot.TeleBot(BOT_TOKEN)

user_sessions = {}

ZIP_PATTERN = re.compile(r'^[0-9]{5}$')


def check_login(chat_id):
    return user_sessions.get(chat_id, False)


def login_required(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        if not check_login(message.chat.id):
            bot.send_message(message.chat.id, "لطفاً ابتدا وارد سیستم شوید.")
            ask_for_username(message)
            return
        return func(message, *args, **kwargs)
    return wrapper


def get_db_connection():
    try:
        return psycopg2.connect(DB_URI)
    except Error as e:
        print(f"خطا در اتصال به پایگاه داده: {e}")
        return None


def create_tables():
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cur = conn.cursor()

        cur.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'id_type') THEN
                    CREATE DOMAIN id_type AS VARCHAR(11);
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'tid_type') THEN
                    CREATE DOMAIN tid_type AS VARCHAR(6);
                END IF;
            END $$;
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS authors (
                au_id      id_type
                    CONSTRAINT upkcl_auidind PRIMARY KEY
                    CHECK (au_id ~ '^[0-9]{3}-[0-9]{2}-[0-9]{4}$'),
                au_lname   VARCHAR(40) NOT NULL,
                au_fname   VARCHAR(20) NOT NULL,
                phone      CHAR(12)    NOT NULL DEFAULT 'UNKNOWN',
                address    VARCHAR(40) NULL,
                city       VARCHAR(20) NULL,
                state      CHAR(2)     NULL,
                zip        CHAR(5)     NULL
                    CHECK (zip ~ '^[0-9]{5}$'),
                contract   BOOLEAN     NOT NULL
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS publishers (
                pub_id    CHAR(4) NOT NULL
                    CONSTRAINT upkcl_pubind PRIMARY KEY
                    CHECK (pub_id IN ('1389', '0736', '0877', '1622', '1756') OR pub_id ~ '^99[0-9]{2}$'),
                pub_name  VARCHAR(40) NULL,
                city      VARCHAR(20) NULL,
                state     CHAR(2)     NULL,
                country   VARCHAR(30) NULL DEFAULT 'USA'
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS titles (
                title_id   tid_type
                    CONSTRAINT upkcl_titleidind PRIMARY KEY,
                title      VARCHAR(80)    NOT NULL,
                type       CHAR(12)       NOT NULL DEFAULT 'UNDECIDED',
                pub_id     CHAR(4)        NULL
                    REFERENCES publishers(pub_id),
                price      NUMERIC(10, 2) NULL,
                advance    NUMERIC(10, 2) NULL,
                royalty    INTEGER        NULL,
                ytd_sales  INTEGER        NULL,
                notes      VARCHAR(200)   NULL,
                pubdate    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS titleauthor (
                au_id      id_type  REFERENCES authors(au_id),
                title_id   tid_type REFERENCES titles(title_id),
                au_ord     SMALLINT NULL CHECK (au_ord >= 0),
                royaltyper INTEGER  NULL,
                CONSTRAINT upkcl_taind PRIMARY KEY (au_id, title_id)
            );
        """)

        conn.commit()
        print("جداول با موفقیت ایجاد یا بررسی شدند.")
        cur.close()
    except Error as e:
        conn.rollback()
        print(f"خطا در ایجاد جداول: {e}")
    finally:
        if conn:
            conn.close()


def seed_initial_data():
    """وارد کردن داده‌های اولیه در شروع کار (فقط در صورت نبودن رکورد)"""
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cur = conn.cursor()

        authors_data = [
            ('409-56-7008', 'Bennet', 'Abraham', '415 658-9932', '6223 Bateman St.', 'Berkeley', 'CA', '94705', True),
            ('213-46-8915', 'Green', 'Marjorie', '415 986-7020', '309 63rd St. #411', 'Oakland', 'CA', '94618', True),
            ('238-95-7766', 'Carson', 'Cheryl', '415 548-7723', '589 Darwin Ln.', 'Berkeley', 'CA', '94705', True),
            ('998-72-3567', 'Ringer', 'Albert', '801 826-0752', '67 Seventh Av.', 'Salt Lake City', 'UT', '84152', True),
            ('899-46-2035', 'Ringer', 'Anne', '801 826-0752', '67 Seventh Av.', 'Salt Lake City', 'UT', '84152', True),
            ('722-51-5454', 'DeFrance', 'Michel', '219 547-9982', '3 Balding Pl.', 'Gary', 'IN', '46403', True),
            ('807-91-6654', 'Panteley', 'Sylvia', '301 946-8853', '1956 Arlington Pl.', 'Rockville', 'MD', '20853', True),
            ('893-72-1158', 'McBadden', 'Heather', '707 448-4982', '301 Putnam', 'Vacaville', 'CA', '95688', False),
            ('724-08-9931', 'Stringer', 'Dirk', '415 843-2991', '5420 Telegraph Av.', 'Oakland', 'CA', '94609', False),
            ('274-80-9391', 'Straight', 'Dean', '415 834-2919', '5420 College Av.', 'Oakland', 'CA', '94609', True),
            ('756-30-7391', 'Karsen', 'Livia', '415 534-9219', '5720 McAuley St.', 'Oakland', 'CA', '94609', True),
            ('724-80-9391', 'MacFeather', 'Stearns', '415 354-7128', '44 Upland Hts.', 'Oakland', 'CA', '94612', True),
            ('427-17-2319', 'Dull', 'Ann', '415 836-7128', '3410 Blonde St.', 'Palo Alto', 'CA', '94301', True),
            ('672-71-3249', 'Yokomoto', 'Akiko', '415 935-4228', '3 Silver Ct.', 'Walnut Creek', 'CA', '94595', True),
            ('267-41-2394', "O'Leary", 'Michael', '408 286-2428', '22 Cleveland Av. #14', 'San Jose', 'CA', '95128', True),
            ('472-27-2349', 'Gringlesby', 'Burt', '707 938-6445', 'PO Box 792', 'Covelo', 'CA', '95428', True),
            ('527-72-3246', 'Greene', 'Morningstar', '615 297-2723', '22 Graybar House Rd.', 'Nashville', 'TN', '37215', False),
            ('172-32-1176', 'White', 'Johnson', '408 496-7223', '10932 Bigge Rd.', 'Menlo Park', 'CA', '94025', True),
            ('712-45-1867', 'del Castillo', 'Innes', '615 996-8275', '2286 Cram Pl. #86', 'Ann Arbor', 'MI', '48105', True),
            ('846-92-7186', 'Hunter', 'Sheryl', '415 836-7128', '3410 Blonde St.', 'Palo Alto', 'CA', '94301', True),
            ('486-29-1786', 'Locksley', 'Charlene', '415 585-4620', '18 Broadway Av.', 'San Francisco', 'CA', '94130', True),
            ('648-92-1872', 'Blotchet-Halls', 'Reginald', '503 745-6402', '55 Hillsdale Bl.', 'Corvallis', 'OR', '97330', True),
            ('341-22-1782', 'Smith', 'Meander', '913 843-0462', '10 Mississippi Dr.', 'Lawrence', 'KS', '66044', False),
        ]
        cur.executemany("""
            INSERT INTO authors (au_id, au_lname, au_fname, phone, address, city, state, zip, contract)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (au_id) DO NOTHING
        """, authors_data)

        publishers_data = [
            ('0736', 'New Moon Books', 'Boston', 'MA', 'USA'),
            ('0877', 'Binnet & Hardley', 'Washington', 'DC', 'USA'),
            ('1389', 'Algodata Infosystems', 'Berkeley', 'CA', 'USA'),
            ('9952', 'Scootney Books', 'New York', 'NY', 'USA'),
            ('1622', 'Five Lakes Publishing', 'Chicago', 'IL', 'USA'),
            ('1756', 'Ramona Publishers', 'Dallas', 'TX', 'USA'),
            ('9901', 'GGG&G', 'München', None, 'Germany'),
            ('9999', 'Lucerne Publishing', 'Paris', None, 'France'),
        ]
        cur.executemany("""
            INSERT INTO publishers (pub_id, pub_name, city, state, country)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (pub_id) DO NOTHING
        """, publishers_data)

        titles_full = [
            ('PC8888', 'Secrets of Silicon Valley', 'popular_comp', '1389', 20.00, 8000.00, 10, 4095, "Muckraking reporting on the world's largest computer hardware and software manufacturers.", '1994-06-12'),
            ('BU1032', "The Busy Executive's Database Guide", 'business', '1389', 19.99, 5000.00, 10, 4095, 'An overview of available database systems with emphasis on common business applications. Illustrated.', '1991-06-12'),
            ('PS7777', 'Emotional Security: A New Algorithm', 'psychology', '0736', 7.99, 4000.00, 10, 3336, 'Protecting yourself and your loved ones from undue emotional stress in the modern world. Use of computer and nutritional aids emphasized.', '1991-06-12'),
            ('PS3333', 'Prolonged Data Deprivation: Four Case Studies', 'psychology', '0736', 19.99, 2000.00, 10, 4072, 'What happens when the data runs dry?  Searching evaluations of information-shortage effects.', '1991-06-12'),
            ('BU1111', 'Cooking with Computers: Surreptitious Balance Sheets', 'business', '1389', 11.95, 5000.00, 10, 3876, 'Helpful hints on how to use your electronic resources to the best advantage.', '1991-06-09'),
            ('MC2222', 'Silicon Valley Gastronomic Treats', 'mod_cook', '0877', 19.99, 0.00, 12, 2032, 'Favorite recipes for quick, easy, and elegant meals.', '1991-06-09'),
            ('TC7777', 'Sushi, Anyone?', 'trad_cook', '0877', 14.99, 8000.00, 10, 4095, 'Detailed instructions on how to make authentic Japanese sushi in your spare time.', '1991-06-12'),
            ('TC4203', 'Fifty Years in Buckingham Palace Kitchens', 'trad_cook', '0877', 11.95, 4000.00, 14, 15096, "More anecdotes from the Queen's favorite cook describing life among English royalty. Recipes, techniques, tender vignettes.", '1991-06-12'),
            ('PC1035', 'But Is It User Friendly?', 'popular_comp', '1389', 22.95, 7000.00, 16, 8780, "A survey of software for the naive user, focusing on the 'friendliness' of each.", '1991-06-30'),
            ('BU2075', 'You Can Combat Computer Stress!', 'business', '0736', 2.99, 10125.00, 24, 18722, 'The latest medical and psychological techniques for living with the electronic office. Easy-to-understand explanations.', '1991-06-30'),
            ('PS2091', 'Is Anger the Enemy?', 'psychology', '0736', 10.95, 2275.00, 12, 2045, 'Carefully researched study of the effects of strong emotions on the body. Metabolic charts included.', '1991-06-15'),
            ('PS2106', 'Life Without Fear', 'psychology', '0736', 7.00, 6000.00, 10, 111, 'New exercise, meditation, and nutritional techniques that can reduce the shock of daily interactions. Popular audience. Sample menus included, exercise video available separately.', '1991-10-05'),
            ('MC3021', 'The Gourmet Microwave', 'mod_cook', '0877', 2.99, 15000.00, 24, 22246, 'Traditional French gourmet recipes adapted for modern microwave cooking.', '1991-06-18'),
            ('TC3218', 'Onions, Leeks, and Garlic: Cooking Secrets of the Mediterranean', 'trad_cook', '0877', 20.95, 7000.00, 10, 375, 'Profusely illustrated in color, this makes a wonderful gift book for a cuisine-oriented friend.', '1991-10-21'),
            ('BU7832', 'Straight Talk About Computers', 'business', '1389', 19.99, 5000.00, 10, 4095, 'Annotated analysis of what computers can do for you: a no-hype guide for the critical user.', '1991-06-22'),
            ('PS1372', 'Computer Phobic AND Non-Phobic Individuals: Behavior Variations', 'psychology', '0877', 21.59, 7000.00, 10, 375, "A must for the specialist, this book examines the difference between those who hate and fear computers and those who don't.", '1991-10-21'),
        ]
        cur.executemany("""
            INSERT INTO titles (title_id, title, type, pub_id, price, advance, royalty, ytd_sales, notes, pubdate)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (title_id) DO NOTHING
        """, titles_full)

        cur.execute("""
            INSERT INTO titles (title_id, title, pub_id)
            VALUES ('MC3026', 'The Psychology of Computer Cooking', '0877')
            ON CONFLICT (title_id) DO NOTHING
        """)
        cur.execute("""
            INSERT INTO titles (title_id, title, type, pub_id, notes)
            VALUES ('PC9999', 'Net Etiquette', 'popular_comp', '1389', 'A must-read for computer conferencing.')
            ON CONFLICT (title_id) DO NOTHING
        """)

        titleauthor_data = [
            ('409-56-7008', 'BU1032', 1, 60),
            ('486-29-1786', 'PS7777', 1, 100),
            ('486-29-1786', 'PC9999', 1, 100),
            ('712-45-1867', 'MC2222', 1, 100),
            ('172-32-1176', 'PS3333', 1, 100),
            ('213-46-8915', 'BU1032', 2, 40),
            ('238-95-7766', 'PC1035', 1, 100),
            ('213-46-8915', 'BU2075', 1, 100),
            ('998-72-3567', 'PS2091', 1, 50),
            ('899-46-2035', 'PS2091', 2, 50),
            ('998-72-3567', 'PS2106', 1, 100),
            ('722-51-5454', 'MC3021', 1, 75),
            ('899-46-2035', 'MC3021', 2, 25),
            ('807-91-6654', 'TC3218', 1, 100),
            ('274-80-9391', 'BU7832', 1, 100),
            ('427-17-2319', 'PC8888', 1, 50),
            ('846-92-7186', 'PC8888', 2, 50),
            ('756-30-7391', 'PS1372', 1, 75),
            ('724-80-9391', 'PS1372', 2, 25),
            ('724-80-9391', 'BU1111', 1, 60),
            ('267-41-2394', 'BU1111', 2, 40),
            ('672-71-3249', 'TC7777', 1, 40),
            ('267-41-2394', 'TC7777', 2, 30),
            ('472-27-2349', 'TC7777', 3, 30),
            ('648-92-1872', 'TC4203', 1, 100),
        ]
        cur.executemany("""
            INSERT INTO titleauthor (au_id, title_id, au_ord, royaltyper)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (au_id, title_id) DO NOTHING
        """, titleauthor_data)

        conn.commit()
        print("داده‌های اولیه با موفقیت بررسی/اضافه شدند.")
        cur.close()
    except Error as e:
        conn.rollback()
        print(f"خطا در وارد کردن داده‌های اولیه: {e}")
    finally:
        if conn:
            conn.close()


# --------------------Automatic ID Generation --------------------

def generate_au_id(cur):
    """تولید خودکار au_id یکتا با فرمت XXX-XX-XXXX"""
    while True:
        candidate = f"{random.randint(100, 999)}-{random.randint(10, 99)}-{random.randint(1000, 9999)}"
        cur.execute("SELECT 1 FROM authors WHERE au_id = %s", (candidate,))
        if not cur.fetchone():
            return candidate


def generate_pub_id(cur):
    """تولید خودکار اولین pub_id آزاد با الگوی 99XX"""
    cur.execute("SELECT pub_id FROM publishers WHERE pub_id ~ '^99[0-9]{2}$'")
    used = {row[0].strip() for row in cur.fetchall()}
    for num in range(0, 100):
        candidate = f"99{num:02d}"
        if candidate not in used:
            return candidate
    raise RuntimeError("ظرفیت کدهای خودکار 9900 تا 9999 تکمیل شده است.")


def generate_title_id(cur, book_type):
    """تولید خودکار title_id یکتا (۶ کاراکتر مثل BU4821)"""
    clean = re.sub(r'[^A-Za-z]', '', (book_type or '').upper())
    prefix = clean[:2] if len(clean) >= 2 else 'BK'
    while True:
        candidate = f"{prefix}{random.randint(1000, 9999)}"
        cur.execute("SELECT 1 FROM titles WHERE title_id = %s", (candidate,))
        if not cur.fetchone():
            return candidate


# --------------------  Tools --------------------

def send_long_message(chat_id, text, reply_markup=None):
    max_len = 4000
    for i in range(0, len(text), max_len):
        markup = reply_markup if i + max_len >= len(text) else None
        bot.send_message(chat_id, text[i:i + max_len], reply_markup=markup)


def parse_optional_text(text):
    val = (text or "").strip()
    if val in ("", "-", "رد", "ندارد"):
        return None
    return val


def login_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    markup.add(types.KeyboardButton('ورود به سیستم'))
    return markup


def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    buttons = [
        types.KeyboardButton('لیست نویسندگان'),
        types.KeyboardButton('ثبت نویسنده'),
        types.KeyboardButton('لیست ناشران'),
        types.KeyboardButton('ثبت ناشر'),
        types.KeyboardButton('لیست کتاب‌ها'),
        types.KeyboardButton('ثبت کتاب'),
        types.KeyboardButton('لیست روابط کتاب-نویسنده'),
        types.KeyboardButton('گزارش ترکیبی کتاب‌ها (JOIN)'),
        types.KeyboardButton('خروج از سیستم'),
    ]
    markup.add(*buttons)
    return markup


# -------------------- Entry and Exit--------------------

@bot.message_handler(commands=['start', 'login'])
def start_command(message):
    chat_id = message.chat.id
    if check_login(chat_id):
        send_welcome(message)
        return
    bot.send_message(
        chat_id,
        "به سیستم مدیریت انتشارات خوش آمدید!\nلطفاً برای ادامه وارد سیستم شوید:",
        reply_markup=login_menu()
    )


@bot.message_handler(func=lambda message: message.text == 'ورود به سیستم')
def ask_for_username(message):
    msg = bot.send_message(
        message.chat.id,
        "نام کاربری را وارد کنید:",
        reply_markup=types.ReplyKeyboardRemove()
    )
    bot.register_next_step_handler(msg, process_username)


def process_username(message):
    username = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "رمز عبور را وارد کنید:")
    bot.register_next_step_handler(msg, process_password, username)


def process_password(message, username):
    chat_id = message.chat.id
    password = (message.text or "").strip()

    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        user_sessions[chat_id] = True
        bot.send_message(chat_id, "ورود موفقیت‌آمیز بود!")
        send_welcome(message)
    else:
        bot.send_message(chat_id, "نام کاربری یا رمز عبور اشتباه است.")
        ask_for_username(message)


@bot.message_handler(func=lambda message: message.text == 'خروج از سیستم')
@login_required
def logout_command(message):
    user_sessions.pop(message.chat.id, None)
    bot.send_message(message.chat.id, "با موفقیت از سیستم خارج شدید.", reply_markup=login_menu())


@bot.message_handler(commands=['menu', 'help'])
@login_required
def send_welcome(message):
    bot.send_message(
        message.chat.id,
        "سیستم مدیریت انتشارات\nلطفاً یکی از گزینه‌های زیر را انتخاب کنید:\n(کدها/IDها خودکار ساخته می‌شوند؛ برای فیلدهای اختیاری - بفرستید)",
        reply_markup=main_menu()
    )


# -------------------- 1. Authors table (auto-incrementing ID)--------------------

@bot.message_handler(func=lambda message: message.text == 'لیست نویسندگان')
@login_required
def list_authors(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT au_id, au_fname, au_lname, phone, city, state, zip, contract
            FROM authors
            ORDER BY au_lname, au_fname
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ نویسنده‌ای ثبت نشده است.")
            return

        response = "لیست نویسندگان:\n\n"
        for r in rows:
            contract_txt = "بله" if r[7] else "خیر"
            response += (
                f"کد: {r[0]}\n"
                f"نام: {r[1]} {r[2]}\n"
                f"تلفن: {(r[3] or '').strip()}\n"
                f"شهر/ایالت/کدپستی: {r[4] or '-'} / {(r[5] or '-').strip()} / {(r[6] or '-').strip()}\n"
                f"قرارداد فعال: {contract_txt}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت نویسندگان: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت نویسنده')
@login_required
def add_author_start(message):
    msg = bot.send_message(
        message.chat.id,
        "کد نویسنده به‌صورت خودکار ساخته می‌شود.\nنام کوچک نویسنده (au_fname) را وارد کنید:"
    )
    bot.register_next_step_handler(msg, process_au_fname)


def process_au_fname(message):
    au_fname = (message.text or "").strip()
    if not au_fname or len(au_fname) > 20:
        bot.send_message(message.chat.id, "نام نامعتبر است (حداکثر ۲۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "نام خانوادگی نویسنده (au_lname) را وارد کنید:")
    bot.register_next_step_handler(msg, process_au_lname, au_fname)


def process_au_lname(message, au_fname):
    au_lname = (message.text or "").strip()
    if not au_lname or len(au_lname) > 40:
        bot.send_message(message.chat.id, "نام خانوادگی نامعتبر است (حداکثر ۴۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "تلفن (حداکثر ۱۲ کاراکتر، برای پیش‌فرض UNKNOWN علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_au_phone, au_fname, au_lname)


def process_au_phone(message, au_fname, au_lname):
    phone = parse_optional_text(message.text) or 'UNKNOWN'
    if len(phone) > 12:
        phone = phone[:12]
    msg = bot.send_message(message.chat.id, "آدرس (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_address, au_fname, au_lname, phone)


def process_au_address(message, au_fname, au_lname, phone):
    address = parse_optional_text(message.text)
    if address and len(address) > 40:
        address = address[:40]
    msg = bot.send_message(message.chat.id, "شهر (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_city, au_fname, au_lname, phone, address)


def process_au_city(message, au_fname, au_lname, phone, address):
    city = parse_optional_text(message.text)
    if city and len(city) > 20:
        city = city[:20]
    msg = bot.send_message(message.chat.id, "کد ایالت ۲ حرفی مثل CA (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_state, au_fname, au_lname, phone, address, city)


def process_au_state(message, au_fname, au_lname, phone, address, city):
    state = parse_optional_text(message.text)
    if state:
        state = state.upper()[:2]
    msg = bot.send_message(message.chat.id, "کد پستی ۵ رقمی مثل 94105 (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_zip, au_fname, au_lname, phone, address, city, state)


def process_au_zip(message, au_fname, au_lname, phone, address, city, state):
    zip_code = parse_optional_text(message.text)
    if zip_code and not ZIP_PATTERN.match(zip_code):
        bot.send_message(message.chat.id, "کد پستی باید دقیقاً ۵ رقم باشد.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "آیا قرارداد دارد؟ (بله / خیر یا true / false):")
    bot.register_next_step_handler(msg, process_au_contract, au_fname, au_lname, phone, address, city, state, zip_code)


def process_au_contract(message, au_fname, au_lname, phone, address, city, state, zip_code):
    val = (message.text or "").strip().lower()
    if val in ('بله', 'true', '1', 'yes', 'y'):
        contract = True
    elif val in ('خیر', 'false', '0', 'no', 'n'):
        contract = False
    else:
        bot.send_message(message.chat.id, "لطفاً فقط «بله» یا «خیر» وارد کنید.", reply_markup=main_menu())
        return

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        au_id = generate_au_id(cur)
        cur.execute("""
            INSERT INTO authors (au_id, au_lname, au_fname, phone, address, city, state, zip, contract)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (au_id, au_lname, au_fname, phone, address, city, state, zip_code, contract))
        conn.commit()
        cur.close()
        bot.send_message(
            message.chat.id,
            f"نویسنده {au_fname} {au_lname} با کد خودکار {au_id} ثبت شد.",
            reply_markup=main_menu()
        )
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت نویسنده: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 2. Publishers table (auto-generated ID) --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست ناشران')
@login_required
def list_publishers(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT pub_id, pub_name, city, state, country
            FROM publishers
            ORDER BY pub_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ ناشری ثبت نشده است.")
            return

        response = "لیست ناشران:\n\n"
        for r in rows:
            response += (
                f"کد ناشر: {r[0].strip()}\n"
                f"نام: {r[1] or '-'}\n"
                f"مکان: {r[2] or '-'}, {(r[3] or '-').strip()}, {r[4] or '-'}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت ناشران: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت ناشر')
@login_required
def add_publisher_start(message):
    msg = bot.send_message(
        message.chat.id,
        "کد ناشر به‌صورت خودکار (در بازه 99XX) ساخته می‌شود.\nنام ناشر (pub_name) را وارد کنید (اختیاری، یا -):"
    )
    bot.register_next_step_handler(msg, process_pub_name)


def process_pub_name(message):
    pub_name = parse_optional_text(message.text)
    if pub_name and len(pub_name) > 40:
        pub_name = pub_name[:40]
    msg = bot.send_message(message.chat.id, "شهر (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_pub_city, pub_name)


def process_pub_city(message, pub_name):
    city = parse_optional_text(message.text)
    if city and len(city) > 20:
        city = city[:20]
    msg = bot.send_message(message.chat.id, "کد ایالت ۲ حرفی (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_pub_state, pub_name, city)


def process_pub_state(message, pub_name, city):
    state = parse_optional_text(message.text)
    if state:
        state = state.upper()[:2]
    msg = bot.send_message(message.chat.id, "کشور (برای پیش‌فرض USA علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_pub_country, pub_name, city, state)


def process_pub_country(message, pub_name, city, state):
    country = parse_optional_text(message.text) or 'USA'
    if len(country) > 30:
        country = country[:30]

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        pub_id = generate_pub_id(cur)
        cur.execute("""
            INSERT INTO publishers (pub_id, pub_name, city, state, country)
            VALUES (%s, %s, %s, %s, %s)
        """, (pub_id, pub_name, city, state, country))
        conn.commit()
        cur.close()
        bot.send_message(
            message.chat.id,
            f"ناشر {pub_name or pub_id} با کد خودکار {pub_id} ثبت شد.",
            reply_markup=main_menu()
        )
    except (Error, RuntimeError) as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت ناشر: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 3. Titles table (auto-generated ID) --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست کتاب‌ها')
@login_required
def list_titles(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT title_id, title, type, pub_id, price, ytd_sales, pubdate
            FROM titles
            ORDER BY title_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ کتابی ثبت نشده است.")
            return

        response = "لیست کتاب‌ها (titles):\n\n"
        for r in rows:
            pubdate = r[6].strftime('%Y-%m-%d') if r[6] else '-'
            price = f"{r[4]}" if r[4] is not None else '-'
            sales = f"{r[5]}" if r[5] is not None else '-'
            response += (
                f"کد کتاب: {r[0]}\n"
                f"عنوان: {r[1]}\n"
                f"دسته‌بندی: {(r[2] or '').strip()}\n"
                f"کد ناشر: {(r[3] or '-').strip()}\n"
                f"قیمت: {price} | فروش سال: {sales}\n"
                f"تاریخ انتشار: {pubdate}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت کتاب‌ها: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت کتاب')
@login_required
def add_title_start(message):
    msg = bot.send_message(
        message.chat.id,
        "کد کتاب به‌صورت خودکار ساخته می‌شود.\nعنوان کتاب (title) را وارد کنید:"
    )
    bot.register_next_step_handler(msg, process_title_name)


def process_title_name(message):
    title = (message.text or "").strip()
    if not title or len(title) > 80:
        bot.send_message(message.chat.id, "عنوان نامعتبر است (حداکثر ۸۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "دسته‌بندی (type، حداکثر ۱۲ کاراکتر؛ برای UNDECIDED علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_title_type, title)


def process_title_type(message, title):
    t_type = parse_optional_text(message.text) or 'UNDECIDED'
    if len(t_type) > 12:
        t_type = t_type[:12]
    msg = bot.send_message(message.chat.id, "کد ناشر (pub_id) که قبلاً ثبت شده (مثلاً 1389، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_pub_id, title, t_type)


def process_title_pub_id(message, title, t_type):
    pub_id = parse_optional_text(message.text)
    msg = bot.send_message(message.chat.id, "قیمت کتاب (مثلاً 19.99، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_price, title, t_type, pub_id)


def process_title_price(message, title, t_type, pub_id):
    price_txt = parse_optional_text(message.text)
    price = None
    if price_txt is not None:
        try:
            price = float(price_txt)
        except ValueError:
            bot.send_message(message.chat.id, "قیمت باید عدد باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "مبلغ پیش‌پرداخت (advance، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_advance, title, t_type, pub_id, price)


def process_title_advance(message, title, t_type, pub_id, price):
    adv_txt = parse_optional_text(message.text)
    advance = None
    if adv_txt is not None:
        try:
            advance = float(adv_txt)
        except ValueError:
            bot.send_message(message.chat.id, "مبلغ پیش‌پرداخت باید عدد باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "درصد حق‌التألیف (royalty عدد صحیح، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_royalty, title, t_type, pub_id, price, advance)


def process_title_royalty(message, title, t_type, pub_id, price, advance):
    roy_txt = parse_optional_text(message.text)
    royalty = None
    if roy_txt is not None:
        try:
            royalty = int(roy_txt)
        except ValueError:
            bot.send_message(message.chat.id, "royalty باید عدد صحیح باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "تعداد فروش سال (ytd_sales عدد صحیح، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_sales, title, t_type, pub_id, price, advance, royalty)


def process_title_sales(message, title, t_type, pub_id, price, advance, royalty):
    sales_txt = parse_optional_text(message.text)
    ytd_sales = None
    if sales_txt is not None:
        try:
            ytd_sales = int(sales_txt)
        except ValueError:
            bot.send_message(message.chat.id, "ytd_sales باید عدد صحیح باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "توضیحات (notes، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_notes, title, t_type, pub_id, price, advance, royalty, ytd_sales)


def process_title_notes(message, title, t_type, pub_id, price, advance, royalty, ytd_sales):
    notes = parse_optional_text(message.text)
    if notes and len(notes) > 200:
        notes = notes[:200]

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        title_id = generate_title_id(cur, t_type)
        cur.execute("""
            INSERT INTO titles (title_id, title, type, pub_id, price, advance, royalty, ytd_sales, notes, pubdate)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (title_id, title, t_type, pub_id, price, advance, royalty, ytd_sales, notes, datetime.now()))
        conn.commit()
        cur.close()
        bot.send_message(
            message.chat.id,
            f"کتاب «{title}» با کد خودکار {title_id} ثبت شد.",
            reply_markup=main_menu()
        )
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت کتاب: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 4. Displaying Relational Tables (Read-Only) --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست روابط کتاب-نویسنده')
@login_required
def list_titleauthor(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT ta.au_id, a.au_fname, a.au_lname, ta.title_id, t.title, ta.au_ord, ta.royaltyper
            FROM titleauthor ta
            JOIN authors a ON ta.au_id = a.au_id
            JOIN titles t ON ta.title_id = t.title_id
            ORDER BY ta.title_id, ta.au_ord NULLS LAST
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ رابطه‌ای در titleauthor ثبت نشده است.")
            return

        response = "لیست روابط کتاب و نویسنده (titleauthor):\n\n"
        for r in rows:
            response += (
                f"کتاب: {r[4]} ({r[3]})\n"
                f"نویسنده: {r[1]} {r[2]} ({r[0]})\n"
                f"ترتیب نویسنده (au_ord): {r[5] if r[5] is not None else '-'}\n"
                f"درصد سهم (royaltyper): {r[6] if r[6] is not None else '-'}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت اطلاعات: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'گزارش ترکیبی کتاب‌ها (JOIN)')
@login_required
def joined_report(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT
                t.title_id,
                t.title,
                COALESCE(p.pub_name, 'نامشخص') AS publisher_name,
                COALESCE(
                    STRING_AGG(a.au_fname || ' ' || a.au_lname, ', ' ORDER BY ta.au_ord NULLS LAST),
                    'ثبت نشده'
                ) AS authors_list,
                t.price
            FROM titles t
            LEFT JOIN publishers p ON t.pub_id = p.pub_id
            LEFT JOIN titleauthor ta ON t.title_id = ta.title_id
            LEFT JOIN authors a ON ta.au_id = a.au_id
            GROUP BY t.title_id, t.title, p.pub_name, t.price
            ORDER BY t.title_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هنوز کتابی برای گزارش ثبت نشده است.")
            return

        response = "گزارش ترکیبی کتاب‌ها، ناشران و نویسندگان:\n\n"
        for r in rows:
            price = f"{r[4]}" if r[4] is not None else '-'
            response += (
                f"کد کتاب: {r[0]}\n"
                f"عنوان: {r[1]}\n"
                f"ناشر: {r[2]}\n"
                f"نویسنده(ها): {r[3]}\n"
                f"قیمت: {price}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در اجرای کوئری ترکیبی: {e}")
    finally:
        if conn:
            conn.close()


if __name__ == '__main__':
    create_tables()
    seed_initial_data()
    print("Running .....")
    bot.polling(none_stop=True)
