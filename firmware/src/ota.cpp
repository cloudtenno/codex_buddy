// ESP-IDF 5.5 OTA inactive slot + deferred application verification.
// https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/api-reference/system/ota.html
#include <ota.hpp>
#include <display_status.hpp>
#include <buddy_ota.hpp>
#include <Preferences.h>
#include <HTTPClient.h>
#include <Update.h>
#include <esp_ota_ops.h>
#include <mbedtls/md.h>
#include <atomic>
static std::atomic<bool> pending{false};
static uint32_t lastSequence=0,bytes=0,total=0;static String state="idle",error="";
struct OtaRecord {uint32_t sequence=0;char target[12]{};uint8_t stage=0;};
static bool saveRecord(Preferences& p,uint32_t sequence,const char* target,uint8_t stage){
  OtaRecord r;r.sequence=sequence;r.stage=stage;strlcpy(r.target,target,sizeof(r.target));
  return p.putBytes("record",&r,sizeof(r))==sizeof(r);
}
static char otaKey[65]{};static uint32_t bootAt=0;static bool sawFrame=false,sawWifi=false;
// Referenced from the boot message, so the linker retains the family/version marker.
const char* buddyImageMarker(){return "BUDDY_IMAGE|esp32-2424s012n-i|" BUDDY_VERSION "|";}
extern "C" bool verifyRollbackLater(){return true;}
static bool keyBytes(uint8_t* key){
  if(!buddy::hex64(otaKey))return false;
  for(int i=0;i<32;i++){char pair[3]={otaKey[2*i],otaKey[2*i+1],0};key[i]=strtoul(pair,nullptr,16);}return true;
}
static String sign(const char* text){
  uint8_t key[32],hash[32];if(!keyBytes(key))return "";
  int result=mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),key,32,(const uint8_t*)text,strlen(text),hash);
  memset(key,0,sizeof(key));if(result)return "";
  char hex[65];for(int i=0;i<32;i++)snprintf(hex+2*i,3,"%02x",hash[i]);return String(hex);
}
void otaInit(){
  Preferences p;p.begin("buddy_ota",true);p.getString("key",otaKey,sizeof(otaKey));lastSequence=p.getUInt("sequence",0);
  bool attempted=p.getBool("activated",false);String target=p.getString("target","");uint8_t stage=attempted?2:0;
  OtaRecord record;if(p.getBytesLength("record")==sizeof(record)&&p.getBytes("record",&record,sizeof(record))==sizeof(record)){
    record.target[sizeof(record.target)-1]=0;lastSequence=record.sequence;target=record.target;stage=record.stage;
  }p.end();
  const auto* running=esp_ota_get_running_partition();esp_ota_img_states_t status;
  pending=esp_ota_get_state_partition(running,&status)==ESP_OK&&status==ESP_OTA_IMG_PENDING_VERIFY;
  state=buddy::bootOutcome(stage,target==running->label,pending,lastSequence);bootAt=millis();
}
bool otaConfigure(JsonDocument& doc){
  const char* key=doc["key"]|"";if(!buddy::hex64(key))return false;
  Preferences p;if(!p.begin("buddy_ota",false))return false;
  bool ok=p.putString("key",key)==64;p.end();
  // Setup is followed by reboot; the network task never sees partially replaced key bytes.
  return ok;
}
void otaHealth(bool rendered,bool wifiReceived){
  if(!pending)return;sawFrame|=rendered;sawWifi|=wifiReceived;
#ifdef BUDDY_OTA_FAIL_VERIFY
  if(millis()-bootAt>10000)esp_ota_mark_app_invalid_rollback_and_reboot();
#else
  if(sawFrame&&sawWifi){
    Preferences p;bool saved=p.begin("buddy_ota",false)&&saveRecord(p,lastSequence,esp_ota_get_running_partition()->label,2);p.end();
    if(saved&&esp_ota_mark_app_valid_cancel_rollback()==ESP_OK)pending=false;
    else if(millis()-bootAt>60000)esp_ota_mark_app_invalid_rollback_and_reboot();
  }else if(millis()-bootAt>60000)esp_ota_mark_app_invalid_rollback_and_reboot();
#endif
}
static String baseUrl(const WifiConfig& c){String u=c.url;int slash=u.indexOf('/',7);return slash<0?u:u.substring(0,slash);}
void otaStatus(JsonObject out){
  out["firmware"]=BUDDY_FIRMWARE;out["slot"]=esp_ota_get_running_partition()->label;
  out["ota_state"]=state=="verifying"&&!pending?"verified":state;
  out["ota_sequence"]=lastSequence;out["ota_bytes"]=bytes;out["ota_size"]=total;out["ota_error"]=error;
  out["boot_pending"]=pending.load();out["uptime_ms"]=millis();
}
void otaTelemetry(const WifiConfig& config,bool wifiIcon){
  if(!otaKey[0])return;
  JsonDocument doc;otaStatus(doc.to<JsonObject>());doc["wifi_icon"]=wifiIcon;
  displayStatus(doc["display"].to<JsonObject>());
  String payload;serializeJson(doc,payload);String mac=sign(payload.c_str());if(mac.isEmpty())return;
  JsonDocument envelope;envelope["payload"]=payload;envelope["mac"]=mac;String body;serializeJson(envelope,body);
  NetworkClient client;HTTPClient http;http.setConnectTimeout(1200);http.setTimeout(1200);http.setReuse(false);
  if(http.begin(client,baseUrl(config)+"/api/v1/telemetry")){
    http.addHeader("Authorization",String("Bearer ")+config.token);http.addHeader("Content-Type","application/json");http.POST(body);http.end();
  }
}
void otaOffer(JsonVariantConst offer,const WifiConfig& config){
  if(offer.isNull()||pending||!otaKey[0]||!offer["sequence"].is<uint32_t>()||!offer["size"].is<uint32_t>())return;
  buddy::OtaManifest m;m.sequence=offer["sequence"];m.size=offer["size"];
  const char *version=offer["version"]|"",*hash=offer["sha256"]|"",*mac=offer["mac"]|"";
  if(strlen(version)>=sizeof(m.version)||strlen(hash)!=64||strlen(mac)!=64)return;
  strlcpy(m.version,version,sizeof(m.version));strlcpy(m.sha256,hash,sizeof(m.sha256));strlcpy(m.mac,mac,sizeof(m.mac));
  const auto* slot=esp_ota_get_next_update_partition(nullptr);
  if(!slot||!buddy::validManifest(m,lastSequence,slot->size)||strcmp(offer["board"]|"","esp32-2424s012n-i"))return;
  char canonical[300];if(!buddy::manifestPayload(m,canonical,sizeof(canonical)))return;
  String signature=sign(canonical);if(signature.length()!=64)return;uint8_t difference=0;for(int i=0;i<64;i++)difference|=signature[i]^m.mac[i];
  if(difference)return;
  Preferences prefs;if(!prefs.begin("buddy_ota",false))return;
  if(!saveRecord(prefs,m.sequence,slot->label,1)){prefs.end();return;}
  lastSequence=m.sequence;state="downloading";error="";bytes=0;total=m.size;
  otaTelemetry(config,true);
  NetworkClient client;HTTPClient http;http.setConnectTimeout(2500);http.setTimeout(3000);http.setReuse(false);
  String url=baseUrl(config)+"/api/v1/ota/image/"+m.sequence;
  bool ok=false,begun=false;uint8_t buffer[1024];
  if(http.begin(client,url)){
    http.addHeader("Authorization",String("Bearer ")+config.token);
    if(http.GET()==200&&http.getSize()==int(m.size)){
      uint32_t lastData=millis(),started=millis(),lastReport=millis();
      while(bytes<m.size&&uint32_t(millis()-lastData)<5000&&uint32_t(millis()-started)<120000){
        size_t n=http.getStream().readBytes(buffer,std::min<size_t>(sizeof(buffer),m.size-bytes));
        if(!n){vTaskDelay(1);continue;}
        if(!begun){
          if(!buddy::validImageHeader(buffer,n)){error="wrong_chip";break;}
          begun=Update.begin(m.size,U_FLASH);if(!begun||!Update.setSHA256(m.sha256)){error="update_begin";break;}
        }
        if(Update.write(buffer,n)!=n){error="flash_write";break;}
        bytes+=n;lastData=millis();
        if(millis()-lastReport>=3000){otaTelemetry(config,true);lastReport=millis();}
        vTaskDelay(pdMS_TO_TICKS(1));
      }
      ok=bytes==m.size&&Update.end();
    }else error="download_response";
    http.end();
  }
  if(!ok){if(begun)Update.abort();if(error.isEmpty())error="download_or_hash";state="failed";saveRecord(prefs,lastSequence,slot->label,3);prefs.end();otaTelemetry(config,true);return;}
  // Persist activation before reboot; if NVS fails, keep the current boot selection.
  if(!saveRecord(prefs,lastSequence,slot->label,2)){
    esp_ota_set_boot_partition(esp_ota_get_running_partition());prefs.end();state="failed";error="activation_metadata";otaTelemetry(config,true);return;
  }
  prefs.end();state="rebooting";otaTelemetry(config,true);delay(100);ESP.restart();
}
