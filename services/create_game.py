from services.init_db import connection


def active_game(chat_id):
    with connection() as db:
        return db.execute("""SELECT id, telegram_id FROM games
                             WHERE chat_id=? AND status IN ('waiting','playing')""",
                          (chat_id,)).fetchone()


def create_game(chat_id, categories, difficulty):
    with connection(write=True) as db:
        if db.execute("""SELECT 1 FROM games WHERE chat_id=?
                         AND status IN ('waiting','playing')""", (chat_id,)).fetchone():
            return None

        row = None
        if categories:
            marks = ",".join("?" for _ in categories)
            row = db.execute(f"""SELECT word FROM words WHERE difficulty=?
                                 AND category_id IN ({marks}) ORDER BY RANDOM() LIMIT 1""",
                             (difficulty, *categories)).fetchone()
        if not row:
            row = db.execute("""SELECT word FROM words WHERE difficulty=?
                                ORDER BY RANDOM() LIMIT 1""", (difficulty,)).fetchone()
        if not row:
            raise LookupError("Нет слов этой сложности")
        return db.execute("INSERT INTO games(chat_id, word, status) VALUES (?, ?, 'waiting')",
                          (chat_id, row[0])).lastrowid


def claim_word(chat_id, game_id, user_id):
    with connection(write=True) as db:
        db.execute("""UPDATE games SET telegram_id=?, status='playing'
                      WHERE chat_id=? AND id=? AND status='waiting' AND telegram_id IS NULL""",
                   (user_id, chat_id, game_id))
        row = db.execute("""SELECT telegram_id, word FROM games
                            WHERE chat_id=? AND id=? AND status='playing'""",
                         (chat_id, game_id)).fetchone()
        if not row:
            return "Игра закончена или кнопка устарела."
        return f"🤫{row[1]}🤫" if row[0] == user_id else "Иди угадывай"


def guess(chat_id, user_id, answer):
    with connection(write=True) as db:
        row = db.execute("""SELECT id, telegram_id, word FROM games
                            WHERE chat_id=? AND status='playing'""", (chat_id,)).fetchone()
        if not row:
            return "Сейчас нет раунда с ведущим."
        if row[1] == user_id:
            return "Ведущий не может угадывать."
        if answer.strip().casefold() != row[2].casefold():
            return "Нет, попробуй другое слово!"
        db.execute("UPDATE games SET status='ended' WHERE id=?", (row[0],))
        return "Всё правильно!"


def cancel_game(chat_id, game_id, user_id, admin):
    with connection(write=True) as db:
        return db.execute("""UPDATE games SET status='cancelled'
                             WHERE chat_id=? AND id=? AND status IN ('waiting','playing')
                             AND (telegram_id=? OR ?)""",
                          (chat_id, game_id, user_id, admin)).rowcount == 1
