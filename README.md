# Echo interLink Plugin

An interLink plugin that echoes all requests to stdout and drives a
simulated SLURM-style pod lifecycle (waiting -> running -> terminated)
with disk persistence — behaving like the docker/slurm plugins without
needing a real backend.

## Purpose

This plugin serves as:

- **Educational reference** for understanding the interLink plugin API
- **Testing tool** for debugging interLink core communication
- **Starting template** for building custom plugins

## Features

- ✅ Implements all required interLink plugin endpoints (`/create`, `/delete`, `/status`, `/getLogs`)
- ✅ Uses the official `interlink-plugin-sdk` Python package for type safety
- ✅ Pretty-prints all incoming requests to stdout for debugging
- ✅ Drives a simulated pod lifecycle: `waiting` -> `running` -> `terminated`
- ✅ Tracks pod→job mapping with a synthetic `jid` (like Slurm's JID)
- ✅ Writes a SLURM-style `slurm-<jid>.out` job output file containing the pod manifest
- ✅ Persists state to disk so the lifecycle survives restarts
- ✅ Configurable via `EchoConfig.yaml` (mirrors the docker/slurm plugin configs)
- ✅ Built with FastAPI for modern async Python web framework

## Requirements

- **Python 3.11+** (required by interlink-plugin-sdk)
- FastAPI
- uvicorn
- PyYAML
- interlink-plugin-sdk (local package)

## Installation

**Important:** This plugin requires Python 3.11 or higher. If your system Python is older, use Anaconda/Miniconda or pyenv.

### Check Python Version

```bash
python3 --version
# If < 3.11, use: /opt/anaconda3/bin/python --version (if you have Anaconda)
```

### Install

```bash
pip install https://github.com/chbrandt/interlink-echo-plugin/archive/refs/tags/v0.1.0.tar.gz
```

This will install the plugin and create an entrypoint/script named `interlink-echo-plugin`.
Run it to start the plugin server:

```bash
interlink-echo-plugin
```

## Development

### Install

```bash
cd interlink-echo-plugin

# If using system Python 3.11+
pip install -e . 
```

### Running the Plugin

Start the plugin server:

```bash
# Using system Python 3.11+
uvicorn interlink_echo_plugin:app --host 0.0.0.0 --port 4000

# Using Anaconda Python
/opt/anaconda3/bin/python -m uvicorn interlink_echo_plugin:app --host 0.0.0.0 --port 4000
```

The plugin will be available at `http://localhost:4000`.

### Test the Plugin

You can access the interactive API documentation at `http://localhost:4000/docs` when the server is running.

Test the `/create` endpoint:

```bash
curl -X POST http://localhost:4000/create \
  -H "Content-Type: application/json" \
  -d '{
    "pod": {
      "metadata": {"name": "test", "namespace": "default", "uid": "test-123"},
      "spec": {"containers": [{"name": "test", "image": "nginx", "tag": "latest"}]}
    },
    "container": []
  }'
```

## API Endpoints

### POST /create

Registers a pod in the in-memory store, assigns a synthetic job id
(`PodJID="echo-<n>"`), and writes a `slurm-<jid>.out` job output file.

**Request**: `Pod` object from interlink-plugin-sdk
**Response**: `CreateStruct` with `PodUID` and `PodJID="echo-<n>"`

### POST /delete

Removes a pod from the store and deletes its on-disk directory (like `scancel`).

**Request**: `PodRequest` object
**Response**: String confirmation message

### GET /status

Returns the status of one or more pods, advancing each through the simulated
lifecycle based on elapsed time since creation.

**Request**: List of `PodRequest` objects
**Response**: List of `PodStatus` objects; containers transition
`waiting` -> `running` -> `terminated` over time, with `JID` populated

### GET /getLogs

Returns the `slurm-<jid>.out` job output for a pod, sliced per the request
options (`tail`, `limitBytes`, `timestamps`, `sinceSeconds`/`sinceTime`).

**Request**: `LogRequest` object
**Response**: Plain text logs (synthetic SLURM-style output containing the
pod manifest + lifecycle lines)

## Example Output

When a pod creation request is received, the plugin prints:

```
============================================================
  CREATE
============================================================
{
  "pod": {
    "metadata": {
      "name": "test-pod",
      "uid": "abc-123",
      ...
    },
    "spec": {
      "containers": [...]
    }
  }
}
============================================================
```

## Configuration

The plugin reads `EchoConfig.yaml` (flat PascalCase YAML, mirroring
`SlurmConfig.yaml`/`DockerConfig`). The config path is resolved with the same
precedence as the Go plugins' `NewSlurmConfig()`:

1. `ECHOCONFIGPATH` env var
2. `/etc/interlink/EchoConfig.yaml`
3. built-in defaults (if no file is found, the plugin runs on defaults)

Selected fields can be overridden by environment variables (applied last):

| Field | Env override |
|---|---|
| `SidecarPort` | `SIDECARPORT` |
| `DataRootFolder` | `DATAROOTFOLDER` |
| `Namespace` | `NAMESPACE` |
| `VerboseLogging` | `VERBOSELOGGING` |
| `ErrorsOnlyLogging` | `ERRORSONLYLOGGING` |
| `WaitSeconds` | `ECHO_WAIT_SECONDS` |
| `RunSeconds` | `ECHO_RUN_SECONDS` |
| `ExitCode` | `ECHO_EXIT_CODE` |

See [`EchoConfig.yaml`](EchoConfig.yaml) for a commented example.

## Simulated Lifecycle

Instead of a real backend, the plugin simulates a SLURM-style pod lifecycle
in process memory, advanced on each `/status` call from the persisted
`created_at` timestamp:

- **waiting** — for the first `WaitSeconds` (default 2s)
- **running** — for the next `RunSeconds` (default 5s), with `startedAt` set
- **terminated** — after `WaitSeconds + RunSeconds`, with `exitCode`
  (default 0, `reason="Completed"`; non-zero → `reason="Failed"`)

This lets you test controllers, restart policies, and job completion against
the Virtual Kubelet without a real scheduler.

## Job Output File

On `/create`, the plugin writes a `slurm-<jid>.out` file under
`<DataRootFolder>/<namespace>-<uid>/` containing a synthetic SLURM job
preamble, the full pod manifest (as JSON), and lifecycle transition lines
(`== state: PENDING ==`, `== state: RUNNING ==`, `== state: COMPLETED ==`).
`/getLogs` serves this file, mimicking how the Slurm plugin reads container
output from a shared filesystem.

## Persistence

The pod store is persisted to `<DataRootFolder>/state.json` (written
atomically). Because `created_at` is persisted, the lifecycle resumes
correctly after a restart — a pod created before the restart continues
advancing based on real elapsed wall-clock time. Mount a volume at `/data`
(Docker) or set `DataRootFolder` to a shared path to retain state.

## Docker Deployment

Build the Docker image:

```bash
docker build -t interlink-echo-plugin -f docker/Dockerfile .
```

Run the container (mount a volume to persist state across restarts):

```bash
docker run -p 4000:4000 -v echo-data:/data interlink-echo-plugin
```

To use a custom config, mount it at `/etc/interlink/EchoConfig.yaml`:

```bash
docker run -p 4000:4000 -v echo-data:/data \
  -v ./EchoConfig.yaml:/etc/interlink/EchoConfig.yaml:ro \
  interlink-echo-plugin
```

## Integration with interLink

Configure your interLink deployment to point to this plugin:

```yaml
# In your interLink configuration
InterlinkURL: "http://localhost:3000"
SidecarURL: "http://localhost:4000"  # This plugin's address
```

## Development

This plugin simulates a workload backend in process memory. To turn it into a
real plugin, replace the `PodStore` in `interlink_echo_plugin/store.py` with
calls to an actual backend (Slurm, Docker, etc.):

1. **Submit real workloads** in `PodStore.create()` (e.g. `sbatch`, `docker run`)
2. **Query real job state** in `PodStore.status()` (e.g. `squeue`, `docker ps`)
3. **Retrieve real logs** in `PodStore.get_logs()` from your backend
4. **Add error handling** and validation
5. **Implement authentication** if required

## See Also

- [interLink Documentation](https://github.com/interTwin-eu/interLink)
- [interlink-plugin-sdk](../interlink-plugin-sdk/)
- [interlink-docker-plugin](../interlink-docker-plugin/) - Full Docker backend example
- [interlink-slurm-plugin](../interlink-slurm-plugin/) - Full Slurm backend example

## License

Same as the HPC-Pilot project.
