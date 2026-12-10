"""Verify local FIA PDFs against reviewed source pins before indexing."""

from __future__ import annotations

import hashlib
import json

import pytest
import qdrant_client

from scripts import build_rag_index
from scripts.build_rag_index import PDFDocument
from src.rag.index_manifest import ManifestDocument, build_manifest, read_manifest, write_manifest


@pytest.mark.parametrize("host", [".fia.com", "fia.com.attacker.example", "attacker-fia.com"])
@pytest.mark.unit
def test_source_pin_rejects_hostnames_outside_fia(tmp_path, monkeypatch, host):
    pin_path = tmp_path / "data" / "rag" / "fia_known_urls.json"
    pin_path.parent.mkdir(parents=True)
    pin_path.write_text(
        json.dumps(
            [
                {
                    "url": f"https://{host}/2026.pdf",
                    "doc_type": "sporting_regs",
                    "year": 2026,
                    "sha256": "0" * 64,
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_rag_index.CFG, "_repo_root", tmp_path)

    with pytest.raises(RuntimeError, match="not an official HTTPS URL"):
        build_rag_index._validate_trusted_sources([])


@pytest.mark.parametrize("year", [2026.99, True, "2026"])
@pytest.mark.unit
def test_source_pin_requires_an_integer_season(tmp_path, monkeypatch, year):
    pin_path = tmp_path / "data" / "rag" / "fia_known_urls.json"
    pin_path.parent.mkdir(parents=True)
    pin_path.write_text(
        json.dumps(
            [
                {
                    "url": "https://www.fia.com/2026.pdf",
                    "doc_type": "sporting_regs",
                    "year": year,
                    "sha256": "0" * 64,
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_rag_index.CFG, "_repo_root", tmp_path)

    with pytest.raises(RuntimeError, match="season must be an integer"):
        build_rag_index._validate_trusted_sources([])


@pytest.mark.unit
def test_unpinned_local_pdf_is_rejected_before_qdrant_is_opened(tmp_path, monkeypatch):
    docs_dir = tmp_path / "documents"
    docs_dir.mkdir()
    pdf_path = docs_dir / "sporting_regs_2026.pdf"
    pdf_path.write_bytes(b"modified local PDF")

    pin_path = tmp_path / "data" / "rag" / "fia_known_urls.json"
    pin_path.parent.mkdir(parents=True)
    pin_path.write_text(
        json.dumps(
            [
                {
                    "url": "https://www.fia.com/2026.pdf",
                    "doc_type": "sporting_regs",
                    "year": 2026,
                    "sha256": hashlib.sha256(b"approved FIA PDF").hexdigest(),
                }
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(build_rag_index.CFG, "_repo_root", tmp_path)
    monkeypatch.setattr(
        build_rag_index,
        "load_pdf_documents",
        lambda _path: [PDFDocument(pdf_path, "sporting_regs", 2026, "text")],
    )
    monkeypatch.setattr(
        qdrant_client,
        "QdrantClient",
        lambda **_kwargs: pytest.fail("Qdrant must not open for an untrusted PDF"),
    )

    qdrant_path = tmp_path / "qdrant"
    with pytest.raises(ValueError, match="does not match its reviewed FIA source SHA-256"):
        build_rag_index.build_index(docs_dir=docs_dir, qdrant_path=qdrant_path, force_rebuild=True)

    assert not qdrant_path.exists()


@pytest.mark.parametrize("manifest_only", [False, True])
@pytest.mark.unit
def test_changed_source_edition_requires_force_rebuild_before_qdrant_open(
    tmp_path, monkeypatch, manifest_only
):
    docs_dir = tmp_path / "documents"
    docs_dir.mkdir()
    pdf_path = docs_dir / "sporting_regs_2026.pdf"
    pdf_path.write_bytes(b"new approved FIA PDF")
    source_pin = tmp_path / "data" / "rag" / "fia_known_urls.json"
    source_pin.parent.mkdir(parents=True)
    source_pin.write_text(
        json.dumps(
            [
                {
                    "url": "https://www.fia.com/2026.pdf",
                    "doc_type": "sporting_regs",
                    "year": 2026,
                    "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_rag_index.CFG, "_repo_root", tmp_path)
    monkeypatch.setattr(
        build_rag_index,
        "load_pdf_documents",
        lambda _path: [PDFDocument(pdf_path, "sporting_regs", 2026, "text")],
    )

    old_hash = hashlib.sha256(b"previous official FIA PDF").hexdigest()
    old_manifest = build_manifest(
        collection_name="fia_regulations",
        embedding_model="BAAI/bge-m3",
        embedding_dim=1024,
        distance="Cosine",
        chunk_size=512,
        chunk_overlap=64,
        documents=(
            ManifestDocument(
                "sporting_regs_2026.pdf",
                "sporting_regs",
                2026,
                old_hash,
            ),
        ),
        indexed_years=(2026,),
        point_count=1,
        built_at_utc="2026-09-19T13:26:06+00:00",
    )
    write_manifest(tmp_path / "index_manifest.json", old_manifest)
    monkeypatch.setattr(
        qdrant_client,
        "QdrantClient",
        lambda **_kwargs: pytest.fail("Qdrant must not open for a changed source edition"),
    )

    qdrant_path = tmp_path / "qdrant"
    with pytest.raises(RuntimeError, match="Use --force-rebuild"):
        build_rag_index.build_index(
            docs_dir=docs_dir,
            qdrant_path=qdrant_path,
            manifest_only=manifest_only,
        )

    assert not qdrant_path.exists()
    assert read_manifest(tmp_path / "index_manifest.json").documents[0].sha256 == old_hash
