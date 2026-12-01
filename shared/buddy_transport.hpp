#pragma once
#include <buddy_face.hpp>
namespace buddy {
struct Snapshot {
  Page page;uint32_t at=0,age=100000;bool valid=false;
  bool linkFresh(uint32_t now,uint32_t limit)const{return valid&&uint32_t(now-at)<limit;}
  Page display(uint32_t now)const{
    Page p=page;uint32_t elapsed=now-at;
    if(!valid||uint64_t(elapsed)+age>=10000)p.reliable=false;
    if(!valid||elapsed>=p.quotaValidFor)p.quotaAvailable=false;
    return p;
  }
};
enum class Transport { None, Usb, Wifi };
struct Selector {
  bool wifiActive=false;
  Transport select(uint32_t now,const Snapshot& wifi,const Snapshot& usb,uint32_t streak){
    bool fresh=wifi.linkFresh(now,6000);
    if(wifiActive&&!fresh)wifiActive=false;
    if(!wifiActive&&fresh&&streak>=2)wifiActive=true;
    if(wifiActive)return Transport::Wifi;
    return usb.linkFresh(now,10000)?Transport::Usb:Transport::None;
  }
};
}
