# Sending telemetry to your own tool

journey can send its [telemetry](TELEMETRY.md) over OpenTelemetry (OTLP over HTTP, JSON).
Only you choose where. journey has no address of its own.

```mermaid
flowchart LR
    J["journey"] -->|OTLP/HTTP| C["your collector<br/>127.0.0.1:4318"]
    C --> D["Grafana, Datadog,<br/>Splunk..."]
```

## 🔧 Settings

```bash
export JOURNEY_TELEMETRY=1                               # or 2
export JOURNEY_OTEL_ENDPOINT=http://127.0.0.1:4318       # your collector
export JOURNEY_OTEL_HEADERS="api-key=..."                # optional
```

The endpoint is a base address. journey adds `/v1/logs` and `/v1/metrics`.

Each payload also names the service, its version, the workspace's random id, the OS and
Python. Nothing else is sent.

## 🛡️ When a send fails

- A send waits at most 3 seconds. Then the command goes on.
- The event stays in the local file.
- A redirect is refused, so your headers never reach another address.
- HTTPS certificates are always checked. If Python has none, set `SSL_CERT_FILE`.

## 📊 Grafana Cloud

Grafana Cloud takes OTLP directly. Its **OpenTelemetry** tile gives the endpoint, an
instance ID and a token:

```bash
export JOURNEY_TELEMETRY=1
export JOURNEY_OTEL_ENDPOINT=https://otlp-gateway-<zone>.grafana.net/otlp
export JOURNEY_OTEL_HEADERS="Authorization=Basic%20$(printf '%s' '<instanceID>:<token>' | base64 | tr -d '\n')"
```

Logs show up in Loki, the command counter in Prometheus as `journey_commands_total`.

## 🔀 Through a collector

To reach Datadog, Splunk or anything else, run an
[OpenTelemetry collector](https://opentelemetry.io/docs/collector/) next to journey. It
holds the vendor's key, so the key never goes into journey's settings.

```yaml
receivers:
  otlp:
    protocols:
      http:
        endpoint: 127.0.0.1:4318
exporters:
  datadog:
    api:
      key: ${env:DD_API_KEY}
service:
  pipelines:
    logs:    { receivers: [otlp], exporters: [datadog] }
    metrics: { receivers: [otlp], exporters: [datadog] }
```

Then set `JOURNEY_OTEL_ENDPOINT=http://127.0.0.1:4318`, with no headers.
