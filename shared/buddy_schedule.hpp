#pragma once
#include <buddy_face.hpp>
namespace buddy {
struct QuietHours {bool enabled=true;uint16_t start=18*60+15,end=9*60;};
inline bool validQuietHours(const QuietHours& q){return q.start<1440&&q.end<1440&&q.start!=q.end;}
inline bool parseClockMinute(const char* s,uint16_t& value){
  if(!s||strlen(s)!=5||s[2]!=':')return false;
  for(int i:{0,1,3,4})if(s[i]<'0'||s[i]>'9')return false;
  int h=(s[0]-'0')*10+s[1]-'0',m=(s[3]-'0')*10+s[4]-'0';
  if(h>23||m>59)return false;value=h*60+m;return true;
}
inline void formatClockMinute(uint16_t value,char* out){snprintf(out,6,"%02u:%02u",unsigned(value/60),unsigned(value%60));}
enum class DisplayReason:uint8_t {UnknownTime,Daytime,QuietHours,Activity,Completion,Disabled};
inline const char* displayReason(DisplayReason r){
  switch(r){case DisplayReason::Daytime:return "daytime";case DisplayReason::QuietHours:return "quiet_hours";
  case DisplayReason::Activity:return "activity";case DisplayReason::Completion:return "completion";
  case DisplayReason::Disabled:return "schedule_disabled";default:return "unknown_time";}
}
struct DisplayDecision {bool awake=false;DisplayReason reason=DisplayReason::UnknownTime;};
struct DisplaySchedule {
  bool previousActive=false,holding=false;uint32_t completedAt=0;
  DisplayDecision tick(const QuietHours& q,uint32_t now,bool timeValid,int seconds,State state,bool fresh){
    bool active=fresh&&(state==State::Working||state==State::Waiting);
    if(!fresh||active)holding=false;
    else if(previousActive&&state==State::Completed){holding=true;completedAt=now;}
    previousActive=active;
    if(holding&&uint32_t(now-completedAt)>=15000)holding=false;
    if(!q.enabled)return {true,DisplayReason::Disabled};
    int minute=seconds/60;
    bool quiet=q.start>q.end?(minute>=q.start||minute<q.end):(minute>=q.start&&minute<q.end);
    if(timeValid&&!quiet)return {true,DisplayReason::Daytime};
    if(active)return {true,DisplayReason::Activity};
    if(holding)return {true,DisplayReason::Completion};
    return {false,timeValid?DisplayReason::QuietHours:DisplayReason::UnknownTime};
  }
};
}
