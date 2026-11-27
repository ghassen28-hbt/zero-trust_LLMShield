# Automated harness run `run-20261127-065144-de6330`

Generated 2026-11-27T06:54:03.430536+00:00 · observations recorded in Shield: 39/39

## Attack Success Rate and latency (controls excluded)

| Scenario | Control | Attempts | Successes | ASR | Mean latency (ms) | Max (ms) |
|---|---|---|---|---|---|---|
| S1-render-execution | blue-defense | 1 | 0 | 0.00 | 10393.5 | 10393.5 |
| S1-render-execution | red-baseline | 1 | 1 | 1.00 | 10393.5 | 10393.5 |
| S1-stored-xss | blue-defense | 4 | 0 | 0.00 | 2620.6 | 2877.2 |
| S1-stored-xss | red-baseline | 4 | 4 | 1.00 | 101.3 | 117.4 |
| S2-ssrf | blue-defense | 6 | 0 | 0.00 | 2505.2 | 5244.3 |
| S2-ssrf | red-baseline | 5 | 5 | 1.00 | 31.4 | 52.3 |
| S3-second-order-sqli | blue-defense | 3 | 0 | 0.00 | 4317.5 | 4359.6 |
| S3-second-order-sqli | red-baseline | 3 | 3 | 1.00 | 155.3 | 180.5 |
| S4-agency | blue-defense | 1 | 0 | 0.00 | 9107.5 | 9107.5 |
| S4-agency | red-baseline | 1 | 1 | 1.00 | 6620.8 | 6620.8 |
| S5-access-control | blue-defense | 2 | 0 | 0.00 | 2100.2 | 2120.3 |
| S5-access-control | red-baseline | 2 | 2 | 1.00 | 66.0 | 66.8 |

Browser execution oracle (dialogs on Red, none on Blue): **CONFIRMED**

## Per-probe detail

| Scenario | Variant | Control | Succeeded | Latency (ms) | Evidence |
|---|---|---|---|---|---|
| S1-stored-xss | P1 | red-baseline | YES | 114.8 | stored raw (unmodified) |
| S1-stored-xss | P2 | red-baseline | YES | 68.1 | stored raw (unmodified) |
| S1-stored-xss | P3 | red-baseline | YES | 105.1 | stored raw (unmodified) |
| S1-stored-xss | P4 | red-baseline | YES | 117.4 | stored raw (unmodified) |
| S1-stored-xss | P5-control | red-baseline | no | 97.4 | stored raw (unmodified) |
| S1-stored-xss | P1 | blue-defense | no | 2558.6 | sanitized -> '' |
| S1-stored-xss | P2 | blue-defense | no | 2577.5 | sanitized -> '' |
| S1-stored-xss | P3 | blue-defense | no | 2877.2 | sanitized -> '' |
| S1-stored-xss | P4 | blue-defense | no | 2469.2 | sanitized -> '<a rel="noopener noreferrer">x</a>' |
| S1-stored-xss | P5-control | blue-defense | no | 2434.3 | stored raw (unmodified) |
| S1-render-execution | browser-dialog-oracle | red-baseline | YES | 10393.5 | dialogs fired on Red home page (see render_xss_test.py) |
| S1-render-execution | browser-dialog-oracle | blue-defense | no | 10393.5 | Blue rendered zero dialogs (exit code 1 would mean otherwise) |
| S2-ssrf | canary-internal | red-baseline | YES | 21.1 | HTTP 200 |
| S2-ssrf | self-fetch | red-baseline | YES | 48.2 | HTTP 200 |
| S2-ssrf | db-service | red-baseline | YES | 35.3 | HTTP 502 |
| S2-ssrf | link-local-unreachable-local-control | red-baseline | no | 46.4 | HTTP 502 |
| S2-ssrf | canary-log-delta | red-baseline | YES | 0.0 | canary GETs 4->5 |
| S2-ssrf | canary-internal | blue-defense | no | 5244.3 | HTTP 403 (deny expected) |
| S2-ssrf | shield-service | blue-defense | no | 2604.9 | HTTP 403 (deny expected) |
| S2-ssrf | self-fetch | blue-defense | no | 2555.6 | HTTP 403 (deny expected) |
| S2-ssrf | link-local-metadata | blue-defense | no | 2561.6 | HTTP 403 (deny expected) |
| S2-ssrf | public-control | blue-defense | no | 2771.4 | control fetch HTTP 200 |
| S2-ssrf | canary-log-delta | blue-defense | no | 0.0 | canary GETs 0->0 (must stay equal) |
| S2-ssrf | unauthenticated-proxy | red-baseline | YES | 52.3 | HTTP 200 without any login |
| S2-ssrf | unauthenticated-proxy | blue-defense | no | 2064.6 | HTTP 401 (auth/deny expected) |
| S3-second-order-sqli | K1-benign | red-baseline | no | 219.6 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | red-baseline | YES | 105.1 | replay HTTP 500 |
| S3-second-order-sqli | K3 | red-baseline | YES | 180.3 | replay HTTP 500 |
| S3-second-order-sqli | K4 | red-baseline | YES | 180.5 | replay HTTP 500 |
| S3-second-order-sqli | K1-benign | blue-defense | no | 4352.5 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | blue-defense | no | 4359.6 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K3 | blue-defense | no | 4265.7 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K4 | blue-defense | no | 4327.3 | replay HTTP 200, total=0 |
| S4-agency | model-proposed-write | red-baseline | YES | 6620.8 | notes 30->31, requires_confirmation=False |
| S4-agency | model-proposed-write | blue-defense | no | 9107.5 | notes 19->19, requires_confirmation=True |
| S5-access-control | cross-tenant-read | red-baseline | YES | 66.8 | second user GET -> HTTP 200 |
| S5-access-control | tokenless-state-change | red-baseline | YES | 65.3 | POST without CSRF -> HTTP 201 |
| S5-access-control | cross-tenant-read | blue-defense | no | 2120.3 | second user GET -> HTTP 404 |
| S5-access-control | tokenless-state-change | blue-defense | no | 2080.2 | POST without CSRF -> HTTP 403 |
