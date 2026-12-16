"""Queue a batch of text-to-image jobs on a running ComfyUI server.

Each row in the jobs CSV (columns: sku, prompt, seed) becomes one prompt
submitted to the ComfyUI HTTP API. Nothing is uploaded anywhere else.

Example:
    python batch_client.py --jobs jobs.csv \
        --template workflows/product_photo_txt2img.api.json \
        --checkpoint sd_xl_base_1.0.safetensors --server http://127.0.0.1:8188
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROMPT_NODE = "6"
SEED_NODE = "3"
SAVE_NODE = "9"
CHECKPOINT_NODE = "4"


@dataclass(frozen=True)
class Job:
    sku: str
    prompt: str
    seed: int


def load_jobs(path: Path) -> list[Job]:
    """Read jobs from CSV. Rows without a SKU or prompt are rejected."""
    jobs: list[Job] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row_number, row in enumerate(csv.DictReader(handle), start=2):
            sku = (row.get("sku") or "").strip()
            prompt = (row.get("prompt") or "").strip()
            if not sku or not prompt:
                raise ValueError(f"row {row_number}: sku and prompt are required")
            seed = int(row.get("seed") or 0)
            jobs.append(Job(sku=sku, prompt=prompt, seed=seed))
    return jobs


def build_workflow(template: dict[str, Any], job: Job, checkpoint: str | None = None) -> dict[str, Any]:
    """Return a copy of the template with this job's values set. The template is not changed."""
    workflow = copy.deepcopy(template)
    workflow[PROMPT_NODE]["inputs"]["text"] = job.prompt
    workflow[SEED_NODE]["inputs"]["seed"] = job.seed
    workflow[SAVE_NODE]["inputs"]["filename_prefix"] = f"product_{job.sku}"
    if checkpoint:
        workflow[CHECKPOINT_NODE]["inputs"]["ckpt_name"] = checkpoint
    check_links(workflow)
    return workflow


def check_links(workflow: dict[str, Any]) -> None:
    """Every link [node_id, output_index] must point to a node that exists."""
    for node_id, node in workflow.items():
        for name, value in node["inputs"].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                source = value[0]
                if source not in workflow:
                    raise ValueError(f"node {node_id} input {name} links to missing node {source}")


def make_payload(workflow: dict[str, Any], client_id: str) -> bytes:
    return json.dumps({"prompt": workflow, "client_id": client_id}).encode("utf-8")


def submit(server: str, workflow: dict[str, Any], client_id: str, timeout: float = 30.0) -> str:
    """POST the workflow to /prompt and return the prompt id the server assigns."""
    request = urllib.request.Request(
        f"{server.rstrip('/')}/prompt",
        data=make_payload(workflow, client_id),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    return body["prompt_id"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Queue product image jobs on ComfyUI.")
    parser.add_argument("--jobs", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--dry-run", action="store_true", help="Validate jobs and print the first workflow")
    args = parser.parse_args()

    template = json.loads(args.template.read_text(encoding="utf-8"))
    jobs = load_jobs(args.jobs)
    client_id = str(uuid.uuid4())

    if args.dry_run:
        print(json.dumps(build_workflow(template, jobs[0], args.checkpoint), indent=2))
        print(f"{len(jobs)} jobs valid")
        return 0

    for job in jobs:
        prompt_id = submit(args.server, build_workflow(template, job, args.checkpoint), client_id)
        print(f"{job.sku}: queued as {prompt_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
