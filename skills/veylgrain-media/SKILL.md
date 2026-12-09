---
name: veylgrain-media
description: Use Veylgrain to price and generate images or videos, submit user-selected reference media, resume existing tasks and save finished assets.
---

# Veylgrain media

Run the bundled `scripts/veylgrain.py` with Python 3.10 or later. Resolve the script relative to this skill and resolve media paths against the user's workspace. It uses the standard library. All commands print JSON. Set `VEYLGRAIN_URL` to the user's Veylgrain HTTPS origin. For private requests, read `VEYLGRAIN_KEY` from the process environment or the host's secret store. A local development service may use HTTP on localhost.

## Choose settings and agree on spend

1. Use `discover --type image` or `discover --type video --query seedance`. Each model lists its available operations. For example, inspect `spec ltx-2.5-fast --operation audio-to-video --schema` for the audio-driven input contract. Pass the same model and `--operation` to `quote` and `run`. Omitting the operation selects the model's default. For operations with `acceptsPrompt: false`, omit `--prompt`.
2. Use `quote MODEL --parameters '{"aspect_ratio":"16:9"}'`. Choose valid values from the selected model. The response gives `credits_per_job`, `credits`, and `usd`. A quote with `--quantity N` prices N jobs. Each run submits one.
3. Use the user's approved model, prompt and spending limit. When a cap covers several jobs, track the remaining authorized total as each one is accepted. Stop before exceeding it. If spending authorization is missing, present the quote.

## Submit or continue

- For reference media, upload just the files the user selected with `upload /absolute/path/to/reference.png`. Reuse the returned `file_…` ID in the appropriate model field, for example `{"image_urls":["file_…"]}`. Supported fields can also use a previous result's owned `ast_…` ID. Preserve the order requested by the model. Uploads can be used for 30 days. Task content is available for 30 days after completion. Later ID lookups return a receipt marked content_expired.
- For a new job, generate one UUID and retain it with the exact request. Run `run MODEL --prompt "…" --parameters '{…}' --max-credits LIMIT --request-id UUID`. The service checks the per-job credit ceiling before accepting the task. Use the same account to upload references, submit jobs and retrieve private results.
- An account has 8 in-flight generation slots by default across the browser and its API keys. Queued, submitting and processing jobs use these slots. If the account is full, a new submission returns HTTP 429 `queue_full` without reserving credits. With account capacity left, jobs are accepted and wait in submission order when the default 20 global execution slots are occupied. Check `GET /v1/queue` for the account’s effective limit and counts.
- If submission is interrupted before a job ID arrives, retry with the original UUID and payload. For `queue_full` or a rate limit, observe the HTTP Retry-After delay. Once you have a `gen_…` ID, use `resume gen_… --wait 120`. The wait limits local polling only. While the status is `queued` or `processing`, keep checking the same ID, including after an interruption.
- The service sets `deadline_at` on acceptance. Queueing, safety checks, generation and delivery share a 10-minute window for images or 15 minutes for video and video tools. Read the server’s final status even if your local clock has passed that time. For `failed`, report the supplied explanation and `refunded_credits`. Failures and expired tasks automatically return reserved credits.
- On `succeeded`, read `assets` and save the selected result with `download ast_… /path/to/new-file.png`. Choose an extension from the asset's `content_type`. The authenticated download streams to a new file in an existing directory and preserves existing files. Return its local path. Results expire 30 days after completion.

Use `python scripts/veylgrain.py COMMAND --help` for individual command options. The same service exposes `/docs/agents`, `/docs/mcp`, `/openapi.json` and `/llms.txt` at the configured origin.
