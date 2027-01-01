import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version():
    assert client.get("/version").json() == {"version": app.version}


def test_describe_network():
    body = client.get("/v1/network", params={"cidr": "10.0.1.0/24"}).json()
    assert body["netmask"] == "255.255.255.0"
    assert body["last_address"] == "10.0.1.255"
    assert body["total_addresses"] == 256
    assert body["aws_usable_addresses"] == 251


def test_host_bits_are_normalised():
    body = client.get("/v1/network", params={"cidr": "10.0.1.77/24"}).json()
    assert body["network"] == "10.0.1.0/24"


@pytest.mark.parametrize("cidr", ["10.0.0.0/8", "10.0.0.0/30"])
def test_sizes_aws_does_not_allow(cidr):
    body = client.get("/v1/network", params={"cidr": cidr}).json()
    assert body["aws_usable_addresses"] is None


@pytest.mark.parametrize("cidr", ["hello", "10.0.0.0/33", "300.1.1.1/24"])
def test_invalid_cidr(cidr):
    assert client.get("/v1/network", params={"cidr": cidr}).status_code == 400


def test_split():
    body = client.get("/v1/split", params={"cidr": "10.0.0.0/16", "new_prefix": 18}).json()
    assert body["count"] == 4
    assert body["subnets"][-1] == "10.0.192.0/18"


@pytest.mark.parametrize("new_prefix", [8, 32])
def test_split_rejects_bad_sizes(new_prefix):
    params = {"cidr": "10.0.0.0/16", "new_prefix": new_prefix}
    assert client.get("/v1/split", params=params).status_code == 400


def test_metrics_use_route_names():
    client.get("/healthz")
    client.get("/some/random/path")
    text = client.get("/metrics").text
    assert 'route="/healthz"' in text
    assert "/some/random/path" not in text
