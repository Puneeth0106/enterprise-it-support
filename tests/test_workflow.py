from types import SimpleNamespace

import pytest
from app.rag import workflow as w


class Model:
    def with_structured_output(self, schema, **kwargs):
        self.schema = schema
        return self

    def invoke(self, prompt):
        if self.schema is w.RouteDecision:
            return w.RouteDecision(route='kb')
        return w.EvidenceGrade(grade='good')


def test_empty_private_evidence_is_weak(monkeypatch):
    monkeypatch.setattr(w, 'llm', lambda: Model())
    assert w.grade_kb({'question': 'VPN?', 'kb_docs': [], 'trace': []})['kb_grade'] == 'weak'


def test_empty_web_evidence_is_weak(monkeypatch):
    monkeypatch.setattr(w, 'llm', lambda: Model())
    assert w.grade_web({'question': 'VPN?', 'web_results': '', 'trace': []})['web_grade'] == 'weak'


@pytest.mark.parametrize('result', [{'answer': 'unsupported summary'}, 'provider error', {'results': [{'url': 'javascript:bad', 'content': 'bad'}]}])
def test_search_requires_citable_excerpt(monkeypatch, result):
    monkeypatch.setattr(w, 'web_search_tool', lambda: SimpleNamespace(invoke=lambda _: result))
    update = w.search_web({'current_query': 'VPN', 'trace': []})
    assert update['web_results'] == ''
    assert update['citations'] == []


def test_insufficient_clears_unused_citations():
    assert w.insufficient({'trace': [], 'citations': [{'url': 'https://example.com'}]})['citations'] == []


def test_compiled_graph_stops_after_bounded_empty_search(monkeypatch):
    model = Model()
    monkeypatch.setattr(w, 'llm', lambda: model)
    monkeypatch.setattr(w, 'get_retriever', lambda: SimpleNamespace(invoke=lambda _: []))
    calls = []
    monkeypatch.setattr(w, 'web_search_tool', lambda: SimpleNamespace(invoke=lambda q: calls.append(q) or {}))
    monkeypatch.setattr(w.settings, 'max_retries', 0)
    result = w.ask('VPN?')
    assert result['source_used'] == 'insufficient_evidence'
    assert len(calls) == 1
    assert result['citations'] == []


def test_search_keeps_only_supported_web_excerpt(monkeypatch):
    result = {'answer': 'unattributed', 'results': [None, {'url': 'https://example.com/guide', 'title': 'Guide', 'content': 'Restart client'}]}
    monkeypatch.setattr(w, 'web_search_tool', lambda: SimpleNamespace(invoke=lambda _: result))
    update = w.search_web({'current_query': 'VPN', 'trace': []})
    assert 'Restart client' in update['web_results']
    assert 'unattributed' not in update['web_results']
    assert update['citations'] == [{'title': 'Guide', 'url': 'https://example.com/guide', 'type': 'web'}]


def test_compiled_graph_private_success_never_searches(monkeypatch):
    class PrivateModel(Model):
        def with_structured_output(self, schema, **kwargs):
            return Model().with_structured_output(schema, **kwargs)
        def invoke(self, prompt):
            return SimpleNamespace(content='Follow the VPN guide.')
    from langchain_core.documents import Document
    monkeypatch.setattr(w, 'llm', lambda: PrivateModel())
    monkeypatch.setattr(w, 'get_retriever', lambda: SimpleNamespace(invoke=lambda _: [Document(page_content='VPN guide', metadata={'source': 'vpn.md'})]))
    monkeypatch.setattr(w, 'web_search_tool', lambda: pytest.fail('private success must not search'))
    result = w.ask('VPN?')
    assert result['source_used'] == 'private_kb'
    assert result['citations'][0]['title'] == 'vpn.md'


def test_compiled_graph_retry_limit(monkeypatch):
    class RetryModel(Model):
        def with_structured_output(self, schema, **kwargs):
            return Model().with_structured_output(schema, **kwargs)
        def invoke(self, prompt):
            return SimpleNamespace(content='VPN client troubleshooting')
    monkeypatch.setattr(w, 'llm', lambda: RetryModel())
    monkeypatch.setattr(w, 'get_retriever', lambda: SimpleNamespace(invoke=lambda _: []))
    calls = []
    monkeypatch.setattr(w, 'web_search_tool', lambda: SimpleNamespace(invoke=lambda q: calls.append(q) or {}))
    monkeypatch.setattr(w.settings, 'max_retries', 1)
    result = w.ask('VPN?')
    assert result['source_used'] == 'insufficient_evidence'
    assert result['retry_count'] == 1
    assert len(calls) == 2
