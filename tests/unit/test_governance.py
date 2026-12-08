"""Unit tests for AI Governance: datasets, DeepTrain capture, and model cards (TC-G01..G10)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from release_hub._io import ReleaseHubError, atomic_write_json
from release_hub.datasets import dataset_add, dataset_get, dataset_verify
from release_hub.models import model_add, model_capture, model_check


def _make_sample_dataset_folder(folder: Path, img_bytes: bytes = b"image-content-a") -> Path:
    (folder / "images").mkdir(parents=True, exist_ok=True)
    (folder / "labels").mkdir(parents=True, exist_ok=True)
    (folder / "images" / "img_001.jpg").write_bytes(img_bytes)
    gt_data = [
        {
            "filename": "img_001.jpg",
            "obj_array": [
                {"bbox": "10,20,50,60", "label": "box", "label_index": 1},
                {"bbox": "80,90,30,30", "label": "ball", "label_index": 2},
            ],
        }
    ]
    (folder / "labels" / "box-detect.gt").write_text(json.dumps(gt_data), encoding="utf-8")
    return folder


def test_dataset_versioning_tamper_overlap_and_pdpa_tc_g01_to_g04(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-G01..TC-G04: Immutable dataset versions, verify tamper, golden overlap, PDPA retention."""
    ds_store = tmp_path / "dataset-store"

    # Register golden set first
    golden_src = _make_sample_dataset_folder(
        tmp_path / "src_golden", img_bytes=b"golden-secret-img"
    )
    g_manifest = dataset_add(
        app_dir=sample_app_repo,
        source_dir=golden_src,
        dataset_store=ds_store,
        name="shapes-golden",
        purpose="golden",
    )
    assert g_manifest["version"] == "1"

    # TC-G03: Training dataset containing an image identical to golden set MUST be rejected!
    overlap_src = _make_sample_dataset_folder(
        tmp_path / "src_overlap", img_bytes=b"golden-secret-img"
    )
    with pytest.raises(ReleaseHubError, match="img_001.jpg"):
        dataset_add(
            app_dir=sample_app_repo,
            source_dir=overlap_src,
            dataset_store=ds_store,
            name="box-detect",
            purpose="train",
        )

    # TC-G04: contains_people=True without retention_until MUST be rejected!
    train_src1 = _make_sample_dataset_folder(tmp_path / "src_train1", img_bytes=b"unique-train-1")
    with pytest.raises(ReleaseHubError, match="retention-until"):
        dataset_add(
            app_dir=sample_app_repo,
            source_dir=train_src1,
            dataset_store=ds_store,
            name="box-detect",
            purpose="train",
            contains_people=True,
            retention_until=None,
        )

    # TC-G01: Register two distinct versions -> versions "1" and "2" created immutably
    m1 = dataset_add(
        app_dir=sample_app_repo,
        source_dir=train_src1,
        dataset_store=ds_store,
        name="box-detect",
        purpose="train",
    )
    train_src2 = _make_sample_dataset_folder(tmp_path / "src_train2", img_bytes=b"unique-train-2")
    m2 = dataset_add(
        app_dir=sample_app_repo,
        source_dir=train_src2,
        dataset_store=ds_store,
        name="box-detect",
        purpose="train",
    )
    assert m1["version"] == "1"
    assert m2["version"] == "2"

    fetched = dataset_get(
        dataset_store=ds_store, name="box-detect", version="1", out_dir=tmp_path / "fetched"
    )
    assert (fetched / "images" / "img_001.jpg").read_bytes() == b"unique-train-1"

    # TC-G02: Tamper image in dataset store -> dataset_verify fails naming modified file
    stored_img = ds_store / "box-detect" / "1" / "images" / "img_001.jpg"
    stored_img.write_bytes(b"corrupted-bytes")
    with pytest.raises(ReleaseHubError, match="img_001.jpg"):
        dataset_verify(app_dir=sample_app_repo, dataset_store=ds_store, name="box-detect")


def test_model_capture_and_governance_gates_tc_g05_to_g10(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-G05..TC-G10: DeepTrain capture, extra image rejection, card status/approver/per-class."""
    ds_store = tmp_path / "dataset-store"
    m_store = tmp_path / "model-store"

    golden_src = _make_sample_dataset_folder(tmp_path / "g_src", img_bytes=b"golden-1")
    dataset_add(
        app_dir=sample_app_repo,
        source_dir=golden_src,
        dataset_store=ds_store,
        name="shapes-golden",
        purpose="golden",
    )

    train_src = _make_sample_dataset_folder(tmp_path / "t_src", img_bytes=b"train-1")
    dataset_add(
        app_dir=sample_app_repo,
        source_dir=train_src,
        dataset_store=ds_store,
        name="box-detect",
        purpose="train",
    )

    # Simulate DeepTrain data_gen/ and export/ folders
    data_gen = tmp_path / "data_gen"
    (data_gen / "img").mkdir(parents=True)
    shutil.copy2(train_src / "images" / "img_001.jpg", data_gen / "img" / "img_001.jpg")
    (data_gen / "train.cfg").write_text("[net]\nwidth=416\nheight=416\n", encoding="utf-8")
    (data_gen / "obj.names").write_text("box\nball\n", encoding="utf-8")

    export_dir = m_store / "shapes-1"
    export_dir.mkdir(parents=True)
    (export_dir / "train.weights").write_bytes(b"darknet-weights")
    (export_dir / "test.cfg").write_text("[net]\nwidth=416\n", encoding="utf-8")
    (export_dir / "obj.names").write_text("box\nball\n", encoding="utf-8")

    # TC-G05: Capture draft model card
    card_path = model_capture(
        app_dir=sample_app_repo,
        data_gen_dir=data_gen,
        export_dir=export_dir,
        dataset_store=ds_store,
        name="shapes",
        version="1",
        dataset_name="box-detect",
        dataset_version="1",
        golden_name="shapes-golden",
        golden_version="1",
        trained_by="alice.trainer",
    )
    assert card_path.is_file()

    # TC-G06: Unregistered extra image added before training -> capture rejects!
    (data_gen / "img" / "rogue_untracked.jpg").write_bytes(b"untracked-photo")
    with pytest.raises(ReleaseHubError, match="rogue_untracked.jpg"):
        model_capture(
            app_dir=sample_app_repo,
            data_gen_dir=data_gen,
            export_dir=export_dir,
            dataset_store=ds_store,
            name="shapes",
            version="2",
            dataset_name="box-detect",
            dataset_version="1",
        )

    # Register shapes-1 in models/models.json
    model_add(app_dir=sample_app_repo, model_dir=export_dir, model_store=m_store)

    # TC-G07: Release references model whose status is still 'experimental' -> rejected!
    with pytest.raises(ReleaseHubError, match="experimental"):
        model_check(app_dir=sample_app_repo, model_store=m_store, dataset_store=ds_store)

    # TC-G10: Trainer == Approver -> rejected!
    card = json.loads(card_path.read_text(encoding="utf-8"))
    card["status"] = "approved"
    card["approved_by"] = "alice.trainer"
    card["approved_at"] = "2026-12-01"
    atomic_write_json(card_path, card)
    with pytest.raises(ReleaseHubError, match="FR-G8"):
        model_check(app_dir=sample_app_repo, model_store=m_store, dataset_store=ds_store)

    # TC-G09: Overall accuracy passes (0.96), but one class ('ball'=0.80) is below per_class_min!
    card["approved_by"] = "bob.approver"
    card["evaluation"]["result"] = {"accuracy": 0.96, "per_class": {"box": 1.0, "ball": 0.80}}
    card["evaluation"]["threshold"] = {"per_class_min": 0.95}
    atomic_write_json(card_path, card)
    with pytest.raises(ReleaseHubError, match="ball"):
        model_check(app_dir=sample_app_repo, model_store=m_store, dataset_store=ds_store)

    # TC-G08: Missing required field ('known_limitations') -> rejected naming field!
    broken_card = dict(card)
    broken_card.pop("known_limitations")
    atomic_write_json(card_path, broken_card)
    with pytest.raises(ReleaseHubError, match="known_limitations"):
        model_check(app_dir=sample_app_repo, model_store=m_store, dataset_store=ds_store)

    # Fix per_class and restore full valid approved card -> passes!
    card["evaluation"]["result"] = {"accuracy": 0.98, "per_class": {"box": 0.99, "ball": 0.97}}
    atomic_write_json(card_path, card)
    checked = model_check(app_dir=sample_app_repo, model_store=m_store, dataset_store=ds_store)
    assert checked == ["shapes-1.json"]
