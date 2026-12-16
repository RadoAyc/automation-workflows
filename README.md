# Automation workflows: n8n and ComfyUI

Practical automation examples for business operations. The n8n workflows show webhook intake, input validation, human review routing and scheduled digests. The ComfyUI client shows how to run a generative image pipeline from a batch file through its HTTP API.

All workflows are built for review and adaptation. Endpoints and secrets are read from environment variables, and no credential is stored in a file.

## n8n workflows

| Workflow | Trigger | What it does | Patterns shown |
|---|---|---|---|
| [`lead-intake-validation.json`](n8n/lead-intake-validation.json) | Webhook `POST /lead-intake` | Checks an API key, validates and normalises a lead (email, name, message, language), creates a CRM record, notifies a team channel, and returns 201 or 400 | Authentication on webhooks, input validation, branching, error responses |
| [`invoice-arithmetic-check.json`](n8n/invoice-arithmetic-check.json) | Webhook `POST /invoice-check` | Checks that each line's quantity times unit price equals its line total, and that the lines add up to the invoice total, using integer cents. Failing invoices go to a review queue; passing invoices are posted to an ERP | Deterministic checks before automation, human-in-the-loop review, integer money arithmetic |
| [`scheduled-news-digest.json`](n8n/scheduled-news-digest.json) | Daily at 08:00 | Reads an RSS feed, keeps the last 24 hours, removes duplicates, caps the list, asks an LLM gateway for a three-bullet summary that uses only the headlines, and sends it to a team channel | Scheduling, feed ingestion, deduplication, LLM call with grounding instruction |

### Environment variables

| Variable | Used by | Purpose |
|---|---|---|
| `INTAKE_API_KEY` | Lead intake | Shared key the website sends in the `x-api-key` header |
| `CRM_API_URL` | Lead intake | CRM endpoint that receives the lead |
| `NOTIFY_WEBHOOK_URL` | Lead intake, digest | Team channel incoming webhook |
| `REVIEW_QUEUE_URL` | Invoice check | Queue for invoices that need a person to review |
| `ERP_API_URL` | Invoice check | Endpoint that receives invoices that pass |
| `NEWS_FEED_URL` | Digest | RSS feed to read |
| `LLM_ENDPOINT`, `LLM_MODEL` | Digest | Model gateway endpoint and model name |

Set these in n8n's environment (for example in the Docker `environment` section). Enable environment access in Code nodes if your n8n version restricts it.

### Import

1. In n8n, open **Workflows**, then **Import from file**, and choose a JSON file.
2. Set the environment variables above.
3. Activate the workflow. Use the production webhook URL in the calling system.

## ComfyUI batch client

[`comfyui/batch_client.py`](comfyui/batch_client.py) reads a CSV of product prompts and queues one generation per row on a ComfyUI server through its `/prompt` API.

- The template [`workflows/product_photo_txt2img.api.json`](comfyui/workflows/product_photo_txt2img.api.json) is in ComfyUI's API format: checkpoint loader, prompt encoders, latent image, sampler, VAE decode and save.
- Each job sets the prompt, the seed and the output prefix. The template itself is never modified.
- Links between nodes are checked before submission, so a broken graph fails locally, not on the server.

```bash
# Check the jobs and print the first workflow, without contacting a server
python comfyui/batch_client.py --jobs comfyui/jobs_sample.csv \
  --template comfyui/workflows/product_photo_txt2img.api.json --dry-run

# Queue the jobs on a running ComfyUI server
python comfyui/batch_client.py --jobs comfyui/jobs_sample.csv \
  --template comfyui/workflows/product_photo_txt2img.api.json \
  --checkpoint YOUR_INSTALLED_MODEL.safetensors --server http://127.0.0.1:8188
```

Install a checkpoint in ComfyUI first. Its file name is the value for `--checkpoint`.

## Tests

```bash
node --test tests/                  # runs the JavaScript inside each n8n Code node
python -m pytest -q tests/          # checks workflow structure, endpoints and the ComfyUI client
```

The Node tests run each Code node against sample inputs, including invalid cases. The Python tests check that every connection points to a real node, that every outbound URL comes from an environment variable, and that the ComfyUI graph is valid.

## Security notes

- Webhooks used by a website need an API key, and the key lives in an environment variable.
- Personal data in leads is passed only to the CRM and the team channel. Set retention rules in the CRM.
- The digest asks the model to use only the headlines it is given. Its output is a notification, not a published statement.
- Invoices that fail the arithmetic check are never posted automatically.

## Structure

```
n8n/          three importable workflows
comfyui/      API-format workflow, batch client, sample jobs
tests/        Node tests for Code nodes, Python tests for structure and the client
```
