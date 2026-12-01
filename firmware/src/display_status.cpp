#include <display_status.hpp>
#include <freertos/FreeRTOS.h>
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static DisplayStatus status;
void publishDisplayStatus(const DisplayStatus& value){portENTER_CRITICAL(&lock);status=value;portEXIT_CRITICAL(&lock);}
void displayStatus(JsonObject out){
  portENTER_CRITICAL(&lock);DisplayStatus copy=status;portEXIT_CRITICAL(&lock);
  out["awake"]=copy.awake;out["reason"]=buddy::displayReason(copy.reason);out["time_valid"]=copy.timeValid;
  out["schedule_enabled"]=copy.settings.enabled;char text[6];
  buddy::formatClockMinute(copy.settings.start,text);out["quiet_start"]=text;
  buddy::formatClockMinute(copy.settings.end,text);out["quiet_end"]=text;
}
