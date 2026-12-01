"""Behaviour at the allowance, event-metadata and display snapshot seams."""
import asyncio
import json
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from bridge.weekly_usage import WeeklyUsage
from bridge.relay import Reporter, normalize
from bridge.session_manager import SessionManager, Record
from bridge.status_api import application


def limits(used=26, window=10080, reset=2000, position='primary'):
    return {'accountId':'PRIVATE ACCOUNT', 'rateLimitsByLimitId':{'codex':{
        'limitId':'codex',position:{'usedPercent':used,'windowDurationMins':window,'resetsAt':reset}}}}


@pytest.mark.parametrize('position',['primary','secondary'])
def test_weekly_window_is_identified_by_duration(position):
    u=WeeklyUsage(clock=lambda:0,wall_clock=lambda:1000)
    data=limits(position=position)
    other='secondary' if position=='primary' else 'primary'
    data['rateLimitsByLimitId']['codex'][other]={'usedPercent':99,'windowDurationMins':300,'resetsAt':1500}
    u.update(data)
    assert u.snapshot()['remaining_percent']==74
    assert 'PRIVATE' not in str(u.snapshot())


@pytest.mark.parametrize('used',[-1,101,float('nan'),float('inf'),'26',True,None])
def test_bad_allowance_is_unknown(used):
    u=WeeklyUsage(wall_clock=lambda:1000);u.update(limits(used=used))
    assert u.snapshot()=={'available':False}


def test_quota_expiry_reset_and_missing_bucket():
    mono=[0];wall=[1000];u=WeeklyUsage(clock=lambda:mono[0],wall_clock=lambda:wall[0])
    u.update(limits());mono[0]=299
    assert u.snapshot()['valid_for_ms']==1000
    mono[0]=300;assert not u.snapshot()['available']
    u.update(limits(reset=1001));wall[0]=1001
    assert not u.snapshot()['available']  # No invented reset to 100%.
    wall[0]=1000;u.update(limits());u.clear();assert not u.snapshot()['available']
    for data in (limits(window=300),{'rateLimitsByLimitId':{'other':limits()['rateLimitsByLimitId']['codex']}},{}):
        u.update(data);assert not u.snapshot()['available']


def message(method='item/started',kind='reasoning',item='i',thread='a',turn='t'):
    return {'method':method,'params':{'threadId':thread,'turnId':turn,'itemId':item,
            'delta':'PRIVATE TEXT', 'item':{'id':item,'type':kind,'text':'PRIVATE TEXT','command':'PRIVATE COMMAND'}}}


@pytest.mark.parametrize('kind,phase',[('reasoning','thinking'),('agentMessage','replying'),('plan','replying'),('commandExecution','tools'),('fileChange','tools'),('webSearch','tools'),('mcpToolCall','tools'),('dynamicToolCall','tools')])
def test_metadata_only_item_normalization(kind,phase):
    event=normalize(message(kind=kind))
    assert event=={'method':'item_activity','thread':'a','turn':'t','item':'i','phase':phase}
    assert 'PRIVATE' not in json.dumps(event)
    assert normalize(message(kind='userMessage')) is None


def test_phase_lifecycle_freshness_concurrency_and_grouping():
    now=[0.];m=SessionManager(clock=lambda:now[0]);r=Reporter('', '',clock=lambda:now[0])
    m.update_runtime([Record('a','working'),Record('child','working',parent='a')])
    def sync():m.sync_activities('r',r.inventory())
    def phases():return m.working_phases(m.grouped())
    r.observe(message());sync();assert m.snapshot()['activity'] in ('thinking','busy')
    assert phases()==['busy','thinking']  # Child has no reliable phase yet.
    r.observe(message(kind='commandExecution',thread='child',item='tool'));sync()
    assert phases()==['thinking','tools']
    assert m.snapshot()['total_sessions']==1
    m.observe('r',{'method':'request','thread':'a','turn':'t','request':'q'})
    assert m.snapshot()['state']=='waiting_input' and m.snapshot()['activity']=='busy'
    m.observe('r',{'method':'resolved','thread':'a','request':'q'})
    now[0]=11;m.update_runtime([Record('a','working'),Record('child','working',parent='a')]);sync()
    assert phases()==['busy','tools']  # Live tool remains, silent reasoning expires.
    r.observe(message('item/completed','commandExecution','tool','child'));sync()
    assert phases()==['busy']
    r.observe(message(kind='agentMessage'));sync();assert 'replying' in phases()
    now[0]=22;m.update_runtime([Record('a','working')])
    assert phases()==['busy']  # Lost source lease.
    r.drop_activities();sync();assert phases()==['busy']
    r.observe(message());sync()
    m.observe('r',{'method':'turn_completed','thread':'a','turn':'t','status':'completed'})
    assert m.snapshot()['state']=='completed' and phases()==['busy']
    m.disconnected();assert m.snapshot()['activity']=='busy'
    m.close()


def test_streams_are_coalesced_and_item_completion_is_specific():
    now=[0.];r=Reporter('','',clock=lambda:now[0])
    for i in range(5000):
        now[0]=i/10000
        r.observe(message('item/reasoning/textDelta'))
    r.observe(message(kind='commandExecution',item='other'))
    assert len(r.queue)==0 and len(r.inventory())==2
    assert 'PRIVATE' not in json.dumps(r.inventory())
    r.observe(message('item/completed'));assert len(r.inventory())==1
    r.observe({'method':'turn/completed','params':{'threadId':'a','turn':{'id':'t','status':'completed'}}})
    assert not r.inventory()


async def test_activity_ingest_validates_privacy_and_expires_source():
    m=SessionManager();m.update_runtime([Record('a','working')])
    async with TestClient(TestServer(application(m,'dev','ingest'))) as client:
        payload={'connection':'r','events':[],'activities':[{'thread':'a','turn':'t','item':'i','phase':'tools','age_ms':0}]}
        h={'Authorization':'Bearer ingest'}
        assert (await client.post('/internal/events',headers=h,json=payload)).status==200
        assert m.snapshot()['activity']=='tools'
        for key,value in [('age_ms',True),('phase','made_up'),('command','PRIVATE')]:
            bad=json.loads(json.dumps(payload));bad['activities'][0][key]=value
            assert (await client.post('/internal/events',headers=h,json=bad)).status==400
        payload['activities']=[]
        assert (await client.post('/internal/events',headers=h,json=payload)).status==200
        assert m.snapshot()['activity']=='busy'
    m.close()


async def test_reporter_stream_posts_at_most_once_per_second():
    posts=[]
    async def ingest(request):
        posts.append((asyncio.get_running_loop().time(),await request.json()))
        return web.json_response({'ok':True})
    app=web.Application();app.router.add_post('/internal/events',ingest)
    async with TestServer(app) as server:
        r=Reporter(str(server.make_url('')).rstrip('/'),'token')
        task=asyncio.create_task(r.run())
        try:
            for _ in range(110):
                r.observe(message('item/agentMessage/delta'));await asyncio.sleep(.02)
            assert 2<=len(posts)<=3
            assert all(b[0]-a[0]>=.95 for a,b in zip(posts,posts[1:]))
            assert 'PRIVATE' not in json.dumps(posts)
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)


async def test_quota_polling_notifications_debounce_and_account_change():
    from bridge.weekly_usage import monitor_usage
    now=[0.];calls=[];notifications=[]
    m=SessionManager(clock=lambda:now[0]);m.weekly_usage=WeeklyUsage(clock=lambda:now[0],wall_clock=lambda:1000)
    class FakeRpc:
        def __init__(self,path,notification):notifications.append(notification)
        async def __aenter__(self):self.reader=asyncio.get_running_loop().create_future();return self
        async def __aexit__(self,*args):pass
        async def call(self,method,params):
            assert method=='account/rateLimits/read' and params=={'excludeResetCreditDetails':True}
            calls.append(now[0])
            if now[0]==15:raise ConnectionError('temporary')
            return limits()
    async def sleep(duration):
        now[0]+=duration
        if now[0]<=20:notifications[0]({'method':'account/rateLimits/updated'})
        if now[0]==30:
            notifications[0]({'method':'account/updated'})
            assert not m.weekly_usage.snapshot()['available']
        if now[0]==31:
            assert m.weekly_usage.snapshot()['remaining_percent']==74
        if now[0]>=91:raise asyncio.CancelledError()
    try:
        with pytest.raises(asyncio.CancelledError):
            await monitor_usage(m,'unused',FakeRpc,clock=lambda:now[0],sleep=sleep)
        assert calls==[0,15,30,90]
    finally:m.close()


async def test_inflight_quota_is_invalidated_by_account_notification():
    from bridge.weekly_usage import monitor_usage
    now=[0.];calls=[];callbacks=[]
    m=SessionManager(clock=lambda:now[0]);m.weekly_usage=WeeklyUsage(clock=lambda:now[0],wall_clock=lambda:1000)
    class FakeRpc:
        def __init__(self,path,notification):callbacks.append(notification)
        async def __aenter__(self):self.reader=asyncio.get_running_loop().create_future();return self
        async def __aexit__(self,*args):pass
        async def call(self,method,params):
            calls.append(now[0])
            if len(calls)==1:callbacks[0]({'method':'account/updated'})
            return limits()
    async def sleep(duration):
        if now[0]<15:assert not m.weekly_usage.snapshot()['available']
        if now[0]>=15:
            assert m.weekly_usage.snapshot()['remaining_percent']==74
            raise asyncio.CancelledError()
        now[0]+=duration
    try:
        with pytest.raises(asyncio.CancelledError):await monitor_usage(m,'unused',FakeRpc,clock=lambda:now[0],sleep=sleep)
        assert calls==[0,15]
    finally:m.close()
