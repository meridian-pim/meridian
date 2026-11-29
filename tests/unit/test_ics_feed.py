"""ICS 服务端请求的网络目标策略测试。"""

from __future__ import annotations

import ipaddress

import pytest

from meridian.sync.ics_feed import IcsFeedError, _assert_allowed_ip


@pytest.mark.parametrize(
    "address",
    ["10.20.30.40", "172.20.30.40", "192.168.30.40", "fd12:3456::1"],
)
def test_private_network_and_ula_are_allowed_for_self_hosted_sources(address: str) -> None:
    """保留自托管 CalDAV/ICS 连接内网服务的能力。"""
    _assert_allowed_ip(ipaddress.ip_address(address))


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "169.254.169.254",
        "100.100.100.200",
        "::",
        "fe80::1",
        "ff02::1",
        "::ffff:127.0.0.1",
    ],
)
def test_loopback_link_local_and_metadata_addresses_are_rejected(address: str) -> None:
    """拒绝本机、链路本地、组播和云元数据等特殊目标。"""
    with pytest.raises(IcsFeedError):
        _assert_allowed_ip(ipaddress.ip_address(address))
