import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "comfyui"))

import batch_client as bc  # noqa: E402

N8N_DIR = ROOT / "n8n"
TEMPLATE = ROOT / "comfyui" / "workflows" / "product_photo_txt2img.api.json"


def _n8n_files():
    return sorted(N8N_DIR.glob("*.json"))


@pytest.mark.parametrize("path", _n8n_files(), ids=lambda p: p.name)
def test_n8n_connections_point_to_existing_nodes(path):
    wf = json.loads(path.read_text(encoding="utf-8"))
    names = {n["name"] for n in wf["nodes"]}
    assert len(names) == len(wf["nodes"]), "node names must be unique"
    for source, outputs in wf["connections"].items():
        assert source in names, f"connection from missing node {source}"
        for branch in outputs["main"]:
            for target in branch:
                assert target["node"] in names, f"connection to missing node {target['node']}"


@pytest.mark.parametrize("path", _n8n_files(), ids=lambda p: p.name)
def test_n8n_nodes_have_types_and_ids(path):
    wf = json.loads(path.read_text(encoding="utf-8"))
    ids = [n["id"] for n in wf["nodes"]]
    assert len(set(ids)) == len(ids)
    for node in wf["nodes"]:
        assert node["type"].startswith("n8n-nodes-base.")
        assert isinstance(node["position"], list) and len(node["position"]) == 2


@pytest.mark.parametrize("path", _n8n_files(), ids=lambda p: p.name)
def test_n8n_endpoints_come_from_environment(path):
    """Every outbound URL is read from $env, so no endpoint is committed."""
    wf = json.loads(path.read_text(encoding="utf-8"))
    for node in wf["nodes"]:
        if node["type"] == "n8n-nodes-base.httpRequest":
            assert node["parameters"]["url"].startswith("={{ $env."), node["name"]


def test_template_is_valid_api_workflow():
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    bc.check_links(template)
    assert {n["class_type"] for n in template.values()} >= {
        "KSampler", "CheckpointLoaderSimple", "CLIPTextEncode", "VAEDecode", "SaveImage",
    }


def test_build_workflow_sets_job_values_without_changing_template():
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    before = copy.deepcopy(template)
    job = bc.Job(sku="SKU-9", prompt="studio photo of a lemon", seed=7)
    wf = bc.build_workflow(template, job, checkpoint="model.safetensors")
    assert wf["6"]["inputs"]["text"] == "studio photo of a lemon"
    assert wf["3"]["inputs"]["seed"] == 7
    assert wf["9"]["inputs"]["filename_prefix"] == "product_SKU-9"
    assert wf["4"]["inputs"]["ckpt_name"] == "model.safetensors"
    assert template == before


def test_check_links_rejects_missing_node():
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    template["8"]["inputs"]["samples"] = ["99", 0]
    with pytest.raises(ValueError, match="missing node 99"):
        bc.check_links(template)


def test_load_jobs_reads_sample_and_rejects_blank_prompt(tmp_path):
    jobs = bc.load_jobs(ROOT / "comfyui" / "jobs_sample.csv")
    assert [j.sku for j in jobs] == ["SKU-1001", "SKU-1002", "SKU-1003"]
    assert jobs[0].seed == 101

    bad = tmp_path / "bad.csv"
    bad.write_text("sku,prompt,seed\nSKU-1,,5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2"):
        bc.load_jobs(bad)


def test_payload_has_prompt_and_client_id():
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    wf = bc.build_workflow(template, bc.Job("SKU-1", "a bottle", 1))
    payload = json.loads(bc.make_payload(wf, "client-123"))
    assert payload["client_id"] == "client-123"
    assert payload["prompt"]["6"]["inputs"]["text"] == "a bottle"
