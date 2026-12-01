#pragma once
#include <ArduinoJson.h>
#include <network.hpp>
#ifndef BUDDY_VERSION
#define BUDDY_VERSION "0.8.0"
#endif
#define BUDDY_FIRMWARE "codex-buddy-" BUDDY_VERSION
void otaInit();
bool otaConfigure(JsonDocument& doc);
void otaHealth(bool rendered,bool wifiReceived);
void otaOffer(JsonVariantConst offer,const WifiConfig& config);
void otaTelemetry(const WifiConfig& config,bool wifiIcon);
void otaStatus(JsonObject out);
