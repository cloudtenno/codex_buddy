#pragma once
#include <LovyanGFX.hpp>
// The N-I has no reset GPIO. Its captured original firmware explicitly issues
// SWRESET after an MCU-only USB reset; LovyanGFX's default panel table does not.
class BuddyPanel : public lgfx::Panel_GC9A01 {
protected:
  const uint8_t* getInitCommands(uint8_t index) const override {
    static constexpr uint8_t reset[]={0x01,CMD_INIT_DELAY,10,0xFF,0xFF};
    if(index==0)return reset;
    return lgfx::Panel_GC9A01::getInitCommands(index-1);
  }
};
// https://github.com/lovyan03/LovyanGFX/discussions/732
class BuddyDisplay : public lgfx::LGFX_Device {
  lgfx::Bus_SPI bus;
  BuddyPanel panel;
  lgfx::Light_PWM light;
public:
  BuddyDisplay(){
    auto b=bus.config();b.spi_host=SPI2_HOST;b.spi_mode=0;
    b.freq_write=20000000;b.freq_read=16000000;b.spi_3wire=false;
    b.use_lock=true;b.dma_channel=SPI_DMA_CH_AUTO;
    b.pin_sclk=6;b.pin_mosi=7;b.pin_miso=-1;b.pin_dc=2;
    bus.config(b);panel.setBus(&bus);
    auto p=panel.config();p.pin_cs=10;p.pin_rst=-1;p.pin_busy=-1;
    p.panel_width=240;p.panel_height=240;p.memory_width=240;p.memory_height=240;
    p.offset_x=0;p.offset_y=0;p.offset_rotation=0;p.readable=false;
    p.invert=true;p.rgb_order=false;p.bus_shared=false;
    panel.config(p);
    auto l=light.config();l.pin_bl=3;l.invert=false;l.freq=1000;l.pwm_channel=0;
    light.config(l);panel.setLight(&light);setPanel(&panel);
  }
};
