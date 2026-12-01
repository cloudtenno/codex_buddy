#pragma once
#include <LovyanGFX.hpp>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>

namespace buddy {
enum class State : uint8_t { Idle, Completed, Working, Waiting, Unknown };
enum class Activity : uint8_t { Busy, Thinking, Tools, Replying };
enum class Attention : uint8_t { Unknown, None, Question, Approval };
inline Attention parseAttention(const char* s) {
  if(s && !strcmp(s,"question"))return Attention::Question;
  if(s && !strcmp(s,"approval"))return Attention::Approval;
  return Attention::Unknown;
}
inline const char* attentionName(Attention a) {
  static const char* names[]={"unknown","none","question","approval"};return names[int(a)];
}
inline Activity parseActivity(const char* s) {
  if(s && !strcmp(s,"thinking"))return Activity::Thinking;
  if(s && !strcmp(s,"tools"))return Activity::Tools;
  if(s && !strcmp(s,"replying"))return Activity::Replying;
  return Activity::Busy;
}
inline State parseState(const char* s) {
  if (!s) return State::Unknown;
  if (!strcmp(s,"idle")) return State::Idle;
  if (!strcmp(s,"completed")) return State::Completed;
  if (!strcmp(s,"working")) return State::Working;
  if (!strcmp(s,"waiting_input")) return State::Waiting;
  return State::Unknown;
}
struct Page {
  State state = State::Unknown;
  State dots[24]{};
  bool occupied[24]{};
  uint32_t page=0, pages=1, total=0, nextAttention=0, working=0;
  bool hasAttention=false, reliable=false, wifiConnected=false;
  Activity activity=Activity::Busy;
  Attention attention=Attention::Unknown;
  bool quotaAvailable=false;
  float remainingPercent=0;
  uint32_t quotaValidFor=0;
};
inline Attention effectiveAttention(const Page& page) {
  return page.reliable && page.state==State::Waiting?page.attention:Attention::None;
}
enum class Gesture : uint8_t { None, Yawn, Wink, LookAround, Doze, Grin, CheekPuff };
inline const char* gestureName(Gesture g) {
  static const char* names[]={"none","yawn","wink","look_around","doze","grin","cheek_puff"};
  return names[int(g)];
}
inline uint32_t gestureDuration(Gesture g) {
  return g==Gesture::Yawn?2800:g==Gesture::Doze?3000:g==Gesture::LookAround?2400:2000;
}
inline uint32_t workingTier(uint32_t count) { return std::clamp<uint32_t>(count,1,6); }
// Identical deterministic scheduler on MCU and desktop; intervals are start-to-start.
struct Motion {
  uint32_t rng=0xBADD1234, next=0, start=0, celebrateUntil=0;
  uint32_t interval=0;
  int kind=-1, previous=-1;
  State last=State::Unknown;
  uint32_t nextPlay=0, playStart=0;
  Gesture play=Gesture::None, previousPlay=Gesture::None;
  bool calm=false;
  Gesture gesture(uint32_t now) const {
    return calm && play!=Gesture::None && uint32_t(now-playStart)<gestureDuration(play)?play:Gesture::None;
  }
  float personality(uint32_t now) const {
    Gesture g=gesture(now);
    return g==Gesture::None?0.f:std::sin(float(uint32_t(now-playStart))*3.14159265f/gestureDuration(g));
  }
  uint32_t random() { rng ^= rng<<13; rng ^= rng>>17; rng ^= rng<<5; return rng; }
  void tick(uint32_t now, State state, bool reliable) {
    bool resting=reliable && (state==State::Idle || state==State::Completed);
    if(resting!=calm || state!=last) {
      play=Gesture::None;nextPlay=resting?now+5000+random()%10001:0;calm=resting;
    }
    if(calm && int32_t(now-nextPlay)>=0) {
      playStart=now;play=Gesture(1+random()%6);
      if(play==previousPlay)play=Gesture(1+int(play)%6);
      previousPlay=play;nextPlay=now+5000+random()%10001;
    }
    if (!next) next=now+3000+random()%2001;
    if (state!=last) {
      if (last==State::Working && state==State::Completed && reliable) celebrateUntil=now+2000;
      kind=-1; last=state;
    }
    if (int32_t(now-next)>=0) {
      start=now; kind=random()%5;
      if (kind==previous) kind=(kind+1)%5;
      previous=kind; interval=3000+random()%2001; next=now+interval;
    }
  }
  float envelope(uint32_t now) const {
    if (kind<0) return 0;
    float phase=float(now-start)/1100.0f;
    return phase>=1?0:std::sin(phase*3.14159265f);
  }
  float blink(uint32_t now) const {
    if (kind!=0 && kind!=4) return 0;
    uint32_t age=now-start;
    if (kind==4 && age>=280) age-=280;
    return age<200?std::sin(age*3.14159265f/200.0f):0;
  }
};
inline uint16_t rgb(int r,int g,int b) { return uint16_t(((r&248)<<8)|((g&252)<<3)|(b>>3)); }
inline uint16_t colour(State s,float level=1) {
  int r=102,g=120,b=142;
  if(s==State::Idle){r=38;g=205;b=193;}
  if(s==State::Completed){r=71;g=225;b=142;}
  if(s==State::Working){r=255;g=191;b=62;}
  if(s==State::Waiting){r=255;g=111;b=123;}
  return rgb(r*level,g*level,b*level);
}
// All coordinates are screen coordinates. A translated canvas lets firmware use
// a single 240x24 RGB565 strip (11,520 bytes), with the exact desktop geometry.
struct Canvas {
  lgfx::LGFXBase& g; int offset;
  void circle(float x,float y,float r,uint16_t c){
    if(y+r+1<offset || y-r-1>=offset+g.height())return;
    g.fillSmoothCircle(int(std::lround(x)),int(std::lround(y))-offset,std::max(1,int(std::lround(r))),c);
  }
  void line(float x,float y,float a,float b,float w,uint16_t c) {
    if(std::max(y,b)+w<offset || std::min(y,b)-w>=offset+g.height())return;
    g.drawWideLine(int(x),int(y)-offset,int(a),int(b)-offset,w/2,c);
  }
  void curve(float x,float y,float width,float height,float stroke,uint16_t c) {
    if(y+std::abs(height)+stroke<offset || y-std::abs(height)-stroke>=offset+g.height())return;
    static float sine[37];static bool initialized=false;
    if(!initialized){for(int i=0;i<=36;i++)sine[i]=std::sin(i*3.14159265f/36);initialized=true;}
    for(int i=0;i<=36;i++){
      float t=float(i)/36, px=x+width*t;
      circle(px,y-height*sine[i],stroke/2,c);
    }
  }
  void smile(float x,float y,float width,float height,uint16_t col) {
    if(y+height<offset || y>=offset+g.height())return;
    for(int i=0;i<=int(height);i++){
      float half=width*.5f*std::sqrt(std::max(0.f,1.f-i*i/(height*height)));
      g.drawFastHLine(int(x-half),int(y+i)-offset,std::max(1,int(half*2)),col);
    }
  }
  void sparkle(float x,float y,float r,uint16_t col) {
    line(x-r,y,x+r,y,2,col);line(x,y-r,x,y+r,2,col);
  }
  // Rounded integer strokes keep large attention graphics inexpensive on C3.
  void stroke(int ax,int ay,int bx,int by,int radius,uint16_t col) {
    if(std::max(ay,by)+radius<offset || std::min(ay,by)-radius>=offset+g.height())return;
    int dx=std::abs(bx-ax),dy=-std::abs(by-ay),sx=ax<bx?1:-1,sy=ay<by?1:-1,err=dx+dy;
    for(;;){
      g.fillCircle(ax,ay-offset,radius,col);
      if(ax==bx && ay==by)break;
      int twice=2*err;if(twice>=dy){err+=dy;ax+=sx;}if(twice<=dx){err+=dx;ay+=sy;}
    }
  }
  void question(int x,int y,float scale,uint16_t col,bool glow=true) {
    static const int8_t qx[]={-12,-12,-9,-4,3,9,13,13,10,5,0,-1};
    static const int8_t qy[]={-12,-16,-20,-22,-22,-20,-16,-9,-5,-1,3,8};
    if(y+24*scale<offset || y-27*scale>=offset+g.height())return;
    for(int pass=glow?0:1;pass<(glow?3:2);pass++){
      uint16_t shade=pass==0?rgb(57,24,32):pass==2?rgb(255,211,219):col;
      int radius=std::max(1,int((pass==0?4.f:pass==2?1.f:3.f)*scale));
      for(int i=1;i<12;i++)stroke(x+int(qx[i-1]*scale),y+int(qy[i-1]*scale),x+int(qx[i]*scale),y+int(qy[i]*scale),radius,shade);
      g.fillCircle(x,y+int(20*scale)-offset,std::max(1,int((pass==0?5.f:pass==2?2.f:3.5f)*scale)),shade);
    }
  }
  void diamond(float x,float y,int r,uint16_t col) {
    if(y+r<offset || y-r>=offset+g.height())return;
    for(int j=-r;j<=r;j++){
      float f=1.f-float(std::abs(j))/r;
      int half=std::max(0,int(r*f*f*f));
      g.drawFastHLine(int(x)-half,int(y)+j-offset,half*2+1,col);
    }
  }
  void wave(float x,float y,uint16_t col) {
    // Rounded, soft puzzled mouth; integer strokes keep the C3 responsive.
    static const int8_t yy[]={2,1,-1,-2,-1,1,2,1,-1,-2,-1,1,2};
    for(int i=0;i<13;i++)g.fillCircle(int(x)-12+i*2,int(y)+yy[i]-offset,2,col);
  }
  void orbit(float x,float y,float rx,float ry,float tilt,uint16_t col,bool front=false) {
    if(y+ry+rx*std::abs(tilt)+3<offset || y-ry-rx*std::abs(tilt)-3>=offset+g.height())return;
    static float sx[65],sy[65];static bool ready=false;
    if(!ready){for(int i=0;i<=64;i++){float a=i*6.2831853f/64;sx[i]=std::cos(a);sy[i]=std::sin(a);}ready=true;}
    int previousX=0,previousY=0;bool connected=false;
    for(int i=0;i<=64;i++){
      if(front && sy[i]<.15f){connected=false;continue;}
      float px=rx*sx[i],py=ry*sy[i]+px*tilt;
      int bx=int(std::lround(x+px)),by=int(std::lround(y+py));
      if(!connected){previousX=bx;previousY=by;connected=true;}
      int ax=previousX,ay=previousY,dx=std::abs(bx-ax),dy=-std::abs(by-ay);
      int stepX=ax<bx?1:-1,stepY=ay<by?1:-1,err=dx+dy;
      for(;;){
        g.fillCircle(ax,ay-offset,1,col);
        if(ax==bx && ay==by)break;
        int twice=2*err;
        if(twice>=dy){err+=dy;ax+=stepX;}
        if(twice<=dx){err+=dx;ay+=stepY;}
      }
      previousX=bx;previousY=by;
    }
  }
  void gear(float x,float y,float r,float angle,uint16_t col) {
    if(y+r+3<offset || y-r-3>=offset+g.height())return;
    circle(x,y,r*.72f,col);
    for(int i=0;i<8;i++){
      float a=angle+i*.78539816f,dx=std::cos(a),dy=std::sin(a);
      // Tiny teeth need only integer scanline circles. Floating-point wide
      // strokes here are costly on the C3's software floating-point CPU.
      g.fillCircle(int(std::lround(x+dx*r*.86f)),int(std::lround(y+dy*r*.86f))-offset,std::max(2,int(r*.22f)),col);
    }
    g.fillCircle(int(x),int(y)-offset,std::max(2,int(r*.34f)),0);
  }
  void spiral(float x,float y,float radius,float angle,uint16_t col) {
    if(y+radius+3<offset || y-radius-3>=offset+g.height())return;
    float px=x,py=y;
    for(int i=1;i<=44;i++){
      float t=float(i)/44,a=angle+t*10.995574f;
      float nx=x+radius*t*std::cos(a),ny=y+radius*t*std::sin(a);
      int steps=std::max(1,int(std::ceil(std::max(std::abs(nx-px),std::abs(ny-py)))));
      for(int j=0;j<=steps;j++){
        float f=float(j)/steps;
        g.fillCircle(int(std::lround(px+(nx-px)*f)),int(std::lround(py+(ny-py)*f))-offset,2,col);
      }
      px=nx;py=ny;
    }
  }
  void ellipse(float x,float y,float rx,float ry,uint16_t c) {
    g.fillEllipse(int(x),int(y)-offset,std::max(1,int(rx)),std::max(1,int(ry)),c);
  }
};
inline void render(lgfx::LGFXBase& target,int offset,const Page& page,
                   const Motion& motion,uint32_t now,const char* clock) {
  Canvas c{target,offset}; target.fillScreen(0);
  State state=page.reliable?page.state:State::Unknown;
  Attention attention=effectiveAttention(page);
  // Weekly allowance: top origin, clockwise, independent of session colours.
  static uint8_t ringX[180],ringY[180];static bool ringInitialized=false;
  if(!ringInitialized){
    for(int i=0;i<180;i++){float a=i*6.2831853f/180-1.5707963f;ringX[i]=std::lround(119.5f+114*std::cos(a));ringY[i]=std::lround(119.5f+114*std::sin(a));}
    ringInitialized=true;
  }
  for(int i=0;i<180;i++) {
    if(!page.quotaAvailable && i%15>8)continue;
    State quotaColour=page.remainingPercent>25?State::Completed:page.remainingPercent>10?State::Working:State::Waiting;
    uint16_t ringColour=page.quotaAvailable?(i<page.remainingPercent*1.8f?colour(quotaColour,.95f):rgb(25,35,40)):colour(State::Unknown,.65f);
    c.circle(ringX[i],ringY[i],1.7f,ringColour);
  }
  if(page.wifiConnected){
    uint16_t ink=rgb(80,195,185);
    c.line(112,20,116,17,1.8f,ink);c.line(116,17,120,16,1.8f,ink);
    c.line(120,16,124,17,1.8f,ink);c.line(124,17,128,20,1.8f,ink);
    c.line(116,23,120,21,1.8f,ink);c.line(120,21,124,23,1.8f,ink);
    c.circle(120,27,1.4f,ink);
  }
  for(int i=0;i<24;i++)if(page.occupied[i]){
    State ds=page.reliable?page.dots[i]:State::Unknown;
    float level=ds==State::Waiting? .75f+.25f*std::sin(now*.004f+i):
                ds==State::Working?.82f+.18f*std::sin(now*.002f+i):.9f;
    c.circle(53.5f+(i%12)*12,40+(i/12)*15,3,colour(ds,level));
  }
  float e=motion.envelope(now), blink=motion.blink(now);
  Gesture gesture=(state==State::Idle || state==State::Completed)?motion.gesture(now):Gesture::None;
  float personality=gesture==Gesture::None?0.f:motion.personality(now);
  float dx=motion.kind==1?3*e:motion.kind==2?-3*e:0;
  float dy=motion.kind==3?1.5f*e:0;
  if(gesture==Gesture::LookAround){
    float phase=float(uint32_t(now-motion.playStart))/gestureDuration(gesture);
    dx+=5*std::sin(phase*6.2831853f);dy-=personality;
  }
  if(gesture==Gesture::Yawn || gesture==Gesture::Doze){dy+=2*personality;blink=std::max(blink,.85f*personality);}
  Activity activity=page.activity;
  uint32_t tier=workingTier(page.working);
  float workWave=std::sin(now*6.2831853f/2000.f);
  if(state==State::Working){
    if(activity==Activity::Thinking){dx+=workWave;dy-=2;}
    else if(activity==Activity::Tools){dy+=1.7f*workWave;dx+=.7f*std::cos(now*.00314159f);}
    else if(activity==Activity::Replying){dy+=.6f*workWave;}
    else {dx+=workWave;dy+=workWave;}
    dx=std::clamp(dx,-4.f,4.f);dy=std::clamp(dy,-4.f,4.f);
  }
  float tilt=state==State::Waiting && motion.kind==2?2*e:0;
  const uint16_t white=rgb(234,252,255), pink=rgb(255,131,153), gold=colour(State::Working);
  float eyeY=state==State::Waiting?133:state==State::Working?108:112;
  float ly=eyeY+dy-tilt, ry=eyeY+dy+tilt;
  auto eye=[&](float x,float y,bool left){
    float close=gesture==Gesture::Wink && left?std::max(blink,personality):blink;
    if(close>.4f){c.curve(x-17,y+2,34,2,5,white);return;}
    if(state==State::Completed){c.curve(x-19,y+3,38,16*(1-close),7,white);}
    else if(gesture==Gesture::Grin){c.curve(x-18,y+3,36,(8+8*personality)*(1-close),6,white);}
    else if(state==State::Waiting){
      c.ellipse(x,y,13,15*(1-close),white);
      c.ellipse(x+dx*.3f,y+1,7,10*(1-close),0);
      c.circle(x-3,y-5,2,white);
    } else if(state==State::Working){
      if(tier==1){
        c.line(x-16,y+(left?-13:3),x+16,y+(left?3:-13),5.5f,white);
        c.ellipse(x+(left?3:-3),y+10,4,6,white);
      }else if(tier==2)c.curve(x-18,y+3,36,15*(1-close),6,white);
      else if(tier==3){
        c.line(x-16,y+(left?-10:7),x+16,y+(left?7:-10),5.5f,white);
      }else if(tier==4){
        if(left){c.line(x-16,y-12,x+13,y+2,5.5f,white);c.line(x+13,y+2,x+13,y+10,5.5f,white);}
        else{c.line(x+16,y-12,x-13,y+2,5.5f,white);c.line(x-13,y+2,x-13,y+10,5.5f,white);}
      }else if(tier==5){
        float a=left?-1.f:1.f;
        c.line(x+a*14,y-11,x-a*8,y,5.5f,white);c.line(x-a*8,y,x+a*14,y+11,5.5f,white);
      }else c.spiral(x,y,17,now*.00045f,white);
    } else if(state==State::Unknown){c.curve(x-15,y+3,30,3,5,rgb(140,159,177));}
    else {c.curve(x-18,y-2,36,-9*(1-close),6,white);}
  };
  eye((state==State::Waiting?77:75)+dx,ly,true);eye((state==State::Waiting?146:165)+dx,ry,false);
  if(state==State::Waiting && attention!=Attention::Approval)c.curve(60+dx,111+dy,20,4,3,white);
  float cheekY=state==State::Working?139:145;
  for(int j=0;j<3;j++){
    c.line(47+j*8+dx,cheekY+dy,43+j*8+dx,cheekY+11+dy,4,pink);
    float right=state==State::Waiting?165:185;
    c.line(right+j*8+dx,cheekY+dy,right-4+j*8+dx,cheekY+11+dy,4,pink);
  }
  if(gesture==Gesture::Yawn && personality>.08f){
    c.ellipse(120+dx,155+dy,5+7*personality,3+14*personality,pink);
    if(personality>.4f)c.ellipse(120+dx,154+dy,5*personality,9*personality,rgb(74,28,46));
  }else if(gesture==Gesture::CheekPuff && personality>.1f){
    c.circle(54+dx,151+dy,3+5*personality,pink);c.circle(192+dx,151+dy,3+5*personality,pink);
    c.ellipse(120+dx,157+dy,4,2+2*personality,pink);
  }else if(gesture==Gesture::Doze && personality>.15f){
    c.ellipse(120+dx,158+dy,4,3,pink);
    c.circle(169,158-5*personality,2+3*personality,rgb(84,168,179));
  }else if(gesture==Gesture::Grin){c.smile(120+dx,148+dy,24+10*personality,6+5*personality,pink);}
  else if(state==State::Completed){c.smile(120+dx,146+dy,31,12,pink);}
  else if(state==State::Waiting){
    if(attention==Attention::Approval)c.smile(115+dx,156+dy,24,8,pink);
    else if(attention==Attention::Question)c.ellipse(115+dx,159+dy,5,7,pink);
    else c.wave(115+dx,159+dy,rgb(140,159,177));
  }
  else if(state==State::Working){
    float mouthY=142+dy;
    if(activity==Activity::Replying){
      float open=(1+std::sin(now*6.2831853f/700.f))*.5f;
      c.ellipse(120+dx,mouthY+2,8,2+7*open,pink);
    }else if(tier==1){c.curve(109+dx,mouthY+1,22,-5,4,pink);}
    else if(tier==2 || tier==5){c.smile(120+dx,mouthY,tier==5?33:30,tier==5?13:11,pink);}
    else if(tier==3){c.ellipse(120+dx,mouthY+4,8,10,pink);c.ellipse(120+dx,mouthY+3,4,6,rgb(88,30,46));}
    else if(tier==4){c.curve(111+dx,mouthY+7,18,3,4,pink);}
    else {c.wave(120+dx,mouthY+3,pink);}
    if(activity==Activity::Thinking){
      int active=(now/330)%3;
      for(int i=0;i<3;i++)c.circle(110+i*10,78,i==active?2.5f:1.5f,colour(State::Working,i==active?1.f:.35f));
      c.line(61+dx,86+dy,80+dx,83+dy,2.5f,white);
    }
    float spin=now*(activity==Activity::Tools?.0025f:.0016f);
    if(tier==1 || tier>=6)c.orbit(120,175,tier==1?39:43,7,tier==1?-.22f:-.10f,gold);
    if(tier==1)c.gear(120,174,15,spin,gold);
    else if(tier==2){c.gear(105,174,13,spin,gold);c.gear(135,175,12,-spin,gold);}
    else if(tier<6){c.gear(94,174,11,-spin,gold);c.gear(120,174,12,spin,gold);c.gear(146,174,11,-spin,gold);}
    else{c.gear(93,176,10,-spin,gold);c.gear(120,172,16,spin,gold);c.gear(147,176,10,-spin,gold);}
    if(tier==1 || tier>=6)c.orbit(120,175,tier==1?39:43,7,tier==1?-.22f:-.10f,gold,true);
    if(tier==1){c.diamond(202,132,5,gold);c.diamond(209,129,3,gold);}
    if(tier==4)c.diamond(198,90+workWave,10,gold);
    if(tier==2 || tier==5){
      for(int side:{-1,1}){
        c.line(120+side*77,138,120+side*86,134,2.5f,gold);
        c.line(120+side*77,142,120+side*87,143,2.5f,gold);
      }
    }
    if(tier==3 || tier==4){
      // Small vibration marks alongside the three gears.
      for(int side:{-1,1})for(int i=0;i<6;i++)
        target.fillCircle(120+side*(46+(i<3?i:5-i)),168+i*2-offset,1,gold);
    }
    if(tier>=6){
      float x=200,y=90+2*workWave;
      c.line(x,y-8,x-4,y+2,6,rgb(93,191,246));c.circle(x-3,y+5,5,rgb(93,191,246));
    }
  }else {c.curve(108+dx,154+dy,24,-6,4,state==State::Unknown?rgb(140,159,177):pink);}
  if(gesture==Gesture::Wink && personality>.4f)c.sparkle(195,93,4*personality,colour(State::Idle));
  if(state==State::Working && tier<6 && motion.kind==3 && e>.1f){
    c.line(198,88,194,98,5,rgb(93,191,246));c.circle(193,100,4,rgb(93,191,246));
  }
  if(state==State::Waiting){
    float level=.83f+.12f*std::sin(now*.0015f);
    uint16_t coral=colour(State::Waiting,level);
    if(attention==Attention::Approval){
      c.circle(182,96,18,colour(State::Completed,.22f));c.circle(182,96,15,colour(State::Completed,level));c.circle(182,96,12,0);
      c.stroke(174,96,180,102,2,colour(State::Completed));c.stroke(180,102,191,89,2,colour(State::Completed));
      c.question(208,105,.35f,coral,false);
    }else c.question(186,98,attention==Attention::Question?1.f:.72f,
                     attention==Attention::Question?coral:rgb(140,159,177),attention==Attention::Question);
  }
  if(state==State::Completed && int32_t(motion.celebrateUntil-now)>0){
    for(int k=0;k<2;k++){
      float x=k?200:39,y=90+4*std::sin(now*.01f+k);
      c.sparkle(x,y,4,colour(State::Completed));
    }
  }
  if(clock && *clock){
    target.setFont(&fonts::Font2);target.setTextSize(1);target.setTextColor(rgb(164,183,187),0);
    target.setTextDatum(lgfx::textdatum_t::middle_center);target.drawString(clock,120,202-offset);
  }
}
} // namespace buddy
