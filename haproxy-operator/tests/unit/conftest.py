# Copyright 2025 Canonical Ltd.
# See LICENSE file for licensing details.

"""Fixtures for haproxy-operator unit tests."""

import json
import typing
from datetime import timedelta
from ipaddress import IPv4Address
from unittest.mock import MagicMock, Mock, patch

import ops.testing
import pytest
from charmlibs.interfaces.tls_certificates import (
    Certificate,
    CertificateRequestAttributes,
    CertificateSigningRequest,
    PrivateKey,
)
from charms.haproxy.v0.spoe_auth import SpoeAuthProviderAppData, SpoeAuthProviderUnitData
from charms.haproxy.v2.haproxy_route_tcp import (
    HaproxyRouteTcpRequirerData,
    TcpRequirerApplicationData,
    TcpRequirerUnitData,
)
from charms.haproxy.v3.haproxy_route import (
    HaproxyRouteRequirerData,
    RequirerApplicationData,
    RequirerUnitData,
)
from ops.testing import Context
from pydantic import TypeAdapter

from charm import HAProxyCharm
from state.charm_state import CharmState, ProxyMode

TEST_EXTERNAL_HOSTNAME_CONFIG = "haproxy.internal"
TEST_LOG_HASH_SALT = "test-salt"
TEST_LOG_HASH_CLIENT_ADDRESS = (
    f'%[src,concat(,,),regsub(^::ffff:,),concat(,,\\"{TEST_LOG_HASH_SALT}\\"),sha2(256),hex]:%cp'
)


def model_to_relation_data(model) -> dict[str, str]:
    """Serialize a pydantic model or dataclass the same way Relation.save does."""
    if hasattr(model, "model_dump"):
        data = model.model_dump(mode="json", by_alias=True)
    else:
        data = TypeAdapter(type(model)).dump_python(model, mode="json")
    return {key: json.dumps(value) for key, value in data.items()}


@pytest.fixture(name="hashed_charm_state")
def hashed_charm_state_fixture() -> CharmState:
    """Return a minimal CharmState with client IP hashing enabled."""
    return CharmState(
        mode=ProxyMode.NOPROXY,
        enable_hsts=False,
        global_max_connection=1024,
        client_ip_hash_salt=TEST_LOG_HASH_SALT,
    )


@pytest.fixture(scope="function", name="systemd_mock")
def systemd_mock_fixture(monkeypatch: pytest.MonkeyPatch):
    """Mock systemd lib methods."""
    monkeypatch.setattr("charmlibs.systemd.service_reload", MagicMock())
    monkeypatch.setattr("charmlibs.systemd.service_running", MagicMock(return_value=True))


@pytest.fixture(scope="function", name="mocks_external_calls")
def mocks_external_calls_fixture(monkeypatch: pytest.MonkeyPatch):
    """Mock external calls."""
    monkeypatch.setattr("haproxy.HAProxyService._validate_haproxy_config", MagicMock())
    monkeypatch.setattr("haproxy.pin_haproxy_package_version", MagicMock())
    monkeypatch.setattr("keepalived.KeepalivedService.install", MagicMock())
    monkeypatch.setattr("keepalived.KeepalivedService.reconcile", MagicMock())


@pytest.fixture(scope="function", name="mocks_tls_ca_write")
def mocks_tls_ca_write_fixture(monkeypatch: pytest.MonkeyPatch):
    """Mock TLS CA write."""
    monkeypatch.setattr("charm.TLSRelationService.update_trusted_cas", MagicMock())


@pytest.fixture(scope="function", name="ca_certificate_and_key")
def ca_certificate_and_key_fixture() -> typing.Tuple[Certificate, PrivateKey]:
    """Ca Certificate and private key."""
    private_key_ca = PrivateKey.generate()
    ca = Certificate.generate_self_signed_ca(
        CertificateRequestAttributes(common_name="caname", is_ca=True),
        private_key_ca,
        timedelta(days=10),
    )
    return ca, private_key_ca


@pytest.fixture(scope="function", name="csr_certificate_and_key")
def csr_certificate_and_key_fixture(
    ca_certificate_and_key,
) -> typing.Tuple[CertificateSigningRequest, Certificate, PrivateKey]:
    """Ca Certificate and private key."""
    ca, private_key_ca = ca_certificate_and_key
    private_key = PrivateKey.generate()
    csr_attributes = CertificateRequestAttributes(common_name=TEST_EXTERNAL_HOSTNAME_CONFIG)
    csr = csr_attributes.generate_csr(private_key)
    certificate = Certificate.generate(
        csr=csr, ca=ca, ca_private_key=private_key_ca, validity=timedelta(days=5)
    )
    return csr, certificate, private_key


@pytest.fixture(scope="function", name="certificates_relation_data")
def certificates_relation_data_fixture(
    csr_certificate_and_key,
    ca_certificate_and_key,
) -> dict[str, str]:
    """Mock tls_certificates relation data."""
    csr, cert, _ = csr_certificate_and_key
    ca_cert, _ = ca_certificate_and_key
    return {
        "certificates": json.dumps(
            [
                {
                    "ca": ca_cert.raw,
                    "certificate_signing_request": csr.raw,
                    "certificate": cert.raw,
                    "chain": [
                        cert.raw,
                        ca_cert.raw,
                    ],
                },
            ]
        )
    }


@pytest.fixture(scope="function", name="mock_certificate_and_key")
def mock_certificate_fixture(
    monkeypatch: pytest.MonkeyPatch,
    csr_certificate_and_key,
) -> typing.Tuple[Certificate, PrivateKey]:
    """Mock tls certificate from a tls provider charm."""
    _, certificate, private_key = csr_certificate_and_key

    provider_cert_mock = MagicMock()
    provider_cert_mock.certificate = certificate
    monkeypatch.setattr(
        (
            "charmlibs.interfaces.tls_certificates"
            ".TLSCertificatesRequiresV4.get_assigned_certificate"
        ),
        MagicMock(return_value=(provider_cert_mock, private_key)),
    )
    monkeypatch.setattr(
        (
            "charmlibs.interfaces.tls_certificates"
            ".TLSCertificatesRequiresV4.get_assigned_certificates"
        ),
        MagicMock(return_value=([provider_cert_mock], private_key)),
    )
    return certificate, private_key


@pytest.fixture(scope="function", name="ingress_requirer_application_data")
def ingress_requirer_application_data_fixture() -> dict[str, str]:
    """Mock ingress requirer application data."""
    return {
        "name": '"ingress_requirer"',
        "model": '"testing"',
        "port": "8080",
        "strip_prefix": "false",
        "redirect_https": "false",
    }


@pytest.fixture(scope="function", name="ingress_requirer_unit_data")
def ingress_requirer_unit_data_fixture() -> dict[str, str]:
    """Mock ingress requirer unit data."""
    return {"host": '"testing.ingress"', "ip": '"10.0.0.1"'}


@pytest.fixture(scope="function", name="ingress_per_unit_requirer_data")
def ingress_per_unit_requirer_data_fixture() -> dict[str, str]:
    """Mock ingress per unit requirer data."""
    return {
        "model": '"testing"',
        "name": "ingress-requirer/0",
        "host": '"ingress-requirer-0.ingress-requirer-endpoints.testing.svc.cluster.local"',
        "port": "8080",
        "strip-prefix": "true",
    }


# Scenario
@pytest.fixture(name="context_with_install_mock")
def context_with_install_mock_fixture():
    """Context relation fixture.

    Yield: The modeled haproxy-peers relation.
    """
    with (
        patch("haproxy.HAProxyService.install") as install_mock,
        patch("haproxy.HAProxyService.reconcile_default") as reconcile_default_mock,
        patch("keepalived.KeepalivedService.install") as keepalived_install_mock,
        patch("keepalived.KeepalivedService.reconcile"),
        patch("haproxy.HAProxyService.reconcile_ingress") as reconcile_ingress_mock,
        patch("tls_relation.TLSRelationService.write_certificate_to_unit"),
    ):
        yield (
            Context(
                charm_type=HAProxyCharm,
            ),
            (
                install_mock,
                reconcile_default_mock,
                keepalived_install_mock,
                reconcile_ingress_mock,
            ),
        )


@pytest.fixture(name="keepalived_config_context")
def keepalived_config_context_fixture(monkeypatch: pytest.MonkeyPatch):
    """Provide a config-changed context with keepalived external calls mocked."""
    monkeypatch.setattr("keepalived.KeepalivedService.install", MagicMock())
    monkeypatch.setattr("haproxy.HAProxyService.reconcile_default", MagicMock())
    return Context(charm_type=HAProxyCharm)


@pytest.fixture(name="context_with_reconcile_mock")
def context_with_reconcile_mock_fixture():
    """Context relation fixture.

    Yield: The modeled haproxy-peers relation.
    """
    with (
        patch("haproxy.HAProxyService.reconcile_haproxy_route") as reconcile_mock,
        patch("tls_relation.TLSRelationService.write_certificate_to_unit"),
        patch("charm.HAProxyCharm._get_unit_address") as get_unit_address_mock,
        patch("haproxy.HAProxyService.install"),
        patch("keepalived.KeepalivedService.install"),
        patch("keepalived.KeepalivedService.reconcile"),
    ):
        get_unit_address_mock.return_value = "10.0.0.1"
        yield (
            Context(
                charm_type=HAProxyCharm,
            ),
            reconcile_mock,
        )


@pytest.fixture(name="peer_relation")
def peer_relation_fixture():
    """Peer relation fixture.

    Yield: The modeled haproxy-peers relation.
    """
    return ops.testing.PeerRelation(
        endpoint="haproxy-peers",
        peers_data={},
    )


@pytest.fixture(name="ingress_per_unit_integration")
def ingress_per_unit_integration_fixture(ingress_per_unit_requirer_data):
    """Ingress integration fixture.

    Returns: The modeled ingress integration.
    """
    return ops.testing.Relation(
        endpoint="ingress-per-unit",
        remote_app_name="requirer",
        remote_units_data={0: ingress_per_unit_requirer_data},
    )


@pytest.fixture(name="ingress_integration")
def ingress_integration_fixture(ingress_requirer_application_data, ingress_requirer_unit_data):
    """Ingress integration fixture.

    Returns: The modeled ingress integration.
    """
    return ops.testing.Relation(
        endpoint="ingress",
        remote_app_name="requirer",
        remote_app_data=ingress_requirer_application_data,
        remote_units_data={0: ingress_requirer_unit_data},
    )


@pytest.fixture(name="certificates_integration")
def certificates_integration_fixture(certificates_relation_data, csr_certificate_and_key):
    """Certificates integration fixture.

    Returns: The modeled ingress integration.
    """
    csr, _, _ = csr_certificate_and_key
    return ops.testing.Relation(
        endpoint="certificates",
        remote_app_data=certificates_relation_data,
        local_unit_data={
            "certificate_signing_requests": json.dumps(
                [
                    {
                        "certificate_signing_request": csr.raw,
                        "ca": False,
                    },
                ]
            )
        },
    )


@pytest.fixture(name="receive_ca_certs_relation")
def receive_ca_certs_relation_fixture(ca_certificate_and_key):
    """Receive ca certs relation fixture.

    Args:
        ca_certificate_and_key: The ca certificate for the relation.

    Returns: The modeled relation.
    """
    ca_certificate, _ = ca_certificate_and_key
    return ops.testing.Relation(
        endpoint="receive-ca-certs",
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={
            "certificates": json.dumps([ca_certificate.raw]),
            "version": "1",
        },
    )


@pytest.fixture(name="base_state")
def base_state_fixture(peer_relation):
    """Base state fixture.

    Args:
        peer_relation: peer relation fixture

    Yield: The modeled haproxy-peers relation.
    """
    input_state = {
        "relations": [peer_relation],
        "leader": True,
    }
    return input_state


@pytest.fixture(name="base_state_with_ingress")
def base_state_with_ingress_fixture(peer_relation, ingress_integration, certificates_integration):
    """Base state fixture with ingress integration.

    Args:
        peer_relation: peer relation fixture.
        ingress_integration: ingress integration fixture.
        certificates_integration: certificates integration fixture.

    Yield: The modeled haproxy-peers relation.
    """
    input_state = {
        "relations": [peer_relation, ingress_integration, certificates_integration],
        "config": {
            "external-hostname": "ingress.local",
        },
        "leader": True,
    }
    return input_state


@pytest.fixture(name="haproxy_route_requirer_application_data_with_hosts")
def haproxy_route_requirer_application_data_with_hosts_fixture():
    """haproxy-route requirer application data with hosts attribute set."""
    return model_to_relation_data(
        RequirerApplicationData(
            service="test-service",
            ports=[8080, 8443],
            hosts=["10.0.0.1", "10.0.0.2"],
            hostname=TEST_EXTERNAL_HOSTNAME_CONFIG,
        )
    )


@pytest.fixture(name="base_state_haproxy_route")
def base_state_haproxy_route_fixture(
    peer_relation, certificates_integration, haproxy_route_requirer_application_data_with_hosts
):
    """Base state fixture with haproxy-route integration.

    Args:
        peer_relation: peer relation fixture.
        certificates_integration: certificates integration fixture.
        haproxy_route_requirer_application_data_with_hosts: Requirer application data.

    Yield: The modeled haproxy-peers relation.
    """
    input_state = {
        "relations": [
            peer_relation,
            certificates_integration,
            build_haproxy_route_relation(),
        ],
        "config": {
            "external-hostname": "haproxy.internal",
        },
        "leader": True,
    }
    return input_state


def build_haproxy_route_relation(
    service="ingress-configurator", hostname=TEST_EXTERNAL_HOSTNAME_CONFIG
):
    return ops.testing.Relation(
        endpoint="haproxy-route",
        interface="haproxy-route",
        local_app_data={"endpoints": f'["https://{hostname}/"]'},
        local_unit_data={},
        remote_app_name="ingress-configurator",
        limit=1,
        remote_app_data=model_to_relation_data(
            RequirerApplicationData(
                service=service,
                ports=[8080, 8443],
                hosts=["10.0.0.1", "10.0.0.2"],
                hostname=TEST_EXTERNAL_HOSTNAME_CONFIG,
            )
        ),
        remote_units_data={
            0: model_to_relation_data(RequirerUnitData(address=IPv4Address("10.0.0.1")))
        },
    )


def build_spoe_auth_relation(hostname=TEST_EXTERNAL_HOSTNAME_CONFIG):
    return ops.testing.Relation(
        endpoint="spoe-auth",
        interface="spoe-auth",
        remote_app_name="haproxy-spoe-auth",
        remote_app_data=SpoeAuthProviderAppData(
            cookie_name="authsession",
            event="on-frontend-http-request",
            hostname=hostname,
            message_name="try-auth-oidc",
            oidc_callback_path="/oauth2/callback",
            oidc_callback_port=5000,
            spop_port=8081,
            var_authenticated_scope="sess",
            var_authenticated="is_authenticated",
            var_redirect_url_scope="sess",
            var_redirect_url="redirect_url",
        ).dump(),
        remote_units_data={1: SpoeAuthProviderUnitData(address=IPv4Address("10.0.0.1")).dump()},
    )


@pytest.fixture(name="base_state_with_ingress_per_unit")
def base_state_with_ingress_per_unit_fixture(
    peer_relation, ingress_per_unit_integration, certificates_integration
):
    """Base state fixture with ingress per unit integration.

    Args:
        peer_relation: peer relation fixture.
        ingress_per_unit_integration: ingress per unit integration fixture.
        certificates_integration: certificates integration fixture.

    Yield: The modeled haproxy-peers relation.
    """
    input_state = {
        "relations": [peer_relation, ingress_per_unit_integration, certificates_integration],
        "config": {
            "external-hostname": "ingress.local",
        },
        "leader": True,
    }
    return input_state


@pytest.fixture(autouse=True)
def mock_out_validate_global_max_conn_check(monkeypatch):
    """Mock out State.validate_global_max_conn.

    This function shells out to `sysctl` which is unnecessary and not
    representative on a machine where unit tests are run.
    """
    monkeypatch.setattr(
        "state.charm_state.check_output", Mock(return_value="fs.file-max = 9223372036854775807")
    )


@pytest.fixture(name="tcp_reconcile_context")
def tcp_reconcile_context_fixture():
    """Context fixture that mocks haproxy reconciliation but allows publish_proxied_endpoints.

    Yields:
        Tuple of (Context, get_unit_address_mock).
    """
    with (
        patch("haproxy.HAProxyService.reconcile_haproxy_route"),
        patch("tls_relation.TLSRelationService.write_certificate_to_unit"),
        patch("charm.HAProxyCharm._get_unit_address") as get_unit_address_mock,
        patch("haproxy.HAProxyService.install"),
        patch("keepalived.KeepalivedService.install"),
        patch("keepalived.KeepalivedService.reconcile"),
    ):
        get_unit_address_mock.return_value = "10.0.0.1"
        yield (
            Context(
                charm_type=HAProxyCharm,
            ),
            get_unit_address_mock,
        )


def build_haproxy_route_tcp_relation(
    *,
    port: int | None = 4000,
    backend_port: int | None = None,
    port_mapping: str | None = None,
    sni: str | None = None,
    enforce_tls: bool = True,
    tls_terminate: bool = False,
    remote_app_name: str = "tcp-requirer",
    **application_data: typing.Any,
) -> ops.testing.Relation:
    """Build an ops.testing Relation for haproxy-route-tcp.

    Args:
        port: Frontend port.
        backend_port: Backend port (defaults to port).
        port_mapping: Port mapping in "frontend-range:backend-range" form.
        sni: Server Name Indication value.
        enforce_tls: Whether to enforce TLS.
        tls_terminate: Whether to terminate TLS.
        remote_app_name: Remote application name.
        application_data: Additional fields to add to the requirer application data.

    Returns:
        An ops.testing Relation for haproxy-route-tcp.
    """
    app_data: dict[str, typing.Any] = {
        "enforce_tls": enforce_tls,
        "tls_terminate": tls_terminate,
    }
    if port_mapping is not None:
        app_data["port_mapping"] = port_mapping
    else:
        if port is not None:
            app_data["port"] = port
        if backend_port is not None:
            app_data["backend_port"] = backend_port
    if sni is not None:
        app_data["sni"] = sni
    app_data.update(application_data)

    return ops.testing.Relation(
        endpoint="haproxy-route-tcp",
        interface="haproxy-route-tcp",
        remote_app_name=remote_app_name,
        remote_app_data=model_to_relation_data(TcpRequirerApplicationData(**app_data)),
        remote_units_data={0: model_to_relation_data(TcpRequirerUnitData(address="10.0.0.1"))},
    )


@pytest.fixture(scope="module", name="haproxy_route_tcp_relation_data")
def haproxy_route_tcp_relation_data_fixture() -> typing.Callable[..., HaproxyRouteTcpRequirerData]:
    """Get haproxy-route-tcp relation data generator."""

    def generate_requirer_data(
        *,
        relation_id: int = 0,
        **application_data: typing.Any,
    ) -> HaproxyRouteTcpRequirerData:
        """Generate haproxy-route-tcp relation data.

        Args:
            relation_id: Relation ID.
            application_data: Application data fields.

        Returns:
            HaproxyRouteTcpRequirerData: Generated relation data.
        """
        return HaproxyRouteTcpRequirerData(
            relation_id=relation_id,
            application="tcp-route-requirer",
            application_data=TcpRequirerApplicationData(**application_data),
            units_data=[TcpRequirerUnitData(address="10.0.0.1")],
        )

    return generate_requirer_data


@pytest.fixture(scope="module", name="haproxy_route_relation_data")
def haproxy_route_relation_data_fixture() -> typing.Callable[..., HaproxyRouteRequirerData]:
    """Get haproxy-route relation data generator."""

    def generate_requirer_data(
        service: str,
        *,
        relation_id: int = 1,
        **application_data: typing.Any,
    ) -> HaproxyRouteRequirerData:
        """Generate haproxy-route relation data.

        Args:
            service: Service name.
            relation_id: Relation ID.
            application_data: Application data fields.

        Returns:
            HaproxyRouteRequirerData: Generated relation data.
        """
        application_data_dict = {
            "service": service,
            "ports": [80],
        }
        application_data_dict.update(application_data)

        return HaproxyRouteRequirerData(
            relation_id=relation_id,
            application_data=RequirerApplicationData(**application_data_dict),
            units_data=[RequirerUnitData(address="10.0.0.1")],
        )

    return generate_requirer_data


@pytest.fixture(name="dns_record_relation")
def dns_record_relation_fixture():
    """DNS record relation fixture."""
    return ops.testing.Relation(endpoint="dns-record", remote_app_name="bind-operator")


@pytest.fixture(name="context_with_dns_mock")
def context_with_dns_mock_fixture():
    """Context fixture with dns_record and haproxy service mocked."""
    with (
        patch("haproxy.HAProxyService.install"),
        patch("haproxy.HAProxyService.reconcile_default"),
        patch("haproxy.HAProxyService.reconcile_ingress"),
        patch("keepalived.KeepalivedService.install"),
        patch("keepalived.KeepalivedService.reconcile"),
        patch("tls_relation.TLSRelationService.write_certificate_to_unit"),
        # Patch the class so its __init__ (which creates a Juju secret) is never called
        patch("charm.DNSRecordRequires"),
        patch("dns_record.DNSRecordService.update_dns_records") as update_dns_mock,
        patch(
            "charm.HAProxyCharm._get_certificate_requests",
            return_value=[CertificateRequestAttributes(common_name=TEST_EXTERNAL_HOSTNAME_CONFIG)],
        ),
    ):
        yield (
            Context(charm_type=HAProxyCharm),
            update_dns_mock,
        )
