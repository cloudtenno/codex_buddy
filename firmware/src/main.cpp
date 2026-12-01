#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <esp32-hal-ledc.h>
#include <sys/time.h>
#include <time.h>
#include <board.hpp>
#include <snapshot.hpp>
#include <network.hpp>
#include <ota.hpp>
#include <schedule_config.hpp>
#include <display_status.hpp>
const char* buddyImageMarker();

BuddyDisplay lcd;
lgfx::LGFX_Sprite strip(&lcd);
buddy::Motion motion;
buddy::Page received;
buddy::Snapshot usbSnapshot,wifiSnapshot;
buddy::Selector selector;buddy::Transport activeTransport=buddy::Transport::None;
WifiUpdate wifiState;uint32_t usbSnapshotCount=0,wifiSnapshotCount=0,wifiClockAt=0;
bool wifiClockValid=false;const char* clockSource="none";
String timezone="SGT-8";
buddy::QuietHours quietHours;
buddy::DisplaySchedule displaySchedule;
bool displayAwake=false,clockKnown=false,hasRenderedFrame=false,forceFull=true;
void publishDisplay(bool valid,buddy::DisplayReason reason){publishDisplayStatus({displayAwake,valid,quietHours,reason});}
uint8_t brightness=180,rotation=0;
uint32_t receivedAt=0,verifiedAge=100000,frameCount=0,fps=0;
uint32_t frameRenderUs=0;
uint32_t previewUntil=0,colourTestUntil=0;
buddy::State previewState=buddy::State::Idle;
char serialLine[4096];size_t serialLength=0;bool serialOverflow=false;
bool hasRequestId=false;uint32_t requestId=0;

void respond(JsonDocument& out){
  out["protocol"]=2;
  if(hasRequestId)out["request_id"]=requestId;
  serializeJson(out,Serial);Serial.println();
}
void reply(bool ok,const char* error=nullptr){
  JsonDocument out;out["ok"]=ok;if(error)out["error"]=error;respond(out);
}
void applyTimezone(){setenv("TZ",timezone.c_str(),1);tzset();}
void loadSettings(){
  Preferences p;p.begin("buddy",true);
  timezone=p.getString("timezone","SGT-8");brightness=p.getUChar("brightness",180);rotation=p.getUChar("rotation",0);
  quietHours.enabled=p.getBool("sleep_enabled",true);quietHours.start=p.getUShort("sleep_start",1095);quietHours.end=p.getUShort("sleep_end",540);p.end();
  if(!buddy::validQuietHours(quietHours))quietHours=buddy::QuietHours{};
  applyTimezone();
}
bool legacyKeys(){
  Preferences p;p.begin("buddy",true);
  bool present=p.isKey("ssid")||p.isKey("password")||p.isKey("url")||p.isKey("token");p.end();return present;
}
void updateSources(){
  WifiUpdate update;
  if(receiveNetwork(update)){
    wifiState=update;
    if(update.snapshot.valid&&update.received!=wifiSnapshotCount){
      wifiSnapshotCount=update.received;wifiSnapshot=update.snapshot;
      if(!wifiClockValid || uint32_t(millis()-wifiClockAt)>=60000){
        timezone=update.timezone;applyTimezone();
        struct timeval tv={time_t(update.epoch),0};clockKnown=settimeofday(&tv,nullptr)==0;
        wifiClockAt=millis();wifiClockValid=true;clockSource="wifi";
      }
    }
  }
  uint32_t now=millis();activeTransport=selector.select(now,wifiSnapshot,usbSnapshot,wifiState.streak);
  const auto& snapshot=activeTransport==buddy::Transport::Wifi?wifiSnapshot:
                       activeTransport==buddy::Transport::Usb?usbSnapshot:
                       wifiSnapshot.valid&&(!usbSnapshot.valid||uint32_t(now-wifiSnapshot.at)<uint32_t(now-usbSnapshot.at))?wifiSnapshot:usbSnapshot;
  received=snapshot.page;receivedAt=snapshot.at;verifiedAge=snapshot.age;
  if(activeTransport==buddy::Transport::None)received.reliable=false;
}
void serialRequest(){
  hasRequestId=false;
  JsonDocument doc;
  if(deserializeJson(doc,serialLine)){reply(false,"invalid_json");return;}
  if(doc["request_id"].is<uint32_t>()){requestId=doc["request_id"];hasRequestId=true;}
  if(!doc["protocol"].isNull() && doc["protocol"]!=2){reply(false,"unsupported_protocol");return;}
  String op=doc["op"]|"";
  if(op=="hello"){
    JsonDocument out;out["ok"]=true;out["firmware"]=BUDDY_FIRMWARE;out["max_line_bytes"]=4095;
    JsonArray caps=out["capabilities"].to<JsonArray>();
    for(const char* cap:{"snapshot","time_sync","configure","status","migrate_usb","wifi_configure","ota_configure"})caps.add(cap);
    out["legacy_wifi_keys_present"]=legacyKeys();respond(out);
  }else if(op=="configure"){
    String tz=doc["timezone"]|timezone;
    int b=doc["brightness"]|int(brightness),r=doc["rotation"]|int(rotation);
    if(tz.isEmpty()||tz.length()>80||tz.indexOf('\n')>=0||b<0||b>255||r<0||r>3){reply(false,"invalid_settings");return;}
    buddy::QuietHours nextQuiet;
    if(!decodeQuietHours(doc.as<JsonVariantConst>(),quietHours,nextQuiet)){reply(false,"invalid_schedule");return;}
    timezone=tz;brightness=b;rotation=r;quietHours=nextQuiet;applyTimezone();
    Preferences p;p.begin("buddy",false);p.putString("timezone",timezone);p.putUChar("brightness",brightness);p.putUChar("rotation",rotation);p.putBool("sleep_enabled",quietHours.enabled);p.putUShort("sleep_start",quietHours.start);p.putUShort("sleep_end",quietHours.end);p.end();
    lcd.waitDMA();if(displayAwake)lcd.setBrightness(brightness);lcd.setRotation(rotation);forceFull=true;reply(true);
  }else if(op=="time_sync"){
    if(!doc["epoch"].is<int64_t>()){reply(false,"invalid_time");return;}
    int64_t epoch=doc["epoch"];
    if(epoch<1577836800LL||epoch>4102444800LL){reply(false,"invalid_time");return;}
    struct timeval tv={time_t(epoch),0};clockKnown=settimeofday(&tv,nullptr)==0;clockSource="usb";reply(clockKnown);
  }else if(op=="migrate_usb"){
    if(!receivedAt){reply(false,"snapshot_required");return;}
    Preferences p;p.begin("buddy",false);
    for(const char* key:{"ssid","password","url","token"})p.remove(key);
    p.end();reply(true);
  }else if(op=="status"){
    JsonDocument out;out["ok"]=true;out["firmware"]=BUDDY_FIRMWARE;out["transport"]=activeTransport==buddy::Transport::Wifi?"wifi":activeTransport==buddy::Transport::Usb?"usb":"none";
    out["usb_snapshot_count"]=usbSnapshotCount;out["wifi_snapshot_count"]=wifiSnapshotCount;
    out["usb_age_ms"]=usbSnapshot.valid?uint32_t(millis()-usbSnapshot.at):UINT32_MAX;
    out["wifi_age_ms"]=wifiSnapshot.valid?uint32_t(millis()-wifiSnapshot.at):UINT32_MAX;
    out["wifi"]["associated"]=wifiState.associated;out["wifi"]["ip"]=wifiState.ip;
    out["wifi"]["enabled"]=wifiState.enabled;out["wifi"]["station_status"]=wifiState.status;
    out["wifi"]["rssi"]=wifiState.rssi;out["wifi"]["http_status"]=wifiState.http;
    out["wifi"]["success_streak"]=wifiState.streak;out["clock_source"]=clockSource;
    displayStatus(out["display"].to<JsonObject>());out["brightness"]=brightness;out["backlight_duty"]=ledcRead(3);out["rendered_frame"]=hasRenderedFrame;
    out["wifi_icon"]=activeTransport==buddy::Transport::Wifi;
    out["ota"]["state"]=wifiState.otaState;out["ota"]["sequence"]=wifiState.otaSequence;
    out["ota"]["slot"]=wifiState.otaSlot;
    out["free_heap"]=ESP.getFreeHeap();out["minimum_heap"]=ESP.getMinFreeHeap();out["fps"]=fps;out["uptime_ms"]=millis();
    out["frame_render_us"]=frameRenderUs;
    bool fresh=receivedAt && uint64_t(uint32_t(millis()-receivedAt))+verifiedAge<10000;
    out["monitor_connected"]=received.reliable&&fresh;out["total_sessions"]=received.total;
    out["page"]=received.page;out["page_count"]=received.pages;
    static const char* names[]={"idle","completed","working","waiting_input","unknown"};
    out["state"]=names[(int)((received.reliable&&fresh)?received.state:buddy::State::Unknown)];
    out["working_sessions"]=(received.reliable&&fresh)?received.working:0;
    out["working_face"]=(received.reliable&&fresh&&received.state==buddy::State::Working)?buddy::workingTier(received.working):0;
    out["idle_gesture"]=buddy::gestureName(motion.gesture(millis()));
    out["attention"]=buddy::attentionName(received.reliable&&fresh?buddy::effectiveAttention(received):buddy::Attention::None);
    out["preview_active"]=int32_t(previewUntil-millis())>0;
    static const char* activities[]={"busy","thinking","tools","replying"};
    out["activity"]=activities[int(received.reliable&&fresh?received.activity:buddy::Activity::Busy)];
    bool quotaFresh=receivedAt&&uint32_t(millis()-receivedAt)<received.quotaValidFor;
    out["weekly_usage"]["available"]=received.quotaAvailable&&quotaFresh;
    if(received.quotaAvailable&&quotaFresh)out["weekly_usage"]["remaining_percent"]=received.remainingPercent;
    time_t now=time(nullptr);out["clock_synced"]=clockKnown&&now>=1577836800;out["epoch"]=int64_t(now);out["timezone"]=timezone;
    char clock[13]="";if(now>=1577836800){struct tm t;localtime_r(&now,&t);strftime(clock,sizeof(clock),"%m/%d  %H:%M",&t);}out["clock"]=clock;
    out["legacy_wifi_keys_present"]=legacyKeys();respond(out);
  }else if(op=="preview"){
    previewState=buddy::parseState(doc["state"]|"unknown");
    uint32_t duration=doc["duration_ms"]|10000;previewUntil=millis()+std::min<uint32_t>(60000,duration);reply(true);
  }else if(op=="lcd_test"){
    colourTestUntil=millis()+60000;forceFull=true;reply(true);
  }else if(op=="wifi_configure"){
    if(configureNetwork(doc))reply(true);else reply(false,"invalid_wifi_settings");
  }else if(op=="ota_configure"){
    bool ok=otaConfigure(doc);reply(ok);if(ok){lcd.waitDMA();delay(150);ESP.restart();}
  }else if(op=="snapshot"){
    JsonDocument snapshot;snapshot.set(doc["snapshot"]);buddy::Page page;uint32_t age;
    if(decode(snapshot,page,age)){usbSnapshot.page=page;usbSnapshot.at=millis();usbSnapshot.age=age;usbSnapshot.valid=true;usbSnapshotCount++;updateSources();reply(true);}
    else reply(false,"invalid_snapshot");
  }else reply(false,"unknown_operation");
}
void serviceSerial(){
  int budget=128;
  while(Serial.available()&&budget-->0){
    char ch=Serial.read();
    if(ch=='\n'){
      if(!serialOverflow){serialLine[serialLength]=0;serialRequest();}
      else{hasRequestId=false;reply(false,"line_too_long");}
      serialLength=0;serialOverflow=false;memset(serialLine,0,sizeof(serialLine));
    }else if(ch!='\r'){
      if(serialLength<sizeof(serialLine)-1)serialLine[serialLength++]=ch;else serialOverflow=true;
    }
  }
}
void setup(){
  Serial.setRxBufferSize(4096);Serial.begin(115200);
  otaInit();loadSettings();lcd.setBrightness(0);lcd.init();lcd.setRotation(rotation);lcd.fillScreen(0);
  strip.setColorDepth(16);
  if(!strip.createSprite(240,24)){Serial.println("{\"error\":\"graphics_allocation\"}");for(;;)delay(1000);}
  // A real, complete frame with backlight off also satisfies OTA render health.
  lcd.startWrite();
  for(int band=0;band<10;band++){lcd.waitDMA();buddy::render(strip,band*24,received,motion,millis(),"");strip.pushSprite(0,band*24);}
  lcd.endWrite();lcd.waitDMA();hasRenderedFrame=true;lcd.sleep();publishDisplay(false,buddy::DisplayReason::UnknownTime);
  motion.rng=esp_random();
  if(!startNetwork())Serial.println("{\"error\":\"network_allocation\"}");
  Serial.printf("{\"boot\":\"%s\",\"protocol\":2,\"image\":\"%s\"}\n",BUDDY_FIRMWARE,buddyImageMarker());
}
void loop(){
  updateSources();serviceSerial();static uint32_t next=0,slow=0,dots=0,lastFps=0;static bool wasColourTest=false;
  uint32_t now=millis();
  otaHealth(hasRenderedFrame,wifiSnapshotCount>0);
  time_t epoch=time(nullptr);struct tm local{};
  bool timeValid=clockKnown&&epoch>=1577836800&&localtime_r(&epoch,&local);
  bool fresh=received.reliable&&receivedAt&&uint64_t(uint32_t(now-receivedAt))+verifiedAge<10000;
  auto decision=displaySchedule.tick(quietHours,now,timeValid,local.tm_hour*3600+local.tm_min*60+local.tm_sec,received.state,fresh);
  if(!decision.awake&&displayAwake){lcd.waitDMA();lcd.sleep();displayAwake=false;forceFull=true;}
  publishDisplay(timeValid,decision.reason);
  if(uint32_t(now-lastFps)>=1000){fps=frameCount;frameCount=0;lastFps=now;}
  if(!decision.awake||int32_t(now-next)<0){delay(1);return;}next=now+83;
  bool waking=!displayAwake;
  if(waking){lcd.waitDMA();lcd.setBrightness(0);lcd.wakeup();forceFull=true;}
  buddy::Page page=received;page.wifiConnected=activeTransport==buddy::Transport::Wifi;
  if(!receivedAt||uint32_t(now-receivedAt)>=page.quotaValidFor)page.quotaAvailable=false;
  if(!fresh)page.reliable=false;
  if(int32_t(previewUntil-now)>0){page.reliable=true;page.state=previewState;page.total=12;page.working=previewState==buddy::State::Working?1:0;for(int i=0;i<24;i++){page.occupied[i]=i<12;page.dots[i]=previewState;}}
#ifdef BUDDY_DISPLAY_TEST
  page.reliable=true;page.state=buddy::State((now/6000)%5);page.total=24;
  for(int i=0;i<24;i++){page.occupied[i]=true;page.dots[i]=buddy::State(i%5);}
#endif
  motion.tick(now,page.reliable?page.state:buddy::State::Unknown,page.reliable);
  char clock[13]="";if(timeValid)strftime(clock,sizeof(clock),"%m/%d  %H:%M",&local);
  bool colourTest=int32_t(colourTestUntil-now)>0;
  if(colourTest!=wasColourTest){forceFull=true;wasColourTest=colourTest;}
  bool redrawDots=forceFull||int32_t(now-dots)>=0,redrawSlow=forceFull||int32_t(now-slow)>=0;
  uint32_t frameStart=micros();lcd.startWrite();
  if(colourTest){
    if(forceFull){lcd.fillRect(0,0,80,240,buddy::rgb(255,0,0));lcd.fillRect(80,0,80,240,buddy::rgb(0,255,0));lcd.fillRect(160,0,80,240,buddy::rgb(0,0,255));}
  }else for(int band=0;band<10;band++){
    if((band<1||band>7)&&!redrawSlow)continue;
    if((band==1||band==2)&&!redrawDots)continue;
    lcd.waitDMA();buddy::render(strip,band*24,page,motion,now,clock);strip.pushSprite(0,band*24);
  }
  lcd.endWrite();
  if(waking){lcd.waitDMA();lcd.setBrightness(brightness);displayAwake=true;publishDisplay(timeValid,decision.reason);}
  hasRenderedFrame=true;frameCount++;forceFull=false;frameRenderUs=uint32_t(micros()-frameStart);
  if(redrawDots)dots=now+250;if(redrawSlow)slow=now+500;
}
