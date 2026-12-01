import pytest
from bridge.session_manager import Record,SessionManager,aggregate


@pytest.fixture
def manager():
    m=SessionManager();yield m;m.close()


def test_priority():
    assert aggregate([])=="idle"
    assert aggregate(["completed"]*10)=="completed"
    assert aggregate(["completed","unknown"])=="unknown"
    assert aggregate(["unknown","working"])=="working"
    assert aggregate(["working","waiting_input"])=="waiting_input"


@pytest.mark.parametrize("count",[0,1,24,25,50,100,251])
def test_no_sessions_lost_to_pagination(manager,count):
    manager.update_runtime([Record(str(i),"completed") for i in range(count)])
    first=manager.snapshot();ids=[]
    assert first["total_sessions"]==count
    assert first["page_count"]==max(1,(count+23)//24)
    for page in range(first["page_count"]):
        snapshot=manager.snapshot(page)
        assert len(snapshot["sessions"])<=24
        ids.extend(s["id"] for s in snapshot["sessions"])
    assert len(set(ids))==count


def test_waiting_on_hidden_page_is_global(manager):
    manager.update_runtime([Record(f"{i:03}","waiting_input" if i==39 else "completed") for i in range(40)])
    s=manager.snapshot(0)
    assert s["state"]=="waiting_input"
    assert s["next_attention_page"]==1


def test_slots_stable_and_survive_restart(tmp_path):
    db=tmp_path/"state.db"
    m=SessionManager(db);m.update_runtime([Record("a","completed"),Record("b","working")]);before=m.slots.copy();m.close()
    m=SessionManager(db);m.update_runtime([Record("b","completed"),Record("a","working")]);assert m.slots==before
    m.update_runtime([Record("b","working"),Record("c","working")]);assert m.slots["b"]==before["b"]
    m.close()


def test_two_requests_need_two_resolutions(manager):
    manager.update_runtime([Record("root","working")])
    for rid in (1,2):manager.observe("socket",{"method":"request","thread":"root","turn":"turn","request":rid})
    manager.observe("socket",{"method":"resolved","thread":"root","request":1})
    manager.update_runtime([Record("root","working")])
    assert manager.snapshot()["state"]=="waiting_input"
    manager.observe("socket",{"method":"resolved","thread":"root","request":2})
    assert manager.snapshot()["state"]=="working"


def test_unrelated_completion_does_not_clear_pending(manager):
    manager.update_runtime([Record("root","working")])
    manager.observe("s",{"method":"request","thread":"root","turn":"a","request":"1"})
    manager.observe("s",{"method":"turn_completed","thread":"root","turn":"b","status":"completed"})
    assert manager.snapshot()["state"]=="waiting_input"
    manager.observe("s",{"method":"turn_completed","thread":"root","turn":"a","status":"interrupted"})
    assert manager.snapshot()["state"]=="unknown"


def test_stale_data_cannot_stay_green():
    now=[0.0];m=SessionManager(clock=lambda:now[0]);m.update_runtime([Record("a","completed")])
    assert m.snapshot()["state"]=="completed"
    now[0]=10.1
    assert m.snapshot()["state"]=="unknown"
    assert m.snapshot()["sessions"][0]["state"]=="unknown"
    m.close()


def test_disconnection_preserves_dots_without_success(manager):
    manager.update_runtime([Record("a","completed")]);manager.disconnected()
    assert manager.snapshot()["total_sessions"]==1
    assert manager.snapshot()["state"]=="unknown"


def test_subagents_group_but_forks_remain_separate(manager):
    manager.update_runtime([Record("parent","completed"),Record("child","waiting_input",parent="parent"),Record("grandchild","working",parent="child"),Record("fork","completed")])
    assert manager.snapshot()["total_sessions"]==2
    assert manager.grouped()["parent"]=="waiting_input"


def test_dormant_completed_child_does_not_create_extra_dot(manager):
    manager.update_runtime([Record("parent","working"),Record("child","completed",parent="parent")])
    assert manager.snapshot()["total_sessions"]==1
    assert manager.snapshot()["state"]=="working"


def test_failed_and_interrupted_are_not_completed(manager):
    for status in ("failed","interrupted"):
        manager.update_runtime([Record("root","working")])
        manager.observe("s",{"method":"turn_completed","thread":"root","turn":"t","status":status})
        assert manager.snapshot()["state"]=="unknown"


def test_bridge_restart_retains_unknown_dot_membership(tmp_path):
    db=tmp_path/'state.db';m=SessionManager(db)
    m.update_runtime([Record('chat','completed')]);m.close()
    m=SessionManager(db)
    assert m.snapshot()['total_sessions']==1
    assert m.snapshot()['state']=='unknown'
    assert m.snapshot()['sessions'][0]['state']=='unknown'
    m.close()


def test_exact_inventory_repairs_lost_resolution(manager):
    manager.update_runtime([Record('chat','working')])
    for rid in ('one','two'):manager.observe('relay',{'method':'request','thread':'chat','turn':'turn','request':rid})
    manager.sync_pending('relay',[{'method':'request','thread':'chat','turn':'turn','request':'two'}])
    assert manager.snapshot()['state']=='waiting_input'
    assert list(manager.pending)==[('relay','two')]
    manager.sync_pending('relay',[])
    assert manager.snapshot()['state']=='working'
