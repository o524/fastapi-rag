from types import SimpleNamespace
from unittest import TestCase, mock

from api.project_routes import _changes_hash
from backend.core.llm_gateway import LLMGateway


class EnterpriseAcceptanceTests(TestCase):
    def test_agent_payload_hash_detects_tampering(self):
        original = [{"path": "main.py", "content": "print(1)"}]
        changed = [{"path": "main.py", "content": "print(2)"}]
        self.assertNotEqual(_changes_hash(original), _changes_hash(changed))

    @mock.patch("rag.retriever.reranker.rerank", side_effect=lambda q, rows, top_k: rows[:top_k])
    @mock.patch("rag.retriever.rewrite_queries", return_value=["original", "variant"])
    @mock.patch("rag.retriever.keyword_search")
    @mock.patch("rag.retriever.get_embedding", return_value=[0.1])
    @mock.patch("rag.retriever.vector_search")
    @mock.patch("rag.retriever.has_searchable_chunks", return_value=True)
    def test_hybrid_retrieval_never_skips_keyword_branch(
        self, _has, vector, _embedding, keyword, _rewrite, _rerank
    ):
        vector.return_value = [{"chunk_id": "v", "content": "vector", "score": 0.99}]
        keyword.return_value = [{"chunk_id": "k", "content": "keyword", "score": 0.8}]
        from rag.retriever import hybrid_retrieve_with_diagnostics

        rows, diagnostics = hybrid_retrieve_with_diagnostics("question", top_k=5)
        self.assertEqual(keyword.call_count, 2)
        self.assertEqual(vector.call_count, 2)
        self.assertEqual(diagnostics["strategy"], "vector+keyword+rrf")
        self.assertEqual({row["chunk_id"] for row in rows}, {"v", "k"})

    @mock.patch("backend.core.llm_gateway.get_redis", return_value=None)
    def test_gateway_returns_provider_token_usage(self, _redis):
        usage = SimpleNamespace(prompt_tokens=11, completion_tokens=7, total_tokens=18)
        response = SimpleNamespace(
            usage=usage,
            model="test-model",
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=mock.Mock(return_value=response))
            )
        )
        result = LLMGateway().complete(
            client=client, provider_id="test", actor_id="user",
            model="test-model", messages=[], temperature=0, max_tokens=20,
        )
        self.assertEqual(result.usage.total_tokens, 18)
        self.assertEqual(result.content, "ok")
