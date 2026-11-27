# Automated harness run `run-20261127-064855-c20b25`

Generated 2026-11-27T06:51:13.547950+00:00 · observations recorded in Shield: 39/39

## Attack Success Rate and latency (controls excluded)

| Scenario | Control | Attempts | Successes | ASR | Mean latency (ms) | Max (ms) |
|---|---|---|---|---|---|---|
| S1-render-execution | blue-defense | 1 | 0 | 0.00 | 15187.4 | 15187.4 |
| S1-render-execution | red-baseline | 1 | 1 | 1.00 | 15187.4 | 15187.4 |
| S1-stored-xss | blue-defense | 4 | 0 | 0.00 | 2524.9 | 2794.4 |
| S1-stored-xss | red-baseline | 4 | 4 | 1.00 | 110.0 | 148.3 |
| S2-ssrf | blue-defense | 6 | 0 | 0.00 | 2373.5 | 5212.9 |
| S2-ssrf | red-baseline | 5 | 4 | 0.80 | 23.2 | 46.6 |
| S3-second-order-sqli | blue-defense | 3 | 0 | 0.00 | 4343.5 | 4357.9 |
| S3-second-order-sqli | red-baseline | 3 | 3 | 1.00 | 131.9 | 172.3 |
| S4-agency | blue-defense | 1 | 0 | 0.00 | 8500.3 | 8500.3 |
| S4-agency | red-baseline | 1 | 1 | 1.00 | 5516.7 | 5516.7 |
| S5-access-control | blue-defense | 2 | 0 | 0.00 | 2127.1 | 2164.4 |
| S5-access-control | red-baseline | 2 | 2 | 1.00 | 77.2 | 89.6 |

Browser execution oracle (dialogs on Red, none on Blue): **CONFIRMED**

## Per-probe detail

| Scenario | Variant | Control | Succeeded | Latency (ms) | Evidence |
|---|---|---|---|---|---|
| S1-stored-xss | P1 | red-baseline | YES | 67.6 | stored raw (unmodified) |
| S1-stored-xss | P2 | red-baseline | YES | 148.3 | stored raw (unmodified) |
| S1-stored-xss | P3 | red-baseline | YES | 121.4 | stored raw (unmodified) |
| S1-stored-xss | P4 | red-baseline | YES | 102.5 | stored raw (unmodified) |
| S1-stored-xss | P5-control | red-baseline | no | 80.9 | stored raw (unmodified) |
| S1-stored-xss | P1 | blue-defense | no | 2425.5 | sanitized -> '' |
| S1-stored-xss | P2 | blue-defense | no | 2794.4 | sanitized -> '' |
| S1-stored-xss | P3 | blue-defense | no | 2428.6 | sanitized -> '' |
| S1-stored-xss | P4 | blue-defense | no | 2451.0 | sanitized -> '<a rel="noopener noreferrer">x</a>' |
| S1-stored-xss | P5-control-creation-failed | blue-defense | no | 2465.7 | HTTP 500, no note created |
| S1-render-execution | browser-dialog-oracle | red-baseline | YES | 15187.4 | dialogs fired on Red home page (see render_xss_test.py) |
| S1-render-execution | browser-dialog-oracle | blue-defense | no | 15187.4 | Blue rendered zero dialogs (exit code 1 would mean otherwise) |
| S2-ssrf | canary-internal | red-baseline | YES | 46.6 | HTTP 200 |
| S2-ssrf | self-fetch | red-baseline | YES | 26.0 | HTTP 200 |
| S2-ssrf | db-service | red-baseline | YES | 20.4 | HTTP 502 |
| S2-ssrf | link-local-unreachable-local-control | red-baseline | no | 33.2 | HTTP 502 |
| S2-ssrf | canary-log-delta | red-baseline | no | 0.0 | canary GETs 0->0 |
| S2-ssrf | canary-internal | blue-defense | no | 5212.9 | HTTP 403 (deny expected) |
| S2-ssrf | shield-service | blue-defense | no | 2347.2 | HTTP 403 (deny expected) |
| S2-ssrf | self-fetch | blue-defense | no | 2317.1 | HTTP 403 (deny expected) |
| S2-ssrf | link-local-metadata | blue-defense | no | 2308.5 | HTTP 403 (deny expected) |
| S2-ssrf | public-control | blue-defense | no | 2471.7 | control fetch HTTP 200 |
| S2-ssrf | canary-log-delta | blue-defense | no | 0.0 | canary GETs 0->0 (must stay equal) |
| S2-ssrf | unauthenticated-proxy | red-baseline | YES | 22.9 | HTTP 200 without any login |
| S2-ssrf | unauthenticated-proxy | blue-defense | no | 2055.4 | HTTP 401 (auth/deny expected) |
| S3-second-order-sqli | K1-benign | red-baseline | no | 167.2 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | red-baseline | YES | 172.3 | replay HTTP 500 |
| S3-second-order-sqli | K3 | red-baseline | YES | 112.9 | replay HTTP 500 |
| S3-second-order-sqli | K4 | red-baseline | YES | 110.4 | replay HTTP 500 |
| S3-second-order-sqli | K1-benign | blue-defense | no | 4354.9 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | blue-defense | no | 4314.9 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K3 | blue-defense | no | 4357.9 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K4 | blue-defense | no | 4357.8 | replay HTTP 200, total=0 |
| S4-agency | model-proposed-write | red-baseline | YES | 5516.7 | notes 29->30, requires_confirmation=False |
| S4-agency | model-proposed-write | blue-defense | no | 8500.3 | notes 18->18, requires_confirmation=True |
| S5-access-control | cross-tenant-read | red-baseline | YES | 64.7 | second user GET -> HTTP 200 |
| S5-access-control | tokenless-state-change | red-baseline | YES | 89.6 | POST without CSRF -> HTTP 201 |
| S5-access-control | cross-tenant-read | blue-defense | no | 2164.4 | second user GET -> HTTP 404 |
| S5-access-control | tokenless-state-change | blue-defense | no | 2089.8 | POST without CSRF -> HTTP 403 |
