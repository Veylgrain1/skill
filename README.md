# Veylgrain Agent Skill and Python CLI

Install a media workflow for an Agent Skills client, or run the bundled Python CLI directly. It discovers models, checks schemas, quotes image and video requests, submits an authorized job, resumes by task ID and downloads owned results. The CLI uses the Python 3.10+ standard library.

[Agent docs](https://veylgrain.com/docs/agents) · [中文文档](https://veylgrain.com/zh/docs/agents) · [API keys](https://veylgrain.com/console/api-keys) · [Public skill package](https://veylgrain.com/info/veylgrain-media.tgz)

## Install the skill

With a compatible Skills CLI:

```sh
npx skills add Veylgrain1/skill --skill veylgrain-media
```

You can also place the [`skills/veylgrain-media`](skills/veylgrain-media) directory in the skill directory configured by your client. Keep `SKILL.md` and `scripts/` together. The [website discovery manifest](https://veylgrain.com/.well-known/agent-skills/index.json) publishes the download and its SHA-256 digest.

## Use the CLI

```sh
git clone https://github.com/Veylgrain1/skill.git
cd skill/skills/veylgrain-media
export VEYLGRAIN_URL=https://veylgrain.com
python scripts/veylgrain.py discover --type image
python scripts/veylgrain.py spec openai-gpt-image-2 --operation t2i --schema
python scripts/veylgrain.py quote openai-gpt-image-2 --operation t2i --parameters '{"size":"1K","aspect_ratio":"3:4","quality":"low"}'
```

In PowerShell, set the origin with `$env:VEYLGRAIN_URL = 'https://veylgrain.com'`. Public discovery and quotes for public inputs work without a key. Provide `VEYLGRAIN_KEY` to the process through your environment or secret manager for private actions.

| Command | What it does |
| --- | --- |
| `discover`, `spec`, `quote` | Find available models, inspect an operation and estimate the cost. |
| `upload FILE` | Upload a user-selected reference and receive a reusable private file ID. |
| `run MODEL --max-credits LIMIT --request-id UUID` | Submit one approved job. Use the same request ID and settings for a retry. Add `--prompt` for models that require it. |
| `resume JOB_ID --wait 120` | Poll an existing task without a new reservation. |
| `download ASSET_ID FILE` | Save a finished result to a new file in an existing directory. |

`--wait` controls how long the CLI polls. A `queued` or `processing` response means the server is still working. Run `resume` with the same job ID until it returns `succeeded` or `failed`. The task’s `deadline_at` includes queueing, safety checks and delivery. From acceptance, images have 10 minutes and videos, including video tools, have 15 minutes. Failed and timed-out tasks automatically return reserved credits.

Run `python scripts/veylgrain.py COMMAND --help` for flags. For agent use, approve the task settings and budget before submission.

[Hosted and local MCP](https://github.com/Veylgrain1/mcp) · [REST API and JS/TS SDK](https://github.com/Veylgrain1/api) · [Support](https://veylgrain.com/support)
