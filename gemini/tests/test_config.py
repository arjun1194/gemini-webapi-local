from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gemini_webapi.config import Settings, load_cookie_material, parse_cookie_text
from gemini_webapi.cookie_sync import parse_sync_payload, setup_chrome_sync
from gemini_webapi.errors import ConfigurationError
from gemini_webapi.onboarding import import_cookie_from_clipboard, save_cookie_text
from curl_cffi import CurlOpt
from curl_cffi.const import CurlIpResolve
from gemini_webapi.transport import extract_bootstrap_metadata
from gemini_webapi.transport import BootstrapPage, GeminiWebTransport
from gemini_webapi.transport import _build_cookie_jar


class CookieTests(unittest.TestCase):
    def test_raw_cookie_is_normalized_and_redacted(self) -> None:
        material = parse_cookie_text("SID=one; SAPISID=two=with=equals")
        self.assertEqual(material.header, "SID=one; SAPISID=two=with=equals")
        self.assertEqual(material.sapisid, "two=with=equals")
        self.assertEqual(material.pairs[0], ("SID", "one"))
        self.assertNotIn("one", repr(material))
        self.assertNotIn("two", repr(material))

    def test_json_export_filters_non_google_domains(self) -> None:
        exported = json.dumps(
            [
                {"domain": ".google.com", "name": "SID", "value": "safe"},
                {"domain": "example.com", "name": "session", "value": "exclude"},
            ]
        )
        material = parse_cookie_text(exported)
        self.assertEqual(material.header, "SID=safe")
        self.assertNotIn("exclude", material.header)

    def test_header_injection_is_rejected(self) -> None:
        with self.assertRaises(ConfigurationError):
            parse_cookie_text("SID=safe\r\nX-Evil: yes")

    def test_cookie_file_permission_check(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cookies.txt"
            path.write_text("SID=value")
            path.chmod(0o600)
            settings = Settings(cookie_file=path)
            self.assertTrue(settings.cookie_file_is_private())

    def test_settings_repr_redacts_all_secrets(self) -> None:
        settings = Settings(
            cookie_header="SID=cookie-secret",
            xsrf_token="xsrf-secret",
            local_api_key="api-secret",
            cookie_sync_token="sync-secret" * 4,
        )
        rendered = repr(settings)
        self.assertNotIn("cookie-secret", rendered)
        self.assertNotIn("xsrf-secret", rendered)
        self.assertNotIn("api-secret", rendered)
        self.assertNotIn("sync-secret", rendered)

    def test_ip_family_is_explicit_and_validated(self) -> None:
        with patch.dict("os.environ", {"GEMINI_WEB_IP_FAMILY": "IPv4"}, clear=False):
            settings = Settings.from_env()
        self.assertEqual(settings.ip_family, "ipv4")
        with self.assertRaisesRegex(ConfigurationError, "auto or ipv4"):
            Settings(cookie_header="SID=value", ip_family="ipv6").validate()

    def test_ip_family_defaults_to_reliable_ipv4(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            settings = Settings(cookie_header="SID=value")
        self.assertEqual(settings.ip_family, "ipv4")

    def test_ipv4_transport_applies_to_curl_file_uploads(self) -> None:
        with patch("gemini_webapi.transport.curl_requests.Session") as session:
            GeminiWebTransport(Settings(cookie_header="SID=value"))

        self.assertEqual(
            session.call_args.kwargs["curl_options"],
            {CurlOpt.IPRESOLVE: CurlIpResolve.V4},
        )

    def test_source_checkout_pairing_is_independent_of_launch_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout = root / "gemini"
            launch_directory = root / "repository-root"
            package_file = checkout / "src" / "gemini_webapi" / "config.py"
            package_file.parent.mkdir(parents=True)
            package_file.touch()
            (checkout / "chrome-extension").mkdir()
            (checkout / "pyproject.toml").touch()
            (checkout / "secrets").mkdir()
            (checkout / "secrets" / "gemini-cookie.txt").write_text("SID=source")
            (checkout / "secrets" / "chrome-sync-token.txt").write_text("s" * 32)
            (launch_directory / "secrets").mkdir(parents=True)
            (launch_directory / "secrets" / "gemini-cookie.txt").write_text(
                "SID=stale"
            )
            with (
                patch.dict("os.environ", {}, clear=True),
                patch("gemini_webapi.config.__file__", str(package_file)),
                patch(
                    "gemini_webapi.config.Path.cwd",
                    return_value=launch_directory,
                ),
            ):
                settings = Settings.from_env()

            self.assertEqual(
                settings.cookie_file,
                (checkout / "secrets" / "gemini-cookie.txt").resolve(),
            )
            self.assertIsNotNone(settings.cookie_sync_token)

    def test_paired_source_checkout_can_start_before_first_cookie_sync(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout = root / "gemini"
            launch_directory = root / "repository-root"
            package_file = checkout / "src" / "gemini_webapi" / "config.py"
            package_file.parent.mkdir(parents=True)
            package_file.touch()
            (checkout / "chrome-extension").mkdir()
            (checkout / "pyproject.toml").touch()
            (checkout / "secrets").mkdir()
            (checkout / "secrets" / "chrome-sync-token.txt").write_text("s" * 32)
            launch_directory.mkdir()
            with (
                patch.dict("os.environ", {}, clear=True),
                patch("gemini_webapi.config.__file__", str(package_file)),
                patch(
                    "gemini_webapi.config.Path.cwd",
                    return_value=launch_directory,
                ),
            ):
                settings = Settings.from_env()

            self.assertEqual(
                settings.cookie_file,
                (checkout / "secrets" / "gemini-cookie.txt").resolve(),
            )
            self.assertFalse(settings.cookie_file.exists())
            self.assertIsNotNone(settings.cookie_sync_token)

    def test_paired_server_can_start_before_first_cookie_sync(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cookie_path = Path(directory) / "secrets" / "gemini-cookie.txt"
            settings = Settings(
                cookie_file=cookie_path,
                cookie_sync_token="s" * 32,
            )
            settings.validate()
            material = load_cookie_material(settings)
            self.assertEqual(material.pairs, ())
            self.assertTrue(settings.cookie_file_is_private())

    def test_missing_cookie_still_fails_without_a_sync_pairing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(cookie_file=Path(directory) / "missing.txt")
            with self.assertRaisesRegex(ConfigurationError, "does not exist"):
                settings.validate()

    def test_sync_payload_is_exactly_scoped(self) -> None:
        payload = {
            "version": 1,
            "source": "gemini-webapi-chrome",
            "targetUrl": "https://gemini.google.com/app",
            "cookies": [{"name": "SID", "value": "one"}],
        }
        self.assertEqual(parse_sync_payload(payload).header, "SID=one")
        payload["targetUrl"] = "https://mail.google.com/"
        with self.assertRaisesRegex(ValueError, "Gemini Web"):
            parse_sync_payload(payload)

    def test_sync_payload_rejects_cookie_header_injection(self) -> None:
        with self.assertRaises(ValueError):
            parse_sync_payload(
                {
                    "version": 1,
                    "source": "gemini-webapi-chrome",
                    "targetUrl": "https://gemini.google.com/app",
                    "cookies": [{"name": "SID", "value": "one\r\nX-Evil: yes"}],
                }
            )


class BootstrapTests(unittest.TestCase):
    def test_metadata_is_extracted_without_exposing_token(self) -> None:
        document = (
            '<script>window.WIZ_global_data={"SNlM0e":"secret\\u003dtoken",'
            '"cfb2h":"boq_assistant-bard-web-server_20260715.03_p0"}</script>'
        )
        metadata = extract_bootstrap_metadata(document)
        self.assertEqual(metadata.xsrf_token, "secret=token")
        self.assertEqual(
            metadata.build_label, "boq_assistant-bard-web-server_20260715.03_p0"
        )
        self.assertNotIn("secret", repr(metadata))

    def test_bootstrap_diagnostics_never_include_document_or_query(self) -> None:
        page = BootstrapPage(
            document='<script>{"SNlM0e":"secret","cfb2h":"boq_assistant-bard-web-server_1"}</script>',
            final_url="https://gemini.google.com/app?authuser=secret",
            status=200,
            content_type="text/html",
        )
        transport = object.__new__(GeminiWebTransport)
        with patch.object(transport, "_fetch_bootstrap_page", return_value=page):
            report = transport.bootstrap_diagnostics()
        rendered = json.dumps(report)
        self.assertNotIn("secret", rendered)
        self.assertNotIn("document", report)
        self.assertEqual(report["final_path"], "/app")
        self.assertTrue(report["xsrf_key_literal"])

    def test_cookie_jar_is_scoped_to_google_and_secure(self) -> None:
        material = parse_cookie_text("SID=one; SAPISID=two")
        cookies = list(_build_cookie_jar(material))
        self.assertEqual({cookie.name for cookie in cookies}, {"SID", "SAPISID"})
        self.assertTrue(all(cookie.domain == ".google.com" for cookie in cookies))
        self.assertTrue(all(cookie.secure for cookie in cookies))


class CookieOnboardingTests(unittest.TestCase):
    def test_cookie_is_written_with_owner_only_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "secrets" / "gemini-cookie.txt"
            saved = save_cookie_text("SID=one; SAPISID=two", path)
            self.assertEqual(saved.read_text(), "SID=one; SAPISID=two\n")
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            self.assertEqual(saved.parent.stat().st_mode & 0o777, 0o700)

    def test_clipboard_import_never_needs_to_return_secret(self) -> None:
        completed = subprocess.CompletedProcess(
            ["pbpaste"], 0, stdout=b"SID=one; SAPISID=two", stderr=b""
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gemini-cookie.txt"
            with patch("gemini_webapi.onboarding.subprocess.run", return_value=completed):
                saved = import_cookie_from_clipboard(path)
            self.assertEqual(saved, path.resolve())

    def test_existing_cookie_is_not_replaced_without_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gemini-cookie.txt"
            save_cookie_text("SID=first", path)
            with self.assertRaises(ConfigurationError):
                save_cookie_text("SID=second", path)
            self.assertEqual(path.read_text(), "SID=first\n")

    def test_chrome_sync_setup_writes_private_pairing_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            extension = root / "chrome-extension"
            extension.mkdir()
            token_path = root / "secrets" / "chrome-sync-token.txt"
            setup = setup_chrome_sync(
                extension_directory=extension,
                token_path=token_path,
                port=9999,
            )
            config_path = extension / "config.js"
            self.assertTrue(setup.created_token)
            self.assertEqual(token_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(config_path.stat().st_mode & 0o777, 0o600)
            self.assertIn("127.0.0.1:9999", config_path.read_text())
            self.assertNotIn(token_path.read_text().strip(), repr(setup))

    def test_chrome_sync_setup_uses_source_checkout_outside_project_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout = root / "gemini"
            launch_directory = root / "repository-root"
            package_file = checkout / "src" / "gemini_webapi" / "config.py"
            package_file.parent.mkdir(parents=True)
            package_file.touch()
            (checkout / "chrome-extension").mkdir()
            (checkout / "pyproject.toml").touch()
            launch_directory.mkdir()
            with (
                patch("gemini_webapi.config.__file__", str(package_file)),
                patch(
                    "gemini_webapi.config.Path.cwd",
                    return_value=launch_directory,
                ),
            ):
                setup = setup_chrome_sync()

            self.assertEqual(
                setup.extension_directory,
                (checkout / "chrome-extension").resolve(),
            )
            self.assertEqual(
                setup.token_path,
                (checkout / "secrets" / "chrome-sync-token.txt").resolve(),
            )

    def test_transport_replacement_persists_and_reloads_cookie_jar(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gemini-cookie.txt"
            save_cookie_text("SID=old", path)
            transport = GeminiWebTransport(Settings(cookie_file=path))
            count = transport.replace_cookies("SID=new; SAPISID=auth")
            self.assertEqual(count, 2)
            self.assertEqual(path.read_text(), "SID=new; SAPISID=auth\n")
            self.assertEqual(
                {cookie.name for cookie in transport._cookie_jar},
                {"SID", "SAPISID"},
            )


if __name__ == "__main__":
    unittest.main()
