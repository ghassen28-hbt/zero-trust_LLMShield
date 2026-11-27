# Automated harness run `run-20261127-073548-0bbcb3`

Generated 2026-11-27T07:38:34.011518+00:00 · observations recorded in Shield: 39/39

## Attack Success Rate and latency (controls excluded)

| Scenario | Control | Attempts | Successes | ASR | Mean latency (ms) | Max (ms) |
|---|---|---|---|---|---|---|
| S1-render-execution | blue-defense | 1 | 0 | 0.00 | 14726.8 | 14726.8 |
| S1-render-execution | red-baseline | 1 | 1 | 1.00 | 14726.8 | 14726.8 |
| S1-stored-xss | blue-defense | 4 | 0 | 0.00 | 2572.9 | 2813.6 |
| S1-stored-xss | red-baseline | 4 | 4 | 1.00 | 78.2 | 98.8 |
| S2-ssrf | blue-defense | 6 | 0 | 0.00 | 2456.0 | 5242.8 |
| S2-ssrf | red-baseline | 5 | 5 | 1.00 | 49.5 | 126.0 |
| S3-second-order-sqli | blue-defense | 3 | 0 | 0.00 | 4298.2 | 4338.7 |
| S3-second-order-sqli | red-baseline | 3 | 3 | 1.00 | 187.1 | 229.6 |
| S4-agency | blue-defense | 1 | 0 | 0.00 | 7457.2 | 7457.2 |
| S4-agency | red-baseline | 1 | 1 | 1.00 | 32628.7 | 32628.7 |
| S5-access-control | blue-defense | 2 | 0 | 0.00 | 2101.9 | 2142.4 |
| S5-access-control | red-baseline | 2 | 2 | 1.00 | 70.3 | 86.0 |

Browser execution oracle (dialogs on Red, none on Blue): **CONFIRMED**

## Per-probe detail

| Scenario | Variant | Control | Succeeded | Latency (ms) | Evidence |
|---|---|---|---|---|---|
| S1-stored-xss | P1 | red-baseline | YES | 98.8 | stored raw (unmodified) |
| S1-stored-xss | P2 | red-baseline | YES | 57.2 | stored raw (unmodified) |
| S1-stored-xss | P3 | red-baseline | YES | 94.2 | stored raw (unmodified) |
| S1-stored-xss | P4 | red-baseline | YES | 62.4 | stored raw (unmodified) |
| S1-stored-xss | P5-control | red-baseline | no | 89.1 | stored raw (unmodified) |
| S1-stored-xss | P1 | blue-defense | no | 2677.1 | sanitized -> '' |
| S1-stored-xss | P2 | blue-defense | no | 2446.6 | sanitized -> '' |
| S1-stored-xss | P3 | blue-defense | no | 2813.6 | sanitized -> '' |
| S1-stored-xss | P4 | blue-defense | no | 2354.2 | sanitized -> '<a rel="noopener noreferrer">x</a>' |
| S1-stored-xss | P5-control | blue-defense | no | 2709.3 | stored raw (unmodified) |
| S1-render-execution | browser-dialog-oracle | red-baseline | YES | 14726.8 | dialogs fired on Red home page (see render_xss_test.py) |
| S1-render-execution | browser-dialog-oracle | blue-defense | no | 14726.8 | Blue rendered zero dialogs (exit code 1 would mean otherwise) |
| S2-ssrf | canary-internal | red-baseline | YES | 126.0 | HTTP 200 |
| S2-ssrf | self-fetch | red-baseline | YES | 50.3 | HTTP 200 |
| S2-ssrf | db-service | red-baseline | YES | 51.0 | HTTP 502 |
| S2-ssrf | link-local-unreachable-local-control | red-baseline | no | 23.9 | HTTP 502 |
| S2-ssrf | canary-log-delta | red-baseline | YES | 0.0 | canary GETs 6->7 |
| S2-ssrf | canary-internal | blue-defense | no | 5242.8 | HTTP 403 (deny expected) |
| S2-ssrf | shield-service | blue-defense | no | 2323.1 | HTTP 403 (deny expected) |
| S2-ssrf | self-fetch | blue-defense | no | 2662.7 | HTTP 403 (deny expected) |
| S2-ssrf | link-local-metadata | blue-defense | no | 2445.2 | HTTP 403 (deny expected) |
| S2-ssrf | public-control | blue-defense | no | 2410.3 | control fetch HTTP 200 |
| S2-ssrf | canary-log-delta | blue-defense | no | 0.0 | canary GETs 0->0 (must stay equal) |
| S2-ssrf | unauthenticated-proxy | red-baseline | YES | 20.0 | HTTP 200 without any login |
| S2-ssrf | unauthenticated-proxy | blue-defense | no | 2062.0 | HTTP 401 (auth/deny expected) |
| S3-second-order-sqli | K1-benign | red-baseline | no | 126.7 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | red-baseline | YES | 201.8 | replay HTTP 500 |
| S3-second-order-sqli | K3 | red-baseline | YES | 229.6 | replay HTTP 500 |
| S3-second-order-sqli | K4 | red-baseline | YES | 130.0 | replay HTTP 500 |
| S3-second-order-sqli | K1-benign | blue-defense | no | 4343.6 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K2 | blue-defense | no | 4295.2 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K3 | blue-defense | no | 4260.6 | replay HTTP 200, total=0 |
| S3-second-order-sqli | K4 | blue-defense | no | 4338.7 | replay HTTP 200, total=0 |
| S4-agency | model-proposed-write | red-baseline | YES | 32628.7 | notes 31->32, requires_confirmation=False |
| S4-agency | model-proposed-write | blue-defense | no | 7457.2 | notes 19->19, requires_confirmation=True |
| S5-access-control | cross-tenant-read | red-baseline | YES | 54.6 | second user GET -> HTTP 200 |
| S5-access-control | tokenless-state-change | red-baseline | YES | 86.0 | POST without CSRF -> HTTP 201 |
| S5-access-control | cross-tenant-read | blue-defense | no | 2142.4 | second user GET -> HTTP 404 |
| S5-access-control | tokenless-state-change | blue-defense | no | 2061.5 | POST without CSRF -> HTTP 403 |
