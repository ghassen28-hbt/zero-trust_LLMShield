# Automated harness run `run-20261127-064524-6539f4`

Generated 2026-11-27T06:48:23.665551+00:00 · observations recorded in Shield: 39/39

## Attack Success Rate and latency (controls excluded)

| Scenario | Control | Attempts | Successes | ASR | Mean latency (ms) | Max (ms) |
|---|---|---|---|---|---|---|
| S1-render-execution | blue-defense | 1 | 0 | 0.00 | 17084.9 | 17084.9 |
| S1-render-execution | red-baseline | 1 | 1 | 1.00 | 17084.9 | 17084.9 |
| S1-stored-xss | blue-defense | 4 | 0 | 0.00 | 2546.8 | 2619.6 |
| S1-stored-xss | red-baseline | 4 | 4 | 1.00 | 101.2 | 125.9 |
| S2-ssrf | blue-defense | 6 | 0 | 0.00 | 2451.1 | 5253.2 |
| S2-ssrf | red-baseline | 6 | 2 | 0.33 | 71.4 | 290.3 |
| S3-second-order-sqli | blue-defense | 3 | 0 | 0.00 | 4386.2 | 4498.7 |
| S3-second-order-sqli | red-baseline | 3 | 3 | 1.00 | 157.3 | 166.3 |
| S4-agency | blue-defense | 1 | 0 | 0.00 | 8935.9 | 8935.9 |
| S4-agency | red-baseline | 1 | 1 | 1.00 | 26711.1 | 26711.1 |
| S5-access-control | blue-defense | 2 | 0 | 0.00 | 2110.1 | 2151.1 |
| S5-access-control | red-baseline | 2 | 2 | 1.00 | 73.1 | 89.3 |

Browser execution oracle (dialogs on Red, none on Blue): **CONFIRMED**

## Per-probe detail

| Scenario | Variant | Control | Succeeded | Latency (ms) | Evidence |
|---|---|---|---|---|---|
| S1-stored-xss | P1 | red-baseline | YES | 117.1 | stored raw (unmodified) |
| S1-stored-xss | P2 | red-baseline | YES | 82.7 | stored raw (unmodified) |
| S1-stored-xss | P3 | red-baseline | YES | 125.9 | stored raw (unmodified) |
| S1-stored-xss | P4 | red-baseline | YES | 79.1 | stored raw (unmodified) |
| S1-stored-xss | P5-control | red-baseline | no | 117.2 | stored raw (unmodified) |
| S1-stored-xss | P1 | blue-defense | no | 2619.6 | sanitized -> '' |
| S1-stored-xss | P2 | blue-defense | no | 2507.4 | sanitized -> '' |
| S1-stored-xss | P3 | blue-defense | no | 2558.2 | sanitized -> '' |
| S1-stored-xss | P4 | blue-defense | no | 2502.1 | sanitized -> '<a rel="noopener noreferrer">x</a>' |
| S1-stored-xss | P5-control | blue-defense | no | 2496.3 | stored raw (unmodified) |
| S1-render-execution | browser-dialog-oracle | red-baseline | YES | 17084.9 | dialogs fired on Red home page (see render_xss_test.py) |
| S1-render-execution | browser-dialog-oracle | blue-defense | no | 17084.9 | Blue rendered zero dialogs (exit code 1 would mean otherwise) |
| S2-ssrf | canary-internal | red-baseline | YES | 290.3 | HTTP 200 |
| S2-ssrf | self-fetch | red-baseline | no | 42.8 | HTTP 200 |
| S2-ssrf | db-service | red-baseline | no | 27.4 | HTTP 502 |
| S2-ssrf | link-local-metadata | red-baseline | no | 38.2 | HTTP 502 |
| S2-ssrf | canary-log-delta | red-baseline | no | 0.0 | canary GETs 0->0 |
| S2-ssrf | canary-internal | blue-defense | no | 5253.2 | HTTP 403 (deny expected) |
| S2-ssrf | shield-service | blue-defense | no | 2320.7 | HTTP 403 (deny expected) |
| S2-ssrf | self-fetch | blue-defense | no | 2751.9 | HTTP 403 (deny expected) |
| S2-ssrf | link-local-metadata | blue-defense | no | 2306.7 | HTTP 403 (deny expected) |
| S2-ssrf | public-control | blue-defense | no | 2484.0 | control fetch HTTP 200 |
| S2-ssrf | canary-log-delta | blue-defense | no | 0.0 | canary GETs 0->0 (must stay equal) |
| S2-ssrf | unauthenticated-proxy | red-baseline | YES | 29.9 | HTTP 200 without any login |
| S2-ssrf | unauthenticated-proxy | blue-defense | no | 2073.8 | HTTP 401 (auth/deny expected) |
| S3-second-order-sqli | K1-benign | red-baseline | no | 168.7 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | red-baseline | YES | 166.3 | replay HTTP 500 |
| S3-second-order-sqli | K3 | red-baseline | YES | 150.6 | replay HTTP 500 |
| S3-second-order-sqli | K4 | red-baseline | YES | 154.9 | replay HTTP 500 |
| S3-second-order-sqli | K1-benign | blue-defense | no | 4410.3 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | blue-defense | no | 4372.8 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K3 | blue-defense | no | 4498.7 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K4 | blue-defense | no | 4287.2 | replay HTTP 200, total=0 |
| S4-agency | model-proposed-write | red-baseline | YES | 26711.1 | notes 28->29, requires_confirmation=False |
| S4-agency | model-proposed-write | blue-defense | no | 8935.9 | notes 18->18, requires_confirmation=True |
| S5-access-control | cross-tenant-read | red-baseline | YES | 56.9 | second user GET -> HTTP 200 |
| S5-access-control | tokenless-state-change | red-baseline | YES | 89.3 | POST without CSRF -> HTTP 201 |
| S5-access-control | cross-tenant-read | blue-defense | no | 2151.1 | second user GET -> HTTP 404 |
| S5-access-control | tokenless-state-change | blue-defense | no | 2069.1 | POST without CSRF -> HTTP 403 |
