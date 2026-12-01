// Arduino-ESP32 3.3.12: WiFi station + HTTPClient, isolated from LCD/Serial.
// https://docs.espressif.com/projects/arduino-esp32/en/latest/api/wifi.html
#include <network.hpp>
#include <ota.hpp>
#include <snapshot.hpp>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
static QueueHandle_t configQueue=nullptr,updateQueue=nullptr;
static void load(WifiConfig& c){
  Preferences p;p.begin("buddy_wifi",true);c.enabled=p.getBool("enabled",false);
  p.getString("ssid",c.ssid,sizeof(c.ssid));p.getString("password",c.password,sizeof(c.password));
  p.getString("url",c.url,sizeof(c.url));p.getString("token",c.token,sizeof(c.token));p.end();
}
bool configureNetwork(JsonDocument& doc){
  WifiConfig c;
  const char* ssid=doc["ssid"]|"",*password=doc["password"]|"",*url=doc["url"]|"",*token=doc["token"]|"";
  if(!*ssid||strlen(ssid)>32||(strlen(password)>0&&strlen(password)<8)||strlen(password)>64||strlen(url)>191||strlen(token)<32||strlen(token)>96)return false;
  if(!doc["enabled"].isNull()&&!doc["enabled"].is<bool>())return false;
  String u(url);if(!u.startsWith("http://")||u.indexOf('?')>=0||u.indexOf('@')>=0||u.indexOf('\n')>=0||String(token).indexOf('\n')>=0||String(token).indexOf('\r')>=0)return false;
  c.enabled=doc["enabled"]|true;strlcpy(c.ssid,ssid,sizeof(c.ssid));strlcpy(c.password,password,sizeof(c.password));
  strlcpy(c.url,url,sizeof(c.url));strlcpy(c.token,token,sizeof(c.token));
  Preferences p;p.begin("buddy_wifi",false);p.putBool("enabled",c.enabled);p.putString("ssid",c.ssid);p.putString("password",c.password);p.putString("url",c.url);p.putString("token",c.token);p.end();
  return configQueue&&xQueueOverwrite(configQueue,&c)==pdPASS;
}
static void worker(void*){
  WifiConfig config;WifiUpdate result;load(config);bool changed=true;
  uint32_t nextPoll=0,lastBegin=0,nextPage=0,page=0,normalPage=0;bool alertTurn=false;
  // Fixed response buffer bounds network memory regardless of malformed responses.
  char* body=new char[8193];
  WiFi.persistent(false);WiFi.setAutoReconnect(true);
  for(;;){
    WifiConfig next;
    if(xQueueReceive(configQueue,&next,0)==pdPASS){config=next;changed=true;}
    uint32_t now=millis();
    if(changed){
      WiFi.disconnect(true,false);uint32_t count=result.received;result=WifiUpdate{};result.received=count;result.http=0;
      if(config.enabled){WiFi.mode(WIFI_STA);WiFi.begin(config.ssid,config.password);lastBegin=now;}
      changed=false;nextPoll=now;nextPage=now+5000;page=normalPage=0;
    }
    result.enabled=config.enabled;result.status=int(WiFi.status());
    result.associated=config.enabled&&result.status==WL_CONNECTED;
    if(result.associated){
      strlcpy(result.ip,WiFi.localIP().toString().c_str(),sizeof(result.ip));result.rssi=WiFi.RSSI();
      if(int32_t(now-nextPoll)>=0){
        if(int32_t(now-nextPage)>=0){
          const auto& p=result.snapshot.page;
          if(p.hasAttention&&alertTurn)page=p.nextAttention;
          else{normalPage=(normalPage+1)%std::max(1u,unsigned(p.pages));page=normalPage;}
          alertTurn=!alertTurn;nextPage=now+5000;
        }
        uint32_t began=millis();
        NetworkClient client;HTTPClient http;http.setConnectTimeout(1200);http.setTimeout(1200);http.setReuse(false);
        bool valid=false;JsonDocument offer;
        if(http.begin(client,String(config.url)+"?page="+page)){
          http.addHeader("Authorization",String("Bearer ")+config.token);
          result.http=http.GET();int length=http.getSize();
          if(result.http==200 && length>0 && length<=8192){
            size_t got=http.getStream().readBytes(body,length);body[got]=0;
            JsonDocument doc;
            if(got==size_t(length)&&!deserializeJson(doc,body,got)&&doc["version"]==1&&doc["snapshot"].is<JsonObject>()&&doc["epoch"].is<int64_t>()&&doc["timezone"].is<const char*>()){
              JsonDocument snapshot;snapshot.set(doc["snapshot"]);buddy::Page parsed;uint32_t age;
              int64_t epoch=doc["epoch"];const char* zone=doc["timezone"];
              if(epoch>=1577836800LL&&epoch<=4102444800LL&&strlen(zone)>0&&strlen(zone)<=80&&!strchr(zone,'\n')&&decode(snapshot,parsed,age)){
                result.snapshot.page=parsed;result.snapshot.age=std::min<uint64_t>(UINT32_MAX,uint64_t(age)+millis()-began);
                result.snapshot.at=millis();result.snapshot.valid=true;
                result.epoch=epoch;strlcpy(result.timezone,zone,sizeof(result.timezone));
                offer.set(doc["ota"]);result.received++;result.streak=std::min<uint32_t>(2,result.streak+1);valid=true;
              }
            }
          }
          http.end();
        }
        if(!valid)result.streak=0;
        xQueueOverwrite(updateQueue,&result);
        if(valid){otaTelemetry(config,result.streak>=2);otaOffer(offer.as<JsonVariantConst>(),config);}
        JsonDocument ota;otaStatus(ota.to<JsonObject>());
        strlcpy(result.otaState,ota["ota_state"]|"",sizeof(result.otaState));
        strlcpy(result.otaSlot,ota["slot"]|"",sizeof(result.otaSlot));result.otaSequence=ota["ota_sequence"]|0u;
        nextPoll=millis()+2000;
      }
    }else{
      result.ip[0]=0;result.streak=0;
      if(config.enabled&&uint32_t(now-lastBegin)>=15000){WiFi.begin(config.ssid,config.password);lastBegin=now;}
    }
    xQueueOverwrite(updateQueue,&result);
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}
bool startNetwork(){
  configQueue=xQueueCreate(1,sizeof(WifiConfig));updateQueue=xQueueCreate(1,sizeof(WifiUpdate));
  return configQueue&&updateQueue&&xTaskCreate(worker,"buddy_wifi",12288,nullptr,1,nullptr)==pdPASS;
}
bool receiveNetwork(WifiUpdate& value){return updateQueue&&xQueueReceive(updateQueue,&value,0)==pdPASS;}
