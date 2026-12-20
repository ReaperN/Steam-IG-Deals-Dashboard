"""Tests for bounded HTTP response reading."""

import unittest
from unittest.mock import Mock

import requests

from steam_deal_dashboard.http_utils import get_limited_response, read_response_text


class HttpResponseReadingTests(unittest.TestCase):
    def test_rejects_invalid_response_size_limit(self) -> None:
        response = Mock()
        with self.assertRaisesRegex(ValueError, "positive"):
            read_response_text(response, max_bytes=0)

    def test_rejects_empty_redirect_location_and_too_many_redirects(self) -> None:
        redirect = Mock()
        redirect.status_code = 302
        redirect.headers = {}
        redirect.encoding = "utf-8"
        redirect.iter_content.return_value = [b""]
        session = Mock()
        session.get.return_value = redirect

        with self.assertRaisesRegex(ValueError, "did not include a location"):
            get_limited_response(
                session,
                "https://service.test/start",
                params=None,
                headers={},
                timeout=10,
                allowed_hosts=frozenset({"service.test"}),
            )

        loop = Mock()
        loop.status_code = 302
        loop.headers = {"Location": "/loop"}
        loop.encoding = "utf-8"
        loop.iter_content.return_value = [b""]
        session.get.return_value = loop
        with self.assertRaises(requests.TooManyRedirects):
            get_limited_response(
                session,
                "https://service.test/start",
                params=None,
                headers={},
                timeout=10,
                allowed_hosts=frozenset({"service.test"}),
            )

    def test_rejects_initial_http_credentials_and_untrusted_port(self) -> None:
        session = Mock()
        for url in (
            "http://service.test/start",
            "https://user:password@service.test/start",
            "https://service.test:8443/start",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(ValueError, "untrusted"):
                    get_limited_response(
                        session,
                        url,
                        params=None,
                        headers={},
                        timeout=10,
                        allowed_hosts=frozenset({"service.test"}),
                    )
        session.get.assert_not_called()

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
        self.assertEqual(session.get.call_args_list[1].kwargs["params"], {"q": "value"})
        redirect.close.assert_called_once_with()
        final.close.assert_called_once_with()

    def test_redirect_query_must_preserve_required_parameters(self) -> None:
        params = {"q": "Game & More", "currency": "USD", "type[]": "Steam"}
        for location, accepted in (
            ("/next?q=Game+%26+More&currency=USD&type%5B%5D=Steam&extra=1", True),
            ("/next?q=Game+%26+More&currency=CAD&type%5B%5D=Steam", False),
            ("/next?q=Game+%26+More&currency=USD", False),
            ("/next?q=Game+%26+More&currency=USD&currency=CAD&type%5B%5D=Steam", False),
        ):
            with self.subTest(location=location):
                redirect = Mock(
                    status_code=302, headers={"Location": location}, encoding="utf-8"
                )
                redirect.iter_content.return_value = [b""]
                final = Mock(status_code=200, headers={}, encoding="utf-8")
                final.iter_content.return_value = [b"ok"]
                session = Mock()
                session.get.side_effect = [redirect, final]
                if accepted:
                    _, body = get_limited_response(
                        session,
                        "https://service.test/start",
                        params=params,
                        headers={},
                        timeout=10,
                        allowed_hosts=frozenset({"service.test"}),
                    )
                    self.assertEqual(body, "ok")
                    self.assertIsNone(session.get.call_args.kwargs["params"])
                else:
                    with self.assertRaisesRegex(ValueError, "request parameters"):
                        get_limited_response(
                            session,
                            "https://service.test/start",
                            params=params,
                            headers={},
                            timeout=10,
                            allowed_hosts=frozenset({"service.test"}),
                        )
                    session.get.assert_called_once()

    def test_required_parameters_survive_a_redirect_chain(self) -> None:
        first = Mock(
            status_code=302,
            headers={"Location": "/next?q=value&extra=1"},
            encoding="utf-8",
        )
        second = Mock(status_code=302, headers={"Location": "/final"}, encoding="utf-8")
        final = Mock(status_code=200, headers={}, encoding="utf-8")
        for response in (first, second, final):
            response.iter_content.return_value = [b""]
        session = Mock()
        session.get.side_effect = [first, second, final]

        get_limited_response(
            session,
            "https://service.test/start",
            params={"q": "value"},
            headers={},
            timeout=10,
            allowed_hosts=frozenset({"service.test"}),
        )

        self.assertIsNone(session.get.call_args_list[1].kwargs["params"])
        self.assertEqual(session.get.call_args_list[2].kwargs["params"], {"q": "value"})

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
