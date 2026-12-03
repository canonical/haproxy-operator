# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for the keepalived service."""

from ipaddress import ip_interface
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from keepalived import (
    KeepalivedConfigurationError,
    KeepalivedService,
    get_network_interface,
)


@pytest.mark.parametrize(
    "keepalived_which,ip_which,expected_packages",
    [
        pytest.param(None, None, ["keepalived", "iproute2"], id="nothing-installed"),
        pytest.param("/usr/sbin/keepalived", None, ["iproute2"], id="keepalived-installed"),
        pytest.param(None, "/usr/sbin/ip", ["keepalived"], id="iproute2-installed"),
        pytest.param("/usr/sbin/keepalived", "/usr/sbin/ip", None, id="all-installed"),
    ],
)
def test_install(
    monkeypatch: pytest.MonkeyPatch,
    keepalived_which: str | None,
    ip_which: str | None,
    expected_packages: list[str] | None,
):
    """
    arrange: Given a KeepalivedService and the apt library mocked.
    act: Call KeepalivedService.install().
    assert: Only the missing packages are installed.
    """

    def which(command: str) -> str | None:
        return keepalived_which if command == "keepalived" else ip_which

    monkeypatch.setattr("keepalived.shutil.which", MagicMock(side_effect=which))
    apt_add_package_mock = MagicMock()
    monkeypatch.setattr("keepalived.apt.add_package", apt_add_package_mock)

    KeepalivedService().install()

    if expected_packages is None:
        apt_add_package_mock.assert_not_called()
    else:
        apt_add_package_mock.assert_called_once_with(
            package_names=expected_packages, update_cache=True
        )


def _patch_keepalived_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    """Point the keepalived configuration to a temporary directory."""
    config_dir = tmp_path / "conf.d"
    config_file = config_dir / "haproxy.conf"
    main_config = tmp_path / "keepalived.conf"
    monkeypatch.setattr("keepalived.KEEPALIVED_CONFIG_DIR", tmp_path)
    monkeypatch.setattr("keepalived.KEEPALIVED_CONFIG_D", config_dir)
    monkeypatch.setattr("keepalived.KEEPALIVED_CONFIG", config_file)
    monkeypatch.setattr("keepalived.KEEPALIVED_MAIN_CONFIG", main_config)
    return config_file, main_config


@pytest.mark.parametrize(
    "which_return,check_output_return,check_output_exception",
    [
        pytest.param(None, None, None, id="missing-ip-command"),
        pytest.param(
            "/usr/sbin/ip",
            None,
            FileNotFoundError("ip route get failed"),
            id="route-lookup-failed",
        ),
        pytest.param("/usr/sbin/ip", "not json", None, id="invalid-json"),
        pytest.param("/usr/sbin/ip", "[]", None, id="empty-route"),
        pytest.param("/usr/sbin/ip", '[{"gateway": "192.168.1.1"}]', None, id="missing-device"),
    ],
)
def test_get_network_interface_raises(
    monkeypatch: pytest.MonkeyPatch,
    which_return: str | None,
    check_output_return: str | None,
    check_output_exception: Exception | None,
):
    """
    arrange: Given an environment where the interface cannot be determined.
    act: Call get_network_interface().
    assert: A KeepalivedConfigurationError is raised.
    """
    monkeypatch.setattr("keepalived.shutil.which", MagicMock(return_value=which_return))
    monkeypatch.setattr(
        "keepalived.subprocess.check_output",
        MagicMock(return_value=check_output_return, side_effect=check_output_exception),
    )

    with pytest.raises(KeepalivedConfigurationError):
        get_network_interface("192.168.1.100")


def test_get_network_interface_returns_device(monkeypatch: pytest.MonkeyPatch):
    """
    arrange: Given a successful route lookup.
    act: Call get_network_interface().
    assert: The device from the route lookup is returned.
    """
    monkeypatch.setattr("keepalived.shutil.which", MagicMock(return_value="/usr/sbin/ip"))
    monkeypatch.setattr(
        "keepalived.subprocess.check_output",
        MagicMock(return_value='[{"dev": "eth0"}]'),
    )

    assert get_network_interface("192.168.1.100") == "eth0"


@pytest.mark.parametrize(
    "vip,initial_config,service_running,reconcile_times,"
    "expected_start_calls,expected_reload_calls,expected_stop_calls",
    [
        pytest.param(
            "192.168.1.100/24",
            None,
            False,
            1,
            1,
            0,
            0,
            id="starts-when-stopped",
        ),
        pytest.param(
            "192.168.1.100/24",
            "old config",
            True,
            2,
            0,
            1,
            0,
            id="reloads-once-when-config-changes",
        ),
        pytest.param(
            None,
            "config",
            True,
            1,
            0,
            0,
            1,
            id="stops-when-vip-removed",
        ),
    ],
)
def test_reconcile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    vip: str | None,
    initial_config: str | None,
    service_running: bool,
    reconcile_times: int,
    expected_start_calls: int,
    expected_reload_calls: int,
    expected_stop_calls: int,
):
    """
    arrange: Given a virtual IP (or none) and a keepalived service in an initial state.
    act: Call KeepalivedService.reconcile().
    assert: The configuration and the service are reconciled as expected.
    """
    config_file, main_config = _patch_keepalived_paths(monkeypatch, tmp_path)
    if initial_config is not None:
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(initial_config)
    install_mock = MagicMock()
    monkeypatch.setattr("keepalived.KeepalivedService.install", install_mock)
    monkeypatch.setattr("keepalived.get_network_interface", MagicMock(return_value="eth0"))
    service_start_mock = MagicMock()
    service_reload_mock = MagicMock()
    service_stop_mock = MagicMock()
    monkeypatch.setattr(
        "keepalived.systemd.service_running", MagicMock(return_value=service_running)
    )
    monkeypatch.setattr("keepalived.systemd.service_start", service_start_mock)
    monkeypatch.setattr("keepalived.systemd.service_reload", service_reload_mock)
    monkeypatch.setattr("keepalived.systemd.service_stop", service_stop_mock)

    service = KeepalivedService()
    for _ in range(reconcile_times):
        service.reconcile(ip_interface(vip) if vip else None)

    if vip is None:
        assert not config_file.exists()
        install_mock.assert_not_called()
    else:
        config = config_file.read_text()
        assert "interface eth0" in config
        assert f"{vip} dev eth0" in config
        assert "vrrp_instance haproxy_0" in config
        assert f"include {config_file.parent}/*.conf" in main_config.read_text()
        install_mock.assert_called()
    assert service_start_mock.call_count == expected_start_calls
    assert service_reload_mock.call_count == expected_reload_calls
    assert service_stop_mock.call_count == expected_stop_calls


def test_reconcile_preserves_existing_main_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """
    arrange: Given an existing keepalived main configuration.
    act: Call KeepalivedService.reconcile() with a virtual IP.
    assert: The existing configuration is preserved and includes the conf.d fragment.
    """
    config_file, main_config = _patch_keepalived_paths(monkeypatch, tmp_path)
    main_config.write_text("# managed by another service")
    monkeypatch.setattr("keepalived.KeepalivedService.install", MagicMock())
    monkeypatch.setattr("keepalived.get_network_interface", MagicMock(return_value="eth0"))
    monkeypatch.setattr("keepalived.systemd.service_running", MagicMock(return_value=True))
    monkeypatch.setattr("keepalived.systemd.service_reload", MagicMock())

    KeepalivedService().reconcile(ip_interface("192.168.1.100/24"))

    content = main_config.read_text()
    assert content.startswith("# managed by another service\n")
    assert f"include {config_file.parent}/*.conf" in content


def test_stop_keeps_service_when_other_fragments_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """
    arrange: Given another keepalived configuration fragment on the machine.
    act: Call KeepalivedService.reconcile() without a virtual IP.
    assert: Only the haproxy fragment is removed and the service keeps running.
    """
    config_file, _ = _patch_keepalived_paths(monkeypatch, tmp_path)
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text("haproxy config")
    (config_file.parent / "other.conf").write_text("other config")
    service_stop_mock = MagicMock()
    monkeypatch.setattr("keepalived.systemd.service_running", MagicMock(return_value=True))
    monkeypatch.setattr("keepalived.systemd.service_stop", service_stop_mock)

    KeepalivedService().reconcile(None)

    assert not config_file.exists()
    service_stop_mock.assert_not_called()
