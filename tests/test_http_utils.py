"""Tests for bounded HTTP response reading."""

import unittest
from unittest.mock import Mock

from http_utils import get_limited_response, read_response_text


class HttpResponseReadingTests(unittest.TestCase):
    def test_reads_and_decodes_streamed_response(self) -> None:
        response = Mock()
        response.headers = {"Content-Length": "5"}
        response.encoding = "utf-8"
        response.iter_content.return_value = [b"hello"]

        self.assertEqual(read_response_text(response), "hello")
        response.close.assert_called_once_with()

    def test_falls_back_to_utf8_for_unknown_response_charset(self) -> None:
        response = Mock()
        response.headers = {}
        response.encoding = "not-a-real-charset"
        response.iter_content.return_value = ["café".encode("utf-8")]

        self.assertEqual(read_response_text(response), "café")
        response.close.assert_called_once_with()

    def test_rejects_stream_larger_than_limit_and_closes_response(self) -> None:
        response = Mock()
        response.headers = {}
        response.encoding = "utf-8"
        response.iter_content.return_value = [b"1234", b"56"]

        with self.assertRaisesRegex(ValueError, "size limit"):
            read_response_text(response, max_bytes=5)

        response.close.assert_called_once_with()

    def test_rejects_oversized_content_length_before_reading(self) -> None:
        response = Mock()
        response.headers = {"Content-Length": "6"}
        response.encoding = "utf-8"

        with self.assertRaisesRegex(ValueError, "size limit"):
            read_response_text(response, max_bytes=5)

        response.iter_content.assert_not_called()
        response.close.assert_called_once_with()

    def test_follows_same_host_https_redirects_without_requests_auto_follow(
        self,
    ) -> None:
        redirect = Mock()
        redirect.status_code = 302
        redirect.headers = {"Location": "/next"}
        redirect.encoding = "utf-8"
        redirect.iter_content.return_value = [b""]
        final = Mock()
        final.status_code = 200
        final.headers = {}
        final.encoding = "utf-8"
        final.iter_content.return_value = [b"ok"]
        session = Mock()
        session.get.side_effect = [redirect, final]

        response, body = get_limited_response(
            session,
            "https://service.test/start",
            params={"q": "value"},
            headers={},
            timeout=10,
            allowed_hosts=frozenset({"service.test"}),
        )

        self.assertIs(response, final)
        self.assertEqual(body, "ok")
        self.assertEqual(session.get.call_count, 2)
        self.assertFalse(session.get.call_args_list[0].kwargs["allow_redirects"])
        self.assertTrue(session.get.call_args_list[1].kwargs["stream"])
        self.assertIsNone(session.get.call_args_list[1].kwargs["params"])
        redirect.close.assert_called_once_with()
        final.close.assert_called_once_with()

    def test_rejects_redirects_to_untrusted_hosts(self) -> None:
        redirect = Mock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://other.test/next"}
        redirect.encoding = "utf-8"
        redirect.iter_content.return_value = [b""]
        session = Mock()
        session.get.return_value = redirect

        with self.assertRaisesRegex(ValueError, "untrusted URL"):
            get_limited_response(
                session,
                "https://service.test/start",
                params=None,
                headers={},
                timeout=10,
                allowed_hosts=frozenset({"service.test"}),
            )

        session.get.assert_called_once()
        redirect.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
