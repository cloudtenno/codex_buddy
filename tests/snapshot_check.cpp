#include <snapshot.hpp>
#include <schedule_config.hpp>
#include <cassert>
#include <iostream>
int main(){
  buddy::QuietHours current,next;
  JsonDocument settings;
  settings["quiet_start"]="20:30";settings["quiet_end"]="08:00";settings["schedule_enabled"]=false;
  assert(decodeQuietHours(settings.as<JsonVariantConst>(),current,next));assert(!next.enabled&&next.start==1230&&next.end==480);
  for(const char* invalid:{"24:00","9:00","08:99","08:00x"}){settings["quiet_end"]=invalid;assert(!decodeQuietHours(settings.as<JsonVariantConst>(),current,next));}
  settings["quiet_end"]="20:30";assert(!decodeQuietHours(settings.as<JsonVariantConst>(),current,next));
  settings["quiet_end"]="08:00";settings["schedule_enabled"]=1;assert(!decodeQuietHours(settings.as<JsonVariantConst>(),current,next));
  JsonDocument doc;
  auto error=deserializeJson(doc,R"({"version":1,"monitor_connected":true,"verified_age_ms":0,"state":"working","counts":{"working":1,"waiting_input":0,"completed":0,"unknown":0},"total_sessions":1,"page":0,"page_count":1,"sessions":[{"id":"a","slot":0,"state":"working"}]})");
  assert(!error);
  uint32_t age;
  buddy::Page old;assert(decode(doc,old,age));assert(old.activity==buddy::Activity::Busy&&!old.quotaAvailable&&old.working==1);
  doc["activity"]="replying";
  doc["weekly_usage"]["available"]=true;
  doc["weekly_usage"]["remaining_percent"]=74;
  doc["weekly_usage"]["valid_for_ms"]=300000;
  buddy::Page page;assert(decode(doc,page,age));
  assert(page.quotaAvailable&&page.remainingPercent==74&&page.activity==buddy::Activity::Replying);
  for(float bad:{-1.f,101.f}){
    doc["weekly_usage"]["remaining_percent"]=bad;buddy::Page p;
    assert(decode(doc,p,age)&&!p.quotaAvailable);
  }
  doc["weekly_usage"]["remaining_percent"]=0;
  for(int valid:{0,-1,300001}){
    doc["weekly_usage"]["valid_for_ms"]=valid;buddy::Page p;
    assert(decode(doc,p,age)&&!p.quotaAvailable);
  }
  doc["weekly_usage"]["valid_for_ms"]=1000;buddy::Page zero;
  assert(decode(doc,zero,age)&&zero.quotaAvailable&&zero.remainingPercent==0);
  doc["activity"]="invalid";buddy::Page fallback;assert(decode(doc,fallback,age)&&fallback.activity==buddy::Activity::Busy);
  // Off-page work must determine the face, not the visible row of completed dots.
  doc["counts"]["working"]=6;doc["counts"]["completed"]=34;
  doc["total_sessions"]=40;doc["page_count"]=2;doc["page"]=0;
  doc["sessions"][0]["state"]="completed";
  buddy::Page hidden;assert(decode(doc,hidden,age));
  assert(hidden.working==6&&buddy::workingTier(hidden.working)==6);
  doc["state"]="waiting_input";doc["counts"]["working"]=0;doc["counts"]["completed"]=0;doc["counts"]["waiting_input"]=40;
  doc["sessions"][0]["state"]="waiting_input";
  for(const char* kind:{"question","approval","unknown","invalid","none"}){
    doc["attention"]=kind;buddy::Page p;assert(decode(doc,p,age));
    const char* expected=!strcmp(kind,"question")?"question":!strcmp(kind,"approval")?"approval":"unknown";
    assert(!strcmp(buddy::attentionName(buddy::effectiveAttention(p)),expected));
  }
  doc.remove("attention");buddy::Page legacyWait;assert(decode(doc,legacyWait,age));
  assert(buddy::effectiveAttention(legacyWait)==buddy::Attention::Unknown);
  doc["attention"]="approval";doc["monitor_connected"]=false;buddy::Page stale;
  assert(decode(doc,stale,age)&&buddy::effectiveAttention(stale)==buddy::Attention::None);
  std::cout<<"Firmware accepts legacy snapshots, rejects invalid allowance metadata and preserves zero remaining\n";
}
