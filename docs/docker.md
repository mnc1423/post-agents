# Docker

[Back to the README](../README.md)

<!-- The diagram shows the dashboard and optimizer. It leaves out Memory lab and the optional standalone build. -->

```mermaid
flowchart TD
    browser["Browser"] <-->|"127.0.0.1:8766"| dashboard
    subgraph network["Docker Compose network"]
        dashboard["Post Agents · dashboard<br/>Generation and post-review"]
        optimizer["Token Optimizer · optimizer<br/>Context selection and memory"]
        dashboard -->|"POST /optimize · port 8767 (internal only)"| optimizer
        optimizer -->|"Optimized prompt and token estimates"| dashboard
    end
    dashboard <-->|"Prompt and draft"| model["LLM provider<br/>Local compatible server or remote API"]
    dashboard <-->|"/data"| loadout[("loadout volume")]
```

From the project directory, use the supplied .env or copy .env.example to .env if missing. Docker Compose reads it automatically. Keep the file private.

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f dashboard optimizer
```

Compose starts three services. `dashboard` handles generation and post-review, owns the loadout volume and receives model credentials. `optimizer` runs context selection and conversation memory without credentials or a volume. Its port 8767 is not published to the host. When optimization is enabled, the dashboard sends the prompt, context, history, system instructions and optimizer options to `POST /optimize` over the Compose network. If the service goes down, enabled requests fail before generation; turn optimization off to bypass it. Native Python uses the in-process optimizer unless `OPTIMIZER_URL` is set.

Open [the container dashboard](http://127.0.0.1:8766). Docker Desktop on Windows with WSL can use `docker.exe compose` for the same commands. The container does not install model weights or require GPU passthrough.

| Variable | Purpose |
|---|---|
| DASHBOARD_PORT | Port on localhost and in the container. Defaults to 8766 so native Python can use 8765. |
| LLM_PROVIDER | Initial selection of local, huggingface, api, gemini or claude |
| LLM_MODEL | Initial model ID. Use a model available from the selected provider. |
| LOCAL_BASE_URL | HTTP base URL for a local compatible server, including /v1 |
| HF_BASE_URL | Hugging Face router base URL, including /v1 |
| HF_TOKEN | Hugging Face access token for the configured router |
| API_BASE_URL | HTTPS base URL for the cloud provider, including /v1 |
| API_KEY | Optional server key for the configured API base only. A manually entered key takes precedence. |
| GEMINI_BASE_URL | Gemini API root including /v1beta |
| GEMINI_API_KEY | Google Gemini key for the configured Gemini endpoint |
| CLAUDE_BASE_URL | Anthropic API root including /v1 |
| ANTHROPIC_API_KEY | Claude key for the configured Anthropic endpoint |

Apply .env edits with `docker compose up -d`. Run `docker compose down` to stop and remove both containers while keeping the loadout volume. The first start copies settings, agent JSON, draft and evidence into that volume. Container edits are independent from the native dashboard. Rebuilding leaves existing volume settings intact. Back up the volume before replacing it.

Keep private drafts and evidence out of the build directory. Docker copies draft.txt, evidence.json and agent configurations into the image. The API key in .env stays out of the image and dashboard state. Anyone with Docker administration access can inspect environment variables. Keep the dashboard bound to localhost on a trusted computer. On native Linux configure a host address reachable from the container or use a model service on the same Docker network.

## Memory lab

`docker compose up -d --build` also starts Memory lab at http://127.0.0.1:8768. To start only Memory lab,
add `memory-lab` to the end of the command. Stop a copy running outside Docker first, because both use port 8768.

The container has no models or GPU support. Run any OpenAI-compatible server, such as llama.cpp or vLLM,
on this computer or another one, and set its address in `.env`:

```sh
LOCAL_BASE_URL=http://192.168.0.20:1234/v1
```

The default, `http://host.docker.internal:1234/v1`, is port 1234 on the computer running Docker.

- The model server must accept connections from outside itself, for example `llama-server --host 0.0.0.0`.
  On Linux this applies even when it runs on the same computer.
- A llama.cpp server started by Memory lab or `start-qwen9b.sh` only answers requests from its own computer. Start one yourself for Docker.
- Requests go over plain HTTP without a key. Keep the server on a trusted network or a VPN.
- Load and switch models on that server. **Load model** and **Find sweet spot** on the page only work when
  Memory lab runs outside Docker. To search with a remote server, run
  `LOCAL_BASE_URL=http://192.168.0.20:1234/v1 python3 sweetspot.py --data memory_benchmark --running`.
  That uses the server's first model for both answers and grading.

## Context Optimizer only

Start just the optimizer in its own Compose project. It listens on localhost and
shares the optimizer build and health check from `compose.yaml`.

```sh
docker compose -f compose.optimizer.yaml up -d --build --wait
curl -fsS http://127.0.0.1:8767/health
```

To use it from a native dashboard, run `export OPTIMIZER_URL=http://127.0.0.1:8767`
before starting `python3 dashboard.py` or `python3 memory_dashboard.py` in that shell.
If port 8767 is busy, set `OPTIMIZER_PORT` before starting Compose and use that
port in both URLs. Without `OPTIMIZER_URL`, native dashboards optimize locally.

Stop only this project with `docker compose -f compose.optimizer.yaml down`.

## Standalone Docker

```sh
docker build --target standalone -t post-agents:standalone .
docker run --rm --env-file .env -p 127.0.0.1:8766:8766 -v post-agents-data:/data post-agents:standalone
```

This optional single-container build runs optimization in process and uses a separate named volume. Match both port numbers to DASHBOARD_PORT if changed. Stop Compose first if using the same port.
