import pytest
from bridge.codex_monitor import collect,RpcError,Rpc,parent_id
from bridge.relay import normalize,Reporter


def test_request_sanitization_and_nonblocking_questions():
    message={"id":7,"method":"item/tool/requestUserInput","params":{"threadId":"a","turnId":"t","questions":[{"question":"PRIVATE"}],"isBlocking":True}}
    event=normalize(message)
    assert event=={"method":"request","thread":"a","turn":"t","request":"7","request_kind":"question"}
    message["params"]["isBlocking"]=False
    assert normalize(message) is None


@pytest.mark.parametrize("method",["item/commandExecution/requestApproval","item/fileChange/requestApproval","item/permissions/requestApproval","mcpServer/elicitation/request"])
def test_approval_methods(method):
    event=normalize({"method":method,"id":"req","params":{"threadId":"chat","turnId":"turn","command":"SECRET"}})
    assert event["request"]=="req"
    assert "SECRET" not in str(event)


def test_reporter_tracks_exact_request_lifecycle():
    r=Reporter("http://localhost","x")
    for i in (1,2):r.observe({"method":"item/fileChange/requestApproval","id":i,"params":{"threadId":"a","turnId":"t"}})
    r.observe({"method":"serverRequest/resolved","params":{"threadId":"a","requestId":1}})
    assert list(r.pending)==["2"]


async def test_rpc_observer_cannot_resume_or_control():
    rpc=Rpc("/unused")
    for method in ("thread/resume","turn/start","turn/interrupt","thread/archive"):
        with pytest.raises(ValueError):await rpc.call(method,{})


class FakeRpc:
    async def call(self,method,p):
        if method=="thread/loaded/list":
            if p.get("cursor"):return {"data":["empty","failed"],"nextCursor":None}
            return {"data":["working","waiting","complete"],"nextCursor":"next"}
        if method=="thread/read":
            status={"type":"idle"}
            if p["threadId"]=="working":status={"type":"active","activeFlags":[]}
            if p["threadId"]=="waiting":status={"type":"active","activeFlags":["waitingOnApproval"]}
            return {"thread":{"status":status}}
        if method=="thread/turns/list":
            if p["threadId"]=="empty":raise RpcError({"code":-32600,"message":"thread not materialized"})
            return {"data":[{"id":"turn","status":"failed" if p["threadId"]=="failed" else "completed"}]}
        raise AssertionError(method)


async def test_runtime_states_and_unmaterialized_thread_are_isolated():
    r={x.id:x.state for x in await collect(FakeRpc())}
    assert r=={"working":"working","waiting":"waiting_input","complete":"completed","empty":"unknown","failed":"unknown"}
