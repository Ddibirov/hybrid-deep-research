import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.x_search import normalize_results, search  # noqa: E402


class XSearchTests(unittest.TestCase):
    def test_normalizes_x_api_v2_shape(self):
        payload = {
            "data": [{
                "id": "123", "text": "hello", "author_id": "u1",
                "created_at": "2027-01-01T00:00:00Z",
                "public_metrics": {"like_count": 4, "reply_count": 2},
            }],
            "includes": {"users": [{"id": "u1", "username": "alice", "name": "Alice"}]},
        }
        result = normalize_results(payload, query="hello")
        self.assertEqual(result[0]["url"], "https://x.com/alice/status/123")
        self.assertEqual(result[0]["source_type"], "social_post")
        self.assertEqual(result[0]["engagement"]["like_count"], 4)

    def test_missing_provider_is_graceful(self):
        result = search("langgraph", provider=None, limit=10)
        self.assertEqual(result["status"], "lack_of_data")
        self.assertEqual(result["marker"], "[LACK_OF_DATA: X]")
        self.assertEqual(result["results"], [])


if __name__ == "__main__":
    unittest.main()
