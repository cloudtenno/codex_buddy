"""Detectable wait kinds, exact lifecycles and question-first display semantics."""
import pytest
from aiohttp.test_utils import TestClient,TestServer
from bridge.codex_monitor import collect
from bridge.relay import normalize
from bridge.session_manager import SessionManager,Record
from bridge.status_api import application

@pytest.mark.parametrize('method,kind',[
 ('item/tool/requestUserInput','question'),('mcpServer/elicitation/request','question'),
 ('item/commandExecution/requestApproval','approval'),('item/fileChange/requestApproval','approval'),
 ('item/permissions/requestApproval','approval')])
def test_request_kind_is_metadata_only(method,kind):
 event=normalize({'id':'r','method':method,'params':{'threadId':'a','turnId':'t','questions':['SECRET'],'command':'SECRET'}})
 assert event.get('request_kind')==kind
 assert 'SECRET' not in str(event)

def request(kind,rid,thread='a',turn='t'):
 return {'method':'request','thread':thread,'turn':turn,'request':rid,'request_kind':kind}

def test_question_resolution_exposes_remaining_approval():
 m=SessionManager();m.update_runtime([Record('a','working')])
 try:
  m.observe('c',request('approval','ap'));m.observe('c',request('question','q'))
  assert m.snapshot().get('attention')=='question'
  m.observe('c',{'method':'resolved','thread':'a','request':'q'})
  assert m.snapshot().get('attention')=='approval'
  assert m.snapshot()['state']=='waiting_input'
  m.observe('c',{'method':'turn_completed','thread':'a','turn':'other','status':'completed'})
  assert m.snapshot().get('attention')=='approval'
  m.observe('c',{'method':'turn_completed','thread':'a','turn':'t','status':'completed'})
  assert m.snapshot().get('attention')=='none'
 finally:m.close()

def test_hidden_question_overrides_visible_approval_and_subagents_group():
 m=SessionManager();m.update_runtime([Record(f'{i:03}','working') for i in range(40)]+[Record('child','working',parent='039')])
 try:
  slots=m.slots.copy();m.observe('a',request('approval','ap','000'));m.observe('b',request('question','q','child'))
  s=m.snapshot(0)
  assert s.get('attention')=='question' and s['total_sessions']==40
  assert s['sessions'][0].get('attention')=='approval'
  assert m.slots==slots
  m.sync_pending('b',[])
  assert m.snapshot().get('attention')=='approval'
  m.sync_pending('a',[request('approval','ap','000')])
  assert m.snapshot().get('attention')=='approval'
  m.disconnected();assert m.snapshot().get('attention')=='none'
 finally:m.close()

def test_legacy_unknown_wait_and_no_inference_from_completion():
 m=SessionManager();m.update_runtime([Record('a','waiting_input')])
 try:
  assert m.snapshot().get('attention')=='unknown'
  m.update_runtime([Record('a','completed')]);assert m.snapshot().get('attention')=='none'
  m.observe('c',{'method':'request','thread':'a','request':'old'})
  assert m.snapshot().get('attention')=='unknown'
 finally:m.close()

@pytest.mark.parametrize('flags,want',[
 (['waitingOnApproval'],'approval'),(['waitingOnUserInput'],'question'),
 (['waitingOnApproval','waitingOnUserInput'],'question'),([], 'none')])
async def test_passive_runtime_waits_are_distinguished(flags,want):
 class Rpc:
  async def call(self,method,p):
   if method=='thread/loaded/list':return {'data':['a']}
   return {'thread':{'status':{'type':'active','activeFlags':flags}}}
 m=SessionManager()
 try:
  m.update_runtime(await collect(Rpc()))
  assert m.snapshot().get('attention')==want
 finally:m.close()

async def test_ingest_accepts_kinds_rejects_content_and_invalid_kinds():
 m=SessionManager();m.update_runtime([Record('a','working')]);h={'Authorization':'Bearer ingest'}
 try:
  async with TestClient(TestServer(application(m,'dev','ingest'))) as client:
   payload={'connection':'c','events':[request('approval','ap')],'pending':[request('approval','ap')]}
   assert (await client.post('/internal/events',headers=h,json=payload)).status==200
   assert m.snapshot().get('attention')=='approval'
   for kind in ('plan','none',None,True):
    payload['events'][0]['request_kind']=kind
    assert (await client.post('/internal/events',headers=h,json=payload)).status==400
   payload['events'][0]['request_kind']='question';payload['events'][0]['question']='SECRET'
   assert (await client.post('/internal/events',headers=h,json=payload)).status==400
 finally:m.close()

async def test_reporter_metadata_reaches_api_and_replays_pending_kinds():
 import asyncio
 from bridge.relay import Reporter
 m=SessionManager();m.update_runtime([Record('a','working')])
 try:
  async with TestServer(application(m,'dev','ingest')) as server:
   reporter=Reporter(str(server.make_url('')).rstrip('/'),'ingest')
   for rid,method in [('ap','item/fileChange/requestApproval'),('q','item/tool/requestUserInput')]:
    reporter.observe({'id':rid,'method':method,'params':{'threadId':'a','turnId':'t','questions':['PRIVATE'],'command':'PRIVATE'}})
   task=asyncio.create_task(reporter.run())
   async def wait_for(kind):
    for _ in range(100):
     if m.snapshot().get('attention')==kind:return
     await asyncio.sleep(.02)
    raise AssertionError('attention did not become '+kind)
   try:
    await wait_for('question')
    reporter.observe({'method':'serverRequest/resolved','params':{'threadId':'a','requestId':'q'}})
    await wait_for('approval')
    # Bridge memory loss: the exact pending inventory restores the typed wait.
    m.pending.clear()
    await wait_for('approval')
    assert 'PRIVATE' not in str(m.snapshot()) and 'PRIVATE' not in str(m.pending)
    reporter.observe({'method':'serverRequest/resolved','params':{'threadId':'a','requestId':'ap'}})
    await wait_for('none')
   finally:
    task.cancel();await asyncio.gather(task,return_exceptions=True)
 finally:m.close()
