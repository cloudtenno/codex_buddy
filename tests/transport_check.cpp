#include <buddy_transport.hpp>
#include <cassert>
#include <iostream>
int main(){
 buddy::Selector s;buddy::Snapshot wifi,usb;usb.valid=true;usb.at=100;
 assert(s.select(100,wifi,usb,0)==buddy::Transport::Usb);
 wifi.valid=true;wifi.at=200;
 assert(s.select(200,wifi,usb,1)==buddy::Transport::Usb);
 assert(s.select(200,wifi,usb,2)==buddy::Transport::Wifi);
 assert(s.select(6100,wifi,usb,0)==buddy::Transport::Wifi);
 usb.at=6200;assert(s.select(6200,wifi,usb,0)==buddy::Transport::Usb);
 wifi.at=6300;assert(s.select(6300,wifi,usb,1)==buddy::Transport::Usb);
 assert(s.select(6300,wifi,usb,2)==buddy::Transport::Wifi);
 assert(s.select(17000,wifi,usb,0)==buddy::Transport::None);
 wifi.at=0xfffffff0;assert(s.select(5,wifi,usb,2)==buddy::Transport::Wifi);
 wifi.age=9500;wifi.page.reliable=true;
 assert(wifi.display(wifi.at+499).reliable);
 assert(!wifi.display(wifi.at+500).reliable);
 wifi.page.reliable=false;assert(!wifi.display(wifi.at).reliable);
 std::cout<<"Wi-Fi preference, two-success recovery, six-second fallback, stale and rollover checks passed\n";
}
