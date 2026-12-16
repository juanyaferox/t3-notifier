import json
import os
import tempfile
import unittest
from pathlib import Path

from t3_notifier.config import DEFAULT_DATABASE_PATH, DEFAULT_POLL_INTERVAL_SECONDS, load_config


class LoadConfigTests(unittest.TestCase):
    def _write_config(self, payload: dict) -> Path:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        self.addCleanup(lambda: os.path.exists(tmp.name) and os.unlink(tmp.name))
        json.dump(payload, tmp)
        tmp.close()
        return Path(tmp.name)

    def test_loads_minimal_config_with_defaults(self):
        path = self._write_config({"server": "http://127.0.0.1:2586/", "topic": "alerts"})
        cfg = load_config(path)

        self.assertEqual(cfg.server, "http://127.0.0.1:2586")
        self.assertEqual(cfg.topic, "alerts")
        self.assertEqual(cfg.database_path, os.path.expanduser(DEFAULT_DATABASE_PATH))
        self.assertEqual(cfg.poll_interval_seconds, DEFAULT_POLL_INTERVAL_SECONDS)
        self.assertIsNone(cfg.icon_base_url)
        self.assertIsNone(cfg.icon_server_host)
        self.assertIsNone(cfg.icon_server_port)

    def test_loads_optional_fields_and_normalizes_urls_and_paths(self):
        path = self._write_config({
            "server": "https://ntfy.example.com///",
            "topic": "t3-events",
            "database": "~/custom/state.sqlite",
            "poll_interval_seconds": 5,
            "icon_base_url": "https://assets.example.com/icons/",
            "icon_server_host": "127.0.0.1",
            "icon_server_port": 2587,
        })
        cfg = load_config(path)

        self.assertEqual(cfg.server, "https://ntfy.example.com")
        self.assertEqual(cfg.database_path, os.path.expanduser("~/custom/state.sqlite"))
        self.assertEqual(cfg.poll_interval_seconds, 5.0)
        self.assertEqual(cfg.icon_base_url, "https://assets.example.com/icons")
        self.assertEqual(cfg.icon_server_host, "127.0.0.1")
        self.assertEqual(cfg.icon_server_port, 2587)

    def test_defaults_icon_server_host_when_port_is_configured(self):
        path = self._write_config({
            "server": "http://localhost:2586",
            "topic": "t",
            "icon_server_port": 2587,
        })
        cfg = load_config(path)
        self.assertEqual(cfg.icon_server_host, "0.0.0.0")
        self.assertEqual(cfg.icon_server_port, 2587)

    def test_accepts_min_and_max_tcp_icon_server_ports(self):
        for port in (1, 65535):
            path = self._write_config({
                "server": "http://localhost:2586",
                "topic": "t",
                "icon_server_port": port,
            })
            self.assertEqual(load_config(path).icon_server_port, port)

    def test_rejects_out_of_range_icon_server_port(self):
        for bad in (0, -1, 65536, True):
            path = self._write_config({
                "server": "http://localhost:2586",
                "topic": "t",
                "icon_server_port": bad,
            })
            with self.assertRaises(ValueError):
                load_config(path)

    def test_treats_blank_icon_base_url_as_none(self):
        path = self._write_config({"server": "http://localhost:2586", "topic": "t", "icon_base_url": "   "})
        cfg = load_config(path)
        self.assertIsNone(cfg.icon_base_url)

    def test_rejects_missing_or_empty_server(self):
        path = self._write_config({"server": "  ", "topic": "alerts"})
        with self.assertRaises(ValueError):
            load_config(path)

    def test_rejects_missing_or_empty_topic(self):
        path = self._write_config({"server": "http://localhost:2586"})
        with self.assertRaises(ValueError):
            load_config(path)

    def test_accepts_sub_second_positive_poll_interval(self):
        path = self._write_config({
            "server": "http://localhost:2586",
            "topic": "alerts",
            "poll_interval_seconds": 0.5,
        })
        self.assertEqual(load_config(path).poll_interval_seconds, 0.5)

    def test_rejects_non_positive_poll_interval(self):
        for bad in (0, -2.5):
            path = self._write_config({
                "server": "http://localhost:2586",
                "topic": "alerts",
                "poll_interval_seconds": bad,
            })
            with self.assertRaises(ValueError):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
