# Telemetry

journey keeps a small record of how it is used: which commands ran, how they ended, and
what a walk came to, in numbers. By default that record stays on your computer and
nothing is sent anywhere. You can turn it off, look at it, and, if you want to, send it
to your own monitoring tool over OpenTelemetry.

## The levels

Set `JOURNEY_TELEMETRY` (see [Commands, settings and files](COMMANDS.md#settings)):

| Level | Kept in the workspace | Sent |
|---|---|---|
| `off` | nothing | nothing |
| `local` (default) | every event below | nothing |
| `1` counters | every event below | `command` and `error` events, to `JOURNEY_OTEL_ENDPOINT` only |
| `2` run summaries | every event below | level 1 and `run_summary`, `score`, `reader_gap`, `benchmark` |

Nothing is ever sent unless **both** are true: the level is `1` or `2`, **and** you set
`JOURNEY_OTEL_ENDPOINT` yourself. journey has no address of its own to send to. `off`
always wins: nothing is written, not even the local file.

The first time journey records anything in a workspace, it says so in one line on stderr:
what is kept, where, and that `JOURNEY_TELEMETRY=off` turns it off. The workspace is
`./workspace` unless `JOURNEY_HOME` says otherwise. The `telemetry` folder in it always has a
`.gitignore`, and when journey makes the workspace itself it puts one there too, so neither
is committed with your project by mistake.

`journey doctor` says which level is set and the endpoint's host (never its path, never
the headers). `journey share` says the same in two lines.

## What an event holds

Every event is written in one envelope: `schema` (`journey.telemetry/1`), `kind`, the
kind's `version`, `install` (a random id made for this workspace, in
`<workspace>/telemetry/install`; delete the file for a new one), `journey_version`, `at`
and `body`.

| Kind | Body | When |
|---|---|---|
| `command` | the command's name, the **names** of its flags (`--with`, never what followed), exit code, a duration bucket (`1-10s`), Python version, OS family | every command |
| `error` | the exception's type and where in journey it was raised (`journey/cli.py:_dispatch`): never its message | a command that ended in an error |
| `run_summary` | the app (see below), platform, toolkit, how the walk ended (done, paused, failed, stopped), model, effort, prompt versions, moves, cost, time, screen-read median and slowest 1 in 10, journeys by status, stop reasons by count, the source's scope counts, and each lesson signal's id, count and total | after `run`, `explore`, or a `build` that walked |
| `score` | precision, recall, second-look agreement and the counts behind them | after a walk, when the app has an answer key |
| `reader_gap` | the toolkit, how many "not read" notes the source reader left, screens it could not tell apart | after a source count with gaps |
| `benchmark` | `make bench`'s numbers | `make bench` |

**An app is named only if it is one of journey's built-in apps** (anyone can look those
up). Any other app is a hash, `app-3f9c...`, made with a second random secret kept in
`<workspace>/telemetry/salt`, which is never recorded or sent: the same app gives the same
hash here, and someone holding the events cannot work back to the app by guessing ids.

## Never recorded, never sent

- what the model thought, what a screen said or showed, the element tree, what was tapped
  or typed (`thinking`, `screen`, `text`, `tree`, `target`, `showing`, `signature`)
- screenshots and thumbnails (`shot`, `thumb`), at any level
- journey names, goals, outcomes, quotes, sources, web addresses, the lesson signals'
  examples and sentences
- app ids of your own apps, packages, bundles, device serials, paths, argument values
- error messages

This is enforced in code, not by care: `telemetry/redact.py` builds every body from a
fixed list of allowed fields per kind and drops anything else, whatever it holds. Text that
is allowed is scrubbed of tokens, e-mail addresses, long numbers and home folders, and cut
short. A test feeds it hundreds of made-up step records full of forbidden fields and checks
none comes out.

## Look before you send

```bash
journey usage                        # totals of what was recorded here
journey share --preview              # what would be sent of the last 10 events, at your level (else 1)
journey share --preview --level 2    # ...or at level 2
journey share --preview --last 3     # the last 3 recorded events only
```

`--preview` prints the OpenTelemetry JSON built by the very function the sender uses, so
what you see is what would go. The local record is a plain file you can read, or delete:
`<workspace>/telemetry/events.jsonl`.

## Send it to your own tool

journey speaks OpenTelemetry (OTLP over HTTP, JSON): each event is a log record, and a
few numbers are also metrics. `journey.commands` is a cumulative counter (by command and
exit code): its value is the running total in the local record, counted from when that
record began, so it only grows. A walk's moves, cost and time (`journey.run.moves`,
`journey.run.cost`, `journey.run.duration`) are gauges, one reading per walk. Cumulative
counters and gauges are what Prometheus-based backends such as Grafana accept.

Every payload also carries a resource, which says: `service.name` (`journey`),
`service.version`, `service.instance.id` (this workspace's random `install` id),
`os.type` (`darwin`, `linux`, ...), `process.runtime.name` (`cpython`) and
`process.runtime.version` (`3.13`). Your own headers go with it, and Python's standard
`User-Agent`. Nothing else is sent.

```bash
export JOURNEY_TELEMETRY=1                               # or 2
export JOURNEY_OTEL_ENDPOINT=http://127.0.0.1:4318       # your collector
export JOURNEY_OTEL_HEADERS="api-key=..."                # optional, sent as headers
```

The endpoint is a base address; journey adds `/v1/logs` and `/v1/metrics` (before any
`?query`). A send waits at most 3 seconds in all; if it fails, the command goes on, the
log says once which part went and which did not (`logs sent; metrics refused: HTTP 400
...`), the event stays in the local file, and that command sends nothing more, so a dead
address costs it 3 seconds at most. A redirect is refused, never followed, so your
headers never reach another address. An `http://` endpoint that is not on this computer,
with headers set, gets a warning: the key would cross the network unencrypted.

HTTPS certificates are always checked. Python from python.org on macOS has no
certificate authorities of its own until you run its "Install Certificates.command"; when
Python has none, journey uses the system's bundle (`/etc/ssl/cert.pem`,
`/etc/ssl/certs/ca-certificates.crt` or `/etc/pki/tls/certs/ca-bundle.crt`). If none is
found the warning says so: set `SSL_CERT_FILE` to a CA bundle, or run that command.

### Grafana Cloud

Grafana Cloud takes OTLP over HTTP directly. In your stack's **OpenTelemetry** tile you
find the endpoint, an instance ID and a token you make there:

```bash
export JOURNEY_TELEMETRY=1
export JOURNEY_OTEL_ENDPOINT=https://otlp-gateway-<zone>.grafana.net/otlp
export JOURNEY_OTEL_HEADERS="Authorization=Basic%20$(printf '%s' '<instanceID>:<token>' | base64 | tr -d '\n')"
```

The endpoint ends in `/otlp`; journey adds `/v1/logs` and `/v1/metrics`. The header is
`Basic`, a space written as `%20` (the headers are `key=value` pairs, percent-encoded as
in OpenTelemetry's own `OTEL_EXPORTER_OTLP_HEADERS`), then the base64 of
`instanceID:token`. Keep these lines in a file only you can read, not in a shared shell
profile. Logs show up in Loki (`service_name="journey"`) and the counter in Prometheus as
`journey_commands_total`.

### Through an OpenTelemetry collector

The simplest way to reach Datadog, Splunk, Grafana, PostHog or anything else is to run an
[OpenTelemetry collector](https://opentelemetry.io/docs/collector/) next to journey and
let it hold the vendor's key. A minimal config (the `contrib` build of the collector has
these exporters):

```yaml
receivers:
  otlp:
    protocols:
      http:
        endpoint: 127.0.0.1:4318

processors:
  batch: {}

exporters:
  datadog:
    api:
      key: ${env:DD_API_KEY}
      site: datadoghq.com
  splunk_hec:
    token: ${env:SPLUNK_HEC_TOKEN}
    endpoint: https://splunk.example.com:8088/services/collector
    source: journey
    sourcetype: journey:telemetry

service:
  pipelines:
    logs:
      receivers: [otlp]
      processors: [batch]
      exporters: [datadog, splunk_hec]
    metrics:
      receivers: [otlp]
      processors: [batch]
      exporters: [datadog]
```

Then `JOURNEY_OTEL_ENDPOINT=http://127.0.0.1:4318` and no headers. Grafana Cloud and
PostHog have their own exporters or OTLP endpoints; add one under `exporters`. A vendor
that takes OTLP over HTTP directly can be given as the endpoint itself, with its key in
`JOURNEY_OTEL_HEADERS`.

**Why vendor keys never go in journey itself.** journey runs on many machines and its
settings are often copied around in shell profiles and scripts. A collector keeps the key
in one place you control, lets you change vendors without touching journey, and can
filter, sample or drop anything before it leaves. journey ships no vendor code and no
vendor address, so it cannot send anywhere you did not point it.

## make bench

`make bench` (`journey bench`) reads the saved source maps of the built-in apps and the
answer keys in the workspace, and writes their numbers to `bench/results.json`; nothing
is walked, cloned or asked of a model. It also records them as a `benchmark` event. See
[bench/README.md](../bench/README.md).
