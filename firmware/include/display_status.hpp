#pragma once
#include <ArduinoJson.h>
#include <buddy_schedule.hpp>
struct DisplayStatus {bool awake=false,timeValid=false;buddy::QuietHours settings;buddy::DisplayReason reason=buddy::DisplayReason::UnknownTime;};
void publishDisplayStatus(const DisplayStatus& value);
void displayStatus(JsonObject out);
