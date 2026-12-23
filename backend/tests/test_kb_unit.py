import pytest
from pydantic import ValidationError

from app.errors import ApiError
from app.kb_service import build_request_payload, normalize_chunks
from app.schemas import KBConnectorCreate


def test_normalize_dify_records() -> None:
    raw = {"records": [{"segment": {"content": "片段A", "document": {"name": "手册.md"}}, "score": 0.9}]}
    chunks = normalize_chunks(raw)
    assert chunks == [{"content": "片段A", "score": 0.9, "title": "手册.md"}]


def test_normalize_ragflow_chunks_and_generic_list() -> None:
    rag = {"code": 0, "data": {"chunks": [{"content": "内容", "similarity": 0.8, "document_keyword": "doc1.pdf"}]}}
    c1 = normalize_chunks(rag)
    assert c1[0]["content"] == "内容" and c1[0]["title"] == "doc1.pdf"
    c2 = normalize_chunks({"results": ["第一条", {"text": "第二条", "score": 0.5}, {"no_content": 1}]})
    assert len(c2) == 2 and c2[0]["content"] == "第一条"


def test_build_request_payload_platforms() -> None:
    url, body = build_request_payload("ragflow", "http://kb.local/", {"dataset_ids": ["ds1"]}, "hi", 3)
    assert url == "http://kb.local/api/v1/retrieval" and body["dataset_ids"] == ["ds1"] and body["top_k"] == 3

    url, body = build_request_payload("dify", "http://dify.local/v1", {"dataset_id": "d1"}, "hi", 4)
    assert url == "http://dify.local/v1/datasets/d1/retrieve" and body["retrieval_model"]["top_k"] == 4

    url, _ = build_request_payload("fastgpt", "http://fg.local", {"dataset_id": "f1"}, "hi", 5)
    assert url == "http://fg.local/api/core/dataset/searchTest"

    url, body = build_request_payload("custom", "http://c.local/search", {}, "q", 2)
    assert url == "http://c.local/search" and body == {"query": "q", "top_k": 2}

    with pytest.raises(ApiError) as exc_info:
        build_request_payload("ragflow", "http://kb.local", {}, "hi", 3)
    assert exc_info.value.code == "KB_NOT_CONFIGURED"


def test_kb_connector_schema_url_and_name() -> None:
    ok = KBConnectorCreate(name=" 手册 ", endpoint="https://kb.example.com")
    assert ok.name == "手册"
    with pytest.raises(ValidationError):
        KBConnectorCreate(name="手册", endpoint="ftp://bad")
    with pytest.raises(ValidationError):
        KBConnectorCreate(name="   ", endpoint="https://kb.example.com")
