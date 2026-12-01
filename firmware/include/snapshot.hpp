#pragma once
#include <ArduinoJson.h>
#include <buddy_face.hpp>
inline bool decode(JsonDocument& doc,buddy::Page& page,uint32_t& age){
  if(doc["version"]!=1||!doc["monitor_connected"].is<bool>()||!doc["sessions"].is<JsonArray>()||!doc["page_count"].is<uint32_t>()||!doc["page"].is<uint32_t>()||!doc["total_sessions"].is<uint32_t>()||!doc["state"].is<const char*>())return false;
  page.pages=doc["page_count"];page.page=doc["page"];page.total=doc["total_sessions"];
  if(!page.pages||page.page>=page.pages||doc["sessions"].size()>24)return false;
  page.reliable=doc["monitor_connected"];page.state=buddy::parseState(doc["state"]);
  if(!doc["counts"].is<JsonObject>())return false;
  const char* stateNames[]={"completed","working","waiting_input","unknown"};
  uint32_t counts[4]={};uint64_t sum=0;
  for(int i=0;i<4;i++){
    if(!doc["counts"][stateNames[i]].is<uint32_t>())return false;
    counts[i]=doc["counts"][stateNames[i]];sum+=counts[i];
  }
  if(sum!=page.total || uint64_t(page.total)>uint64_t(page.pages)*24)return false;
  page.working=counts[1];  // Global grouped-chat count, including off-page sessions.
  buddy::State expected=counts[2]?buddy::State::Waiting:counts[1]?buddy::State::Working:counts[3]?buddy::State::Unknown:counts[0]?buddy::State::Completed:buddy::State::Idle;
  if(page.reliable&&expected!=page.state)return false;
  if(page.reliable&&!doc["verified_age_ms"].is<uint32_t>())return false;
  age=doc["verified_age_ms"]|100000u;
  page.activity=buddy::parseActivity(doc["activity"]|"busy");
  page.attention=buddy::parseAttention(doc["attention"]|"unknown");
  auto usage=doc["weekly_usage"];
  if(usage["available"].is<bool>() && usage["available"]==true &&
     usage["remaining_percent"].is<float>() && usage["valid_for_ms"].is<uint32_t>()){
    float remaining=usage["remaining_percent"];uint32_t valid=usage["valid_for_ms"];
    if(std::isfinite(remaining)&&remaining>=0&&remaining<=100&&valid>0&&valid<=300000){
      page.quotaAvailable=true;page.remainingPercent=remaining;page.quotaValidFor=valid;
    }
  }
  page.hasAttention=doc["has_attention"]|false;page.nextAttention=doc["next_attention_page"]|0u;
  if(page.nextAttention>=page.pages)return false;
  uint32_t pageCounts[4]={};
  for(JsonObject entry:doc["sessions"].as<JsonArray>()){
    if(!entry["slot"].is<int>()||!entry["id"].is<const char*>()||!entry["state"].is<const char*>())return false;
    int slot=entry["slot"];if(slot<0||slot>=24||page.occupied[slot])return false;
    const char* value=entry["state"];int type=-1;
    for(int i=0;i<4;i++)if(!strcmp(value,stateNames[i]))type=i;
    if(type<0||++pageCounts[type]>counts[type])return false;
    page.occupied[slot]=true;page.dots[slot]=buddy::parseState(value);
  }
  return true;
}
