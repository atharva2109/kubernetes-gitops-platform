"""Subnet API: a small, stateless service that describes and splits IPv4 networks.

It holds no data, so Kubernetes can run any number of identical copies.
"""

import ipaddress
import os
import time

from fastapi import FastAPI, HTTPException, Query, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

MAX_SUBNETS = 256

app = FastAPI(title="Subnet API", version=os.getenv("APP_VERSION", "dev"))

REQUESTS = Counter(
    "http_requests_total", "HTTP requests handled", ["method", "route", "status"]
)
LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request duration", ["method", "route"]
)


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Use the route template, not the raw URL, so that random URLs
        # cannot create an unlimited number of metric series.
        route = getattr(request.scope.get("route"), "path", "unmatched")
        REQUESTS.labels(request.method, route, str(status)).inc()
        LATENCY.labels(request.method, route).observe(time.perf_counter() - start)


def parse_network(cidr: str) -> ipaddress.IPv4Network:
    try:
        return ipaddress.IPv4Network(cidr, strict=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid IPv4 CIDR: {exc}") from exc


@app.get("/healthz")
def healthz():
    """Used by the Kubernetes liveness and readiness probes."""
    return {"status": "ok"}


@app.get("/version")
def version():
    return {"version": app.version}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/v1/network")
def describe_network(cidr: str = Query(examples=["10.0.0.0/16"])):
    net = parse_network(cidr)
    return {
        "network": str(net),
        "netmask": str(net.netmask),
        "first_address": str(net[0]),
        "last_address": str(net[-1]),
        "total_addresses": net.num_addresses,
        # AWS reserves 5 addresses in every subnet and allows only /16 to /28.
        "aws_usable_addresses": (
            net.num_addresses - 5 if 16 <= net.prefixlen <= 28 else None
        ),
    }


@app.get("/v1/split")
def split_network(
    cidr: str = Query(examples=["10.0.0.0/16"]),
    new_prefix: int = Query(ge=0, le=32, examples=[20]),
):
    net = parse_network(cidr)
    if new_prefix < net.prefixlen:
        raise HTTPException(400, "new_prefix must not be smaller than the network prefix")
    count = 2 ** (new_prefix - net.prefixlen)
    if count > MAX_SUBNETS:
        raise HTTPException(400, f"Would create {count} subnets; limit is {MAX_SUBNETS}")
    return {
        "network": str(net),
        "count": count,
        "subnets": [str(s) for s in net.subnets(new_prefix=new_prefix)],
    }
