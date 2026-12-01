#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>
#include <buddy_transport.hpp>
struct WifiConfig {bool enabled=false;char ssid[33]{},password[65]{},url[192]{},token[97]{};};
struct WifiUpdate {
  buddy::Snapshot snapshot;
  bool enabled=false,associated=false;char ip[16]{};int rssi=0,http=0,status=0;
  char otaState[24]{},otaSlot[12]{};uint32_t otaSequence=0;
  uint32_t streak=0,received=0;int64_t epoch=0;char timezone[81]{};
};
bool startNetwork();
bool configureNetwork(JsonDocument& doc);
bool receiveNetwork(WifiUpdate& update);
