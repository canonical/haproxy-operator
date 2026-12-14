# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for the COS Prometheus alert rules."""

import re
from pathlib import Path

import yaml
from cosl import JujuTopology
from cosl.rules import AlertRules

ALERT_RULES_FILE = (
    Path(__file__).parents[2] / "src" / "prometheus_alert_rules" / "haproxy_rules.yaml"
)

ALERT_NAME_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

EXPECTED_ALERTS = {
    "HaproxyHttpSlowingDown",
    "HaproxyDroppingLogs",
    "HaproxyBackendHealthcheckFlapping",
    "HaproxyServerHealthcheckFlapping",
    "HaproxyHighHttp4xxErrorRateBackend",
    "HaproxyHighHttp5xxErrorRateBackend",
    "HaproxyHighHttp4xxErrorRateServer",
    "HaproxyHighHttp5xxErrorRateServer",
    "HaproxyServerResponseErrors",
    "HaproxyBackendConnectionErrors",
    "HaproxyServerConnectionErrors",
    "HaproxyBackendMaxActiveSession",
    "HaproxyPendingRequests",
    "HaproxyRetryHigh",
    "HaproxyServerHealthcheckFailure",
    "HaproxyHasNoAliveBackends",
    "HaproxyFrontendSecurityBlockedRequests",
}


def _load_alert_rules() -> dict:
    """Load the HAProxy alert rules file."""
    with ALERT_RULES_FILE.open(encoding="utf-8") as rules_file:
        return yaml.safe_load(rules_file)


def _iter_rules(rules: dict):
    """Iterate over every rule in an alert rules file."""
    for group in rules["groups"]:
        yield from group["rules"]


def test_alert_rules_file_exists():
    """The COS agent provider discovers Prometheus rules from this directory."""
    assert ALERT_RULES_FILE.is_file()


def test_alert_rules_are_named_uniquely_and_validly():
    """
    arrange: load the HAProxy alert rules file.
    act: collect every alert name.
    assert: alert names are unique and valid Prometheus identifiers.
    """
    alert_names = [rule["alert"] for rule in _iter_rules(_load_alert_rules())]

    assert len(alert_names) == len(set(alert_names))
    for alert_name in alert_names:
        assert ALERT_NAME_PATTERN.match(alert_name), alert_name


def test_alert_rules_cover_expected_alerts():
    """
    arrange: load the HAProxy alert rules file.
    act: collect every alert name.
    assert: the expected HAProxy alerts are present.
    """
    alert_names = {rule["alert"] for rule in _iter_rules(_load_alert_rules())}

    assert alert_names >= EXPECTED_ALERTS


def test_alert_rules_have_required_fields():
    """
    arrange: load the HAProxy alert rules file.
    act: inspect every rule.
    assert: each rule has an expression, severity, summary and description.
    """
    for rule in _iter_rules(_load_alert_rules()):
        assert rule["expr"].strip()
        assert "haproxy_" in rule["expr"]
        assert rule["labels"]["severity"] in {"warning", "critical"}
        assert rule["annotations"]["summary"].strip()
        assert rule["annotations"]["description"].strip()


def test_alert_rules_are_annotated_with_juju_topology():
    """
    arrange: build the alert rules with a Juju topology.
    act: process the HAProxy alert rules file.
    assert: every rule carries the Juju topology labels and group name prefix.
    """
    topology = JujuTopology(
        model="test-model",
        model_uuid="00000000-0000-4000-8000-000000000000",
        application="haproxy",
        unit="haproxy/0",
        charm_name="haproxy",
    )
    alert_rules = AlertRules(query_type="promql", topology=topology)
    alert_rules.add_path(ALERT_RULES_FILE)

    groups = alert_rules.as_dict()["groups"]
    assert groups
    topology_prefix = topology.identifier.replace("-", "_")
    for group in groups:
        assert group["name"].startswith(topology_prefix)
        for rule in group["rules"]:
            assert rule["labels"]["juju_model"] == "test-model"
            assert rule["labels"]["juju_application"] == "haproxy"
            assert rule["labels"]["juju_charm"] == "haproxy"
