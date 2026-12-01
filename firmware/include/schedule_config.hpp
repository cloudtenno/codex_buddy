#pragma once
#include <ArduinoJson.h>
#include <buddy_schedule.hpp>
inline bool decodeQuietHours(JsonVariantConst doc,const buddy::QuietHours& current,buddy::QuietHours& next){
  next=current;
  if(!doc["schedule_enabled"].isNull()){
    if(!doc["schedule_enabled"].is<bool>())return false;next.enabled=doc["schedule_enabled"].as<bool>();
  }
  for(const char* name:{"quiet_start","quiet_end"})if(!doc[name].isNull()){
    if(!doc[name].is<const char*>())return false;
    uint16_t minute;if(!buddy::parseClockMinute(doc[name].as<const char*>(),minute))return false;
    if(!strcmp(name,"quiet_start"))next.start=minute;else next.end=minute;
  }
  return buddy::validQuietHours(next);
}
