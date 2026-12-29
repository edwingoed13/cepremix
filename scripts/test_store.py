"""Canciones y salas en SQLite: importación de los JSON sin pérdidas, transacciones y concurrencia."""

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import store

TRACKS = {
    "a": {"id": "a", "title": "Ñandú «á»", "seconds": 180, "duration": 180, "mode": "hybrid", "timestamp": 1.5, "uploader": None},
    "b": {"id": "b", "title": "B", "seconds": 0, "duration": 0, "mode": "unavailable", "error": "x"},
    "c": {"id": "c", "title": "C", "seconds": 61.5, "duration": 60, "stream_url": "https://x", "views": [1, 2]},
    "búsqueda rara": {"id": "otro", "title": "D"},
}
ROOMS = {
    "default": {"id": "default", "name": "Sala", "created_by": None, "is_public": True, "password_hash": None, "queue": ["c", "a"]},
    "p1": {"id": "p1", "name": "Privada", "created_by": "u", "is_public": False, "password_hash": "h", "owner_token_hash": "o", "queue": []},
}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, "t.db")

    def write(self, name, data):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def open(self):
        store.init(self.db, self.dir)

    def test_imports_json_once_without_losing_anything(self):
        self.write("db.json", TRACKS)
        self.write("rooms.json", ROOMS)
        self.write("sessions.json", {"t1": {"room_id": "p1", "created_at": 5}, "t2": {"room_id": "borrada", "created_at": 5}})
        self.open()
        for key, rec in TRACKS.items():
            self.assertEqual(store.get_track(key), rec)
        for key, room in ROOMS.items():
            self.assertEqual({k: v for k, v in store.get_room(key).items() if k in room}, room)
        self.assertEqual(store.get_room_session("t1")["room_id"], "p1")
        self.assertIsNone(store.get_room_session("t2"))
        store.delete_room("p1")
        self.assertIsNone(store.get_room_session("t1"))
        self.open()  # reiniciar no resucita lo borrado
        self.assertIsNone(store.get_room("p1"))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "db.json")))

    def test_who_requested_or_searched(self):
        # base de antes, sin las columnas nuevas
        old = sqlite3.connect(self.db)
        old.execute("CREATE TABLE tracks (id TEXT PRIMARY KEY, title TEXT, uploader TEXT, seconds REAL, thumbnail TEXT, "
                    "mode TEXT, timestamp REAL, extra TEXT NOT NULL DEFAULT '{}')")
        old.execute("INSERT INTO tracks (id, title) VALUES ('a', 'Canción')")
        old.commit(), old.close()
        self.open(), self.open()
        ana, luis = {"id": "1", "username": "ana"}, {"id": "2", "username": "luis"}
        store.log_request("a", ana, "default")
        store.log_request("a", luis, "default")
        store.save_track({**store.get_track("a"), "title": "Canción 2"})  # no borra quién la pidió
        for text in ("ro", "roxe", "Roxette", "Roxette", "Rox"):
            store.log_search(text, ana)
        store.log_search("roxette hits", luis)
        store.log_search("shakira", ana)
        store.log_search("nadie", None)
        store.log_request("a", None, "default")
        rows = [tuple(r) for r in store._rows("SELECT username, action, COALESCE(query, track_id) FROM track_requests ORDER BY id")]
        self.assertEqual(rows, [("ana", "pidio", "a"), ("luis", "pidio", "a"), ("ana", "busco", "Roxette"),
                                ("luis", "busco", "roxette hits"), ("ana", "busco", "shakira"), ("invitado", "pidio", "a")])
        self.assertEqual(store._rows("SELECT requested_by FROM tracks")[0][0], "invitado")
        self.assertIn("Canción 2", [r["musica"] for r in store._rows("SELECT * FROM pedidos")])
        self.assertNotIn("requested_by", store.all_tracks()[0])  # la API pública no lo enseña

    def test_damaged_json_is_kept_and_retried(self):
        self.write("db.json", '{"a": {"id"')
        self.open()
        self.assertEqual(store.all_tracks(), [])
        self.write("db.json", TRACKS)
        self.open()
        self.assertEqual(store.track_counts(), {"total": 4, "unavailable": 1})

    def test_import_is_all_or_nothing(self):
        self.write("rooms.json", {**ROOMS, "mala": {"queue": [{"no": "texto"}]}})
        with self.assertRaises(Exception):
            self.open()
        self.assertEqual(store.list_rooms(), [])

    def test_tracks_and_rooms(self):
        self.open()
        for rec in TRACKS.values():
            store.save_track(rec)
        self.assertEqual([t["id"] for t in store.get_tracks(["c", "nada", "a"])], ["c", "a"])
        self.assertEqual(store.update_track("a", title="Z", seconds=9, duration=9)["title"], "Z")
        self.assertEqual(store.get_track("a")["duration"], 9)
        self.assertIsNone(store.update_track("nada", title="Z"))
        self.assertEqual((store.delete_unavailable_tracks(), store.delete_tracks(["c", "nada"])), (1, 1))
        store.save_room(ROOMS["default"])
        store.save_room({**ROOMS["default"], "queue": ["x"]})
        self.assertEqual(store.list_rooms()[0]["queue"], ["x"])
        store.add_room_session("viejo", "default", 1)
        store.add_room_session("nuevo", "default")
        self.assertEqual(store.purge_room_sessions(3600), 1)
        self.assertIsNone(store.get_track(None))

    def test_concurrent_writes_do_not_step_on_each_other(self):
        self.open()
        store.save_track({"id": "n", "title": "", "count": 0})

        def work(n):
            for i in range(50):
                store.save_track({"id": f"{n}-{i}", "title": "t"})
                store.update_track("n", **{f"k{n}_{i}": 1})

        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(store.track_counts()["total"], 401)
        self.assertEqual(len([k for k in store.get_track("n") if k.startswith("k")]), 400)

    def test_failed_transaction_leaves_nothing(self):
        self.open()
        store.save_room(ROOMS["default"])
        with self.assertRaises(Exception):
            store.save_room({**ROOMS["default"], "name": "otra", "queue": ["ok", {"no": 1}]})
        self.assertEqual(store.get_room("default")["name"], "Sala")
        self.assertEqual(store.get_room("default")["queue"], ["c", "a"])


if __name__ == "__main__":
    unittest.main()
