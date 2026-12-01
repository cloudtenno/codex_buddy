#include <buddy_schedule.hpp>
#include <cassert>
using namespace buddy;
int main(){
  QuietHours q;DisplaySchedule s;
  auto decide=[&](uint32_t now,int seconds,State state=State::Idle,bool fresh=true){return s.tick(q,now,seconds>=0,seconds<0?0:seconds,state,fresh);};
  assert(decide(0,9*3600-1).awake==false);
  assert(decide(1,9*3600).awake);
  assert(decide(2,18*3600+14*60+59).awake);
  assert(!decide(3,18*3600+15*60).awake);
  assert(!decide(4,23*3600+59*60).awake);assert(!decide(5,0).awake);
  assert(decide(6,23*3600,State::Working).reason==DisplayReason::Activity);
  assert(decide(7,23*3600,State::Waiting).awake);
  assert(decide(8,23*3600,State::Completed).reason==DisplayReason::Completion);
  assert(decide(15007,23*3600,State::Completed).awake);
  assert(!decide(15008,23*3600,State::Completed).awake);
  // Repeated completed snapshots never extend the completion window.
  assert(!decide(16000,23*3600,State::Completed).awake);
  assert(decide(17000,23*3600,State::Working).awake);
  assert(!decide(17001,23*3600,State::Working,false).awake);
  assert(!decide(17002,23*3600,State::Completed).awake);
  assert(!decide(18000,-1).awake);
  assert(decide(18001,-1,State::Working).awake);
  assert(!decide(18002,-1,State::Unknown,false).awake);
  assert(decide(18003,10*3600,State::Unknown,false).awake);
  assert(!decide(18004,20*3600,State::Unknown,false).awake);
  q.enabled=false;assert(decide(18005,-1,State::Unknown,false).awake);
  q.enabled=true;q.start=12*60;q.end=13*60;
  assert(decide(18006,11*3600).awake);assert(!decide(18007,12*3600).awake);assert(decide(18008,13*3600).awake);
  uint16_t minute=0;assert(parseClockMinute("18:15",minute)&&minute==1095);
  for(auto invalid:{"24:00","09:60","9:00","09:00x","-1:00","ab:cd"})assert(!parseClockMinute(invalid,minute));
  q=QuietHours{};assert(validQuietHours(q));q.end=q.start;assert(!validQuietHours(q));q.end=1440;assert(!validQuietHours(q));
  DisplaySchedule rollover;
  rollover.tick(QuietHours{},0xfffffff0,true,23*3600,State::Working,true);
  assert(rollover.tick(QuietHours{},0xfffffff1,true,23*3600,State::Completed,true).awake);
  assert(rollover.tick(QuietHours{},0xfffffff1u+14999u,true,23*3600,State::Completed,true).awake);
  assert(!rollover.tick(QuietHours{},0xfffffff1u+15000u,true,23*3600,State::Completed,true).awake);
}
