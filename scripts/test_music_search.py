"""Regression tests for partial YouTube Music outages."""

import unittest
from unittest.mock import patch

import music


class SearchTests(unittest.TestCase):
    def test_a_failed_category_keeps_successful_songs(self):
        class Client:
            def search(self, query, filter=None, limit=10):
                if filter == "videos":
                    raise ConnectionError("videos unavailable")
                if filter == "songs":
                    return [{"videoId": "example1234", "title": "Canción", "artists": [{"name": "Artista"}]}]
                return []

        with patch.object(music, "_client", return_value=Client()):
            result = music._search_sync("canción")

        self.assertEqual([song["id"] for song in result["songs"]], ["example1234"])
        self.assertEqual(result["videos"], [])
        self.assertEqual(result["top"]["type"], "song")

    def test_all_failed_categories_raise_for_frontend_fallback(self):
        class Client:
            def search(self, query, filter=None, limit=10):
                raise ConnectionError("unavailable")

        with patch.object(music, "_client", return_value=Client()):
            with self.assertRaises(ConnectionError):
                music._search_sync("canción")


if __name__ == "__main__":
    unittest.main()
