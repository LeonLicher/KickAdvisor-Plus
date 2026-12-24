import unittest
from unittest.mock import patch

from requests import HTTPError, Response

from kickbase_api import config


def response(status, retry_after=None):
    result = Response()
    result.status_code = status
    result._content = b'{"ok": true}'
    if retry_after:
        result.headers["Retry-After"] = retry_after
    return result


class RateLimitTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        for mock in (
            patch.object(config, "_next_request", 0.0),
            patch.object(config.time, "monotonic", lambda: self.now),
            patch.object(config.time, "sleep", self.advance),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def advance(self, seconds):
        self.now += seconds

    @patch("kickbase_api.config.requests.get")
    def test_wait_then_retry_and_space_next_request(self, get):
        get.side_effect = [response(429, "17"), response(200), response(200)]
        self.assertEqual(config.get_json_with_token("first", "token"), {"ok": True})
        self.assertEqual(self.now, 117)
        config.get_json_with_token("second", "token")
        self.assertAlmostEqual(self.now, 117.1)

    @patch("kickbase_api.config.requests.get")
    def test_limited_retries_and_no_auth_retry(self, get):
        get.return_value = response(429)
        with self.assertRaises(HTTPError):
            config.get_json_with_token("first", "token")
        self.assertEqual(get.call_count, 6)
        get.reset_mock()
        get.return_value = response(401)
        with self.assertRaises(HTTPError):
            config.get_json_with_token("second", "token")
        get.assert_called_once()

    @patch("kickbase_api.config.time.time", return_value=0)
    def test_http_date_and_backoff(self, clock):
        self.assertEqual(config._retry_delay("Thu, 01 Jan 1970 00:01:00 GMT", 0), 60)
        self.assertEqual(config._retry_delay("invalid", 2), 40)
