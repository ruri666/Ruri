import pytest
import io
from urllib.error import HTTPError
from artificial_life.mcp_server import BoundExecutionTools
from artificial_life.mcp_server import RemoteTools


def test_bound_native_tools_inject_management_ids_without_model_copying():
    class Service:
        def call(self, name, args):
            self.call_args = name, args
            return {"status": "completed"}
    service = Service()
    tools = BoundExecutionTools(service, "a"*32, "native-worker")
    schema = tools.tools["execution_complete"]["inputSchema"]
    assert schema["required"] == ["result"]
    assert "job_id" not in schema["properties"]
    tools.call("execution_complete", {"result": {"body": "实际结果"}})
    assert service.call_args == ("execution_complete", {"job_id": "a"*32, "worker_id": "native-worker", "result": {"body": "实际结果"}})
    assert "execution_claim" not in tools.tools
    assert set(tools.tools) == {"execution_complete", "execution_fail", "execution_status", "memory_search"}
    for name in ("lifecycle_control", "dialogue_control", "dialogue_commit", "activity_start", "heartbeat"):
        with pytest.raises(ValueError, match="not available"):
            tools.call(name, {})
    with pytest.raises(ValueError, match="omit"):
        tools.call("execution_complete", {"job_id": "b"*32, "result": {}})


def test_http_validation_errors_reach_the_native_host(monkeypatch):
    def reject(*args, **kwargs):
        raise HTTPError('http://127.0.0.1:8771/api/tools/call', 400, 'Bad Request', {},
                        io.BytesIO(b'{"error":"invalid_request","message":"job is not owned by this worker"}'))
    monkeypatch.setattr('artificial_life.mcp_server.urlopen', reject)
    with pytest.raises(ValueError, match='job is not owned by this worker'):
        RemoteTools('http://127.0.0.1:8771').call('execution_status', {})
