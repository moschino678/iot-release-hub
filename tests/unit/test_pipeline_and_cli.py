"""Unit tests for `rhub` CLI, flow checks, golden eval, bundle build, store, and signing."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path

import pytest

from release_hub._io import ReleaseHubError, atomic_write_json, sha256_file
from release_hub.bundle import build_bundle
from release_hub.cli import run_cli
from release_hub.flowcheck import check_flows
from release_hub.golden import GoldenConnectionError, evaluate_golden_set
from release_hub.models import model_add
from release_hub.schema import validate_data
from release_hub.signing import generate_keypair, sign_artifact, verify_artifact
from release_hub.store import publish_bundle, publish_channel
from tests.conftest import bump_app_version, git_commit_all


def test_flow_check_rejects_inline_code_tc_p01(sample_app_repo: Path) -> None:
    """TC-P01: flow check rejects non-shim code in Python+ box and names file + box id."""
    flow_file = sample_app_repo / "flows" / "main.npj"
    doc = json.loads(flow_file.read_text(encoding="utf-8"))
    scene_graph = json.loads(doc["scene_array"][0]["data"])
    scene_graph["nodes"][0]["model"]["data"]["code"] = "def custom_logic():\n    return 42\n"
    doc["scene_array"][0]["data"] = json.dumps(scene_graph)
    flow_file.write_text(json.dumps(doc), encoding="utf-8")

    with pytest.raises(ReleaseHubError) as exc_info:
        check_flows(sample_app_repo / "flows")
    msg = str(exc_info.value)
    assert "main.npj" in msg
    assert "{9127deef-7a8d-479d-9da6-6ce5587429c8}" in msg
    assert run_cli(["flow", "check", str(sample_app_repo / "flows")]) == 1


def test_flow_check_rejects_desktop_path_and_autostart_off_tc_p02(sample_app_repo: Path) -> None:
    """TC-P02: flow check rejects Desktop config_path and auto_start=false."""
    flow_file = sample_app_repo / "flows" / "main.npj"
    doc = json.loads(flow_file.read_text(encoding="utf-8"))
    scene_graph = json.loads(doc["scene_array"][0]["data"])
    scene_graph["nodes"][0]["model"]["data"]["auto_start"] = False
    scene_graph["nodes"].append(
        {
            "id": "deep-1",
            "model": {
                "name": "DeepDetect",
                "data": {"map_det_cfgs": [{"config_path": "C:/Users/dev/Desktop/my_model"}]},
            },
        }
    )
    doc["scene_array"][0]["data"] = json.dumps(scene_graph)
    flow_file.write_text(json.dumps(doc), encoding="utf-8")

    with pytest.raises(ReleaseHubError) as exc_info:
        check_flows(sample_app_repo / "flows")
    msg = str(exc_info.value)
    assert "auto_start" in msg
    assert "deep-1" in msg


def test_golden_eval_pass_fail_and_unreachable_tc_p04_p05_p06(tmp_path: Path) -> None:
    """TC-P04, TC-P05, TC-P06: Golden eval passes, rejects mismatch (exit 1), exit 3 offline."""
    golden_dir = tmp_path / "golden_shapes"
    golden_dir.mkdir()
    (golden_dir / "img1.jpg").write_bytes(b"fake-jpg-1")
    (golden_dir / "img2.jpg").write_bytes(b"fake-jpg-2")
    atomic_write_json(
        golden_dir / "expected.json",
        [
            {"file": "img1.jpg", "counts": {"box": 2}},
            {"file": "img2.jpg", "counts": {"ball": 1}},
        ],
    )

    out_json = tmp_path / "golden-result.json"
    # Note: class with count 0 is omitted by CiRA CORE (poc-findings Section 7)
    responses = {
        "img1.jpg": {"box": 2},
        "img2.jpg": {"ball": 1},
    }
    res = evaluate_golden_set(
        set_dir=golden_dir,
        predictor=lambda p: responses[p.name],
        min_accuracy=1.0,
        out_file=out_json,
    )
    assert res["accuracy"] == 1.0
    assert res["per_class"] == {"ball": 1.0, "box": 1.0}
    assert out_json.is_file()

    # TC-P05: Mismatch on img2.jpg raises ReleaseHubError naming img2.jpg
    bad_responses = {"img1.jpg": {"box": 2}, "img2.jpg": {"ball": 0}}
    with pytest.raises(ReleaseHubError) as exc_info:
        evaluate_golden_set(
            set_dir=golden_dir,
            predictor=lambda p: bad_responses[p.name],
            min_accuracy=1.0,
        )
    assert "img2.jpg" in str(exc_info.value)

    # TC-P06: Unreachable flow endpoint -> exit code 3 in CLI
    with pytest.raises(GoldenConnectionError):
        evaluate_golden_set(
            set_dir=golden_dir,
            flow_endpoint="http://127.0.0.1:59999/unreachable",
        )
    rc = run_cli(
        [
            "golden",
            "eval",
            "--set",
            str(golden_dir),
            "--flow-endpoint",
            "http://127.0.0.1:59999/unreachable",
        ]
    )
    assert rc == 3


def test_bundle_manifest_dirty_tree_tampered_model_and_determinism_tc_p07_to_p10(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-P07..TC-P10: Manifest schema, reject dirty git, reject tampered model, deterministic."""
    model_store = tmp_path / "model-store"
    m_folder = model_store / "shapes-1"
    m_folder.mkdir(parents=True)
    (m_folder / "train.weights").write_bytes(b"weights-binary-v1")
    (m_folder / "test.cfg").write_text("[net]\nwidth=416\n", encoding="utf-8")
    (m_folder / "obj.names").write_text("box\nball\n", encoding="utf-8")

    model_add(app_dir=sample_app_repo, model_dir=m_folder, model_store=model_store)

    # TC-P08: Uncommitted models.json makes git tree dirty -> build must fail!
    with pytest.raises(ReleaseHubError, match="dirty git working tree"):
        build_bundle(
            app_dir=sample_app_repo,
            out_dir=tmp_path / "out1",
            model_store=model_store,
        )

    git_commit_all(sample_app_repo, "Register model shapes-1")

    # TC-P07 & TC-P10: Build twice from identical commit -> byte-for-byte identical SHA-256!
    b1 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "out1", model_store=model_store)
    b2 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "out2", model_store=model_store)
    assert sha256_file(b1) == sha256_file(b2)

    with tarfile.open(b1, "r:gz") as tf:
        m_member = next(m for m in tf.getmembers() if m.name.endswith("/manifest.json"))
        manifest_doc = json.loads(tf.extractfile(m_member).read().decode("utf-8"))  # type: ignore[union-attr]
    validate_data(manifest_doc, "manifest")
    assert manifest_doc["git_dirty"] is False
    assert manifest_doc["cira_core_builds"] == ["1.9.4@260516"]

    # TC-P09: Modify model weights in model_store -> build fails naming model
    (m_folder / "train.weights").write_bytes(b"tampered-weights")
    with pytest.raises(ReleaseHubError, match="shapes-1"):
        build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "out3", model_store=model_store)


def test_store_publish_immutability_channels_and_rollback_tc_p11_to_p17(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-P11..TC-P17: Store prevents overwrites, validates channel hashes, enforces --rollback."""
    store_dir = tmp_path / "store"
    b_010 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist1")
    publish_bundle(bundle_path=b_010, store_dir=store_dir)

    # TC-P11: Cannot overwrite existing version 0.1.0
    with pytest.raises(ReleaseHubError, match="already exists"):
        publish_bundle(bundle_path=b_010, store_dir=store_dir)

    # TC-P12 & TC-P16: Cannot publish channel to nonexistent version
    with pytest.raises(ReleaseHubError, match="bundle not found"):
        publish_channel(
            store_dir=store_dir, app_name="box-inspect", channel="staging", version="9.9.9"
        )

    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="staging",
        version="0.1.0",
        published_by="ci-bot",
    )
    # TC-P13: pilot & production remain untouched until explicitly approved & published
    assert not (store_dir / "apps" / "box-inspect" / "channels" / "pilot.json").exists()

    # Release 0.2.0 and promote pilot (TC-P14)
    bump_app_version(sample_app_repo, "box-inspect", "0.2.0")
    b_020 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist2")
    publish_bundle(bundle_path=b_020, store_dir=store_dir)
    pilot_file = publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="pilot",
        version="0.2.0",
        published_by="somchai.approver",
        pipeline_run="https://dev.azure.com/org/proj/_build/results?buildId=99",
    )
    pilot_doc = json.loads(pilot_file.read_text(encoding="utf-8"))
    assert pilot_doc["published_by"] == "somchai.approver"
    assert pilot_doc["rollback"] is False
    hist_files = list(
        (store_dir / "apps" / "box-inspect" / "channels" / "history" / "pilot").glob("*.json")
    )
    assert len(hist_files) == 1

    # TC-P17: Publishing older version 0.1.0 without --rollback must be rejected!
    with pytest.raises(ReleaseHubError, match="--rollback"):
        publish_channel(
            store_dir=store_dir,
            app_name="box-inspect",
            channel="pilot",
            version="0.1.0",
        )

    # TC-P15: Publishing older version 0.1.0 WITH rollback=True succeeds and marks rollback=true
    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="pilot",
        version="0.1.0",
        published_by="somchai.approver",
        rollback=True,
    )
    rolled_doc = json.loads(pilot_file.read_text(encoding="utf-8"))
    assert rolled_doc["version"] == "0.1.0"
    assert rolled_doc["previous"] == "0.2.0"
    assert rolled_doc["rollback"] is True

    # TC-P12 (corrupted bundle in store): tamper 1 byte of 0.2.0 in store -> publish-channel fails
    stored_020 = store_dir / "apps" / "box-inspect" / "bundles" / "box-inspect-0.2.0.tar.gz"
    raw = bytearray(stored_020.read_bytes())
    raw[-1] ^= 0xFF
    stored_020.write_bytes(bytes(raw))
    with pytest.raises(ReleaseHubError, match="corrupted"):
        publish_channel(
            store_dir=store_dir,
            app_name="box-inspect",
            channel="production",
            version="0.2.0",
        )


def test_ed25519_signing_and_tamper_detection_tc_p18(sample_app_repo: Path, tmp_path: Path) -> None:
    """TC-P18: Ed25519 signature verification catches 1-byte bundle or channel tampering."""
    priv_hex, pub_hex = generate_keypair()
    trusted = {"primary": pub_hex}

    bundle = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist")
    sign_artifact(bundle, priv_hex, key_id="primary")
    assert verify_artifact(bundle, trusted) is True

    # Tamper 1 byte of bundle
    tampered = bytearray(bundle.read_bytes())
    tampered[10] ^= 0x01
    bundle.write_bytes(bytes(tampered))
    assert verify_artifact(bundle, trusted) is False

    # Channel JSON signing & tampering
    ch_path = tmp_path / "pilot.json"
    atomic_write_json(
        ch_path,
        {
            "schema": 1,
            "app": "box-inspect",
            "channel": "pilot",
            "version": "0.1.0",
            "bundle": "bundles/box-inspect-0.1.0.tar.gz",
            "sha256": "a" * 64,
            "previous": None,
            "published_at": "2026-12-01T00:00:00Z",
            "published_by": "approver",
            "rollback": False,
        },
    )
    sign_artifact(ch_path, priv_hex, key_id="primary")
    assert verify_artifact(ch_path, trusted) is True

    doc = json.loads(ch_path.read_text(encoding="utf-8"))
    doc["notes"] = "injected attacker note"
    atomic_write_json(ch_path, doc)
    assert verify_artifact(ch_path, trusted) is False
