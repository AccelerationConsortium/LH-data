import unittest

from sqlalchemy.exc import IntegrityError

from suggestion_v1.errors import ConflictError
from suggestion_v1.repository import SuggestionRepository


class _FailingConnection:
    def execute(self, *args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("duplicate key"))


class _FailingBegin:
    def __enter__(self):
        return _FailingConnection()

    def __exit__(self, exc_type, exc, tb):
        return False


class _FailingEngine:
    def begin(self):
        return _FailingBegin()


class RepositoryTests(unittest.TestCase):
    def test_insert_raw_result_maps_duplicate_slot_to_conflict(self):
        repository = SuggestionRepository(engine=_FailingEngine())
        with self.assertRaises(ConflictError):
            repository.insert_raw_result(
                {
                    "suggestion_id": 1,
                    "metric": "volume_ul",
                    "value": 100.0,
                    "unit": "ul",
                    "replicate_index": 1,
                    "payload_json": {},
                    "observed_at": "2026-03-19T12:00:00Z",
                }
            )


if __name__ == "__main__":
    unittest.main()
