import asyncio
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.types import Message, Update

import bot
from services import init_db as database
from services.create_game import active_game, cancel_game, claim_word, create_game, guess


class GameTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(database, "DB", Path(temp.name) / "db" / "test.db"))
        database.init_db()

    def test_restart(self):
        game = create_game(-1, [1], "easy")
        secret = claim_word(-1, game, 10)
        with database.connection() as db:
            words = db.execute("SELECT * FROM words").fetchall()
        self.assertTrue(words)
        database.init_db()
        with database.connection() as db:
            self.assertEqual(words, db.execute("SELECT * FROM words").fetchall())
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(secret, claim_word(-1, game, 10))

    def test_legacy_duplicates(self):
        with database.connection(write=True) as db:
            db.execute("DROP INDEX active_game")
            db.execute("DROP INDEX unique_word")
            db.execute("""INSERT INTO words(word, category_id, difficulty)
                          SELECT word, category_id, difficulty FROM words LIMIT 1""")
            db.executemany("INSERT INTO games(chat_id, word, telegram_id) VALUES (-1, ?, 99)",
                           [("первое",), ("второе",)])
        database.init_db()
        self.assertEqual(active_game(-1), (2, None))
        self.assertEqual(claim_word(-1, 2, 10), "🤫второе🤫")
        with database.connection() as db:
            self.assertEqual(db.execute("SELECT status FROM games WHERE id=1").fetchone(),
                             ("cancelled",))

    def test_rights_and_chats(self):
        game = create_game(-1, [], "easy")
        other = create_game(-2, [], "hard")
        guess(-1, 11, "кот")
        self.assertEqual(active_game(-1), (game, None))
        self.assertNotIn("🤫", claim_word(-2, game, 11))
        secret = claim_word(-1, game, 10).strip("🤫")
        self.assertNotIn("🤫", claim_word(-1, game, 11))
        guess(-1, 10, secret)
        guess(-1, 11, "ошибка")
        self.assertFalse(cancel_game(-1, game, 11, False))
        self.assertEqual(active_game(-1), (game, 10))
        self.assertEqual(guess(-1, 11, secret.upper()), "Всё правильно!")
        self.assertEqual(active_game(-2), (other, None))
        new = create_game(-1, [], "medium")
        self.assertNotIn("🤫", claim_word(-1, game, 11))
        self.assertEqual(active_game(-1), (new, None))
        self.assertTrue(cancel_game(-1, new, 11, True))

    def test_competing_players(self):
        with ThreadPoolExecutor(4) as pool:
            games = list(pool.map(lambda _: create_game(-1, [], "easy"), range(6)))
            self.assertEqual(games.count(None), 5)
            game = active_game(-1)[0]
            replies = list(pool.map(lambda user: claim_word(-1, game, user), range(6)))
            secrets = [s.strip("🤫") for s in replies if "🤫" in s]
            self.assertEqual(len(secrets), 1)
            replies = list(pool.map(lambda user: guess(-1, user, secrets[0]), range(10, 16)))
            self.assertEqual(replies.count("Всё правильно!"), 1)

    def test_empty_level(self):
        with database.connection(write=True) as db:
            db.execute("DELETE FROM words")
        with self.assertRaises(LookupError):
            create_game(-1, [], "easy")
        self.assertIsNone(active_game(-1))

    def test_dispatch(self):
        asyncio.run(self.dispatch())

    async def dispatch(self):
        client = Bot("123:test", session=AsyncMock())
        msg = dict(message_id=7, date=1000, chat=dict(id=-5, type="group"))
        client.session.return_value = Message(**msg)

        async def send(user, action):
            sender = dict(id=user, is_bot=False, first_name="Player")
            if action.startswith("/"):
                data = {"message": {**msg, "from": sender, "text": action}}
            else:
                data = {"callback_query": {"id": "1", "from": sender, "message": msg,
                                           "chat_instance": "chat", "data": action}}
            client.session.reset_mock()
            await bot.dp.feed_update(client, Update(update_id=1, **data))
            return client.session.call_args.args[1]

        await send(1, "/newgame")
        self.assertEqual((await send(2, "easy")).text, bot.STALE)
        await send(1, "easy")
        await send(1, "category:1")
        self.assertEqual((await send(2, "confirm")).text, bot.STALE)
        await send(1, "confirm")
        game = active_game(-5)[0]
        self.assertEqual((await send(1, "confirm")).text, bot.STALE)
        reply = await send(2, f"get_word:{game}")
        self.assertTrue(reply.show_alert)
        self.assertIn("🤫", reply.text)
        self.assertNotIn("🤫", (await send(1, f"get_word:{game}")).text)
        client.session.return_value = []
        await send(1, "/cancel")
        self.assertEqual(active_game(-5), (game, 2))
        await send(2, "/cancel")
        self.assertIsNone(active_game(-5))
        with patch("bot.active_game", side_effect=sqlite3.OperationalError()), self.assertLogs():
            self.assertIn("База", (await send(1, "/newgame")).text)
