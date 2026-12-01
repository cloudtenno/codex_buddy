#include <buddy_face.hpp>
#include <cassert>
#include <iostream>
#include <set>

int main(){
  lgfx::LGFX_Sprite full,composed,strip(&composed),baseline;
  for(auto* s:{&full,&composed,&strip,&baseline})s->setColorDepth(16);
  assert(full.createSprite(240,240));assert(composed.createSprite(240,240));
  assert(strip.createSprite(240,24));assert(baseline.createSprite(240,240));
  // Existing microgestures remain 3–5 s; new personality has its own 5–15 s timer.
  for(auto state:{buddy::State::Idle,buddy::State::Completed}){
    buddy::Motion motion;motion.rng=42;motion.tick(0,state,true);
    uint32_t previous=0,previousPlay=0;int movements=0,plays=0;std::set<int> kinds;
    for(uint32_t t=1;t<600000;t++){
      motion.tick(t,state,true);
      if(motion.start!=previous){assert(motion.start-previous>=3000&&motion.start-previous<=5000);previous=motion.start;movements++;}
      if(motion.playStart!=previousPlay){
        assert(motion.playStart-previousPlay>=5000&&motion.playStart-previousPlay<=15000);
        previousPlay=motion.playStart;plays++;kinds.insert(int(motion.play));
        assert(motion.nextPlay-motion.playStart>=5000&&motion.nextPlay-motion.playStart<=15000);
      }
    }
    assert(movements>100&&plays>30&&kinds.size()==6);
    motion.play=buddy::Gesture::Yawn;motion.playStart=600000;motion.calm=true;
    motion.tick(600001,buddy::State::Working,true);assert(motion.gesture(600001)==buddy::Gesture::None);
    motion.tick(600002,buddy::State::Waiting,true);assert(motion.gesture(600002)==buddy::Gesture::None);
    motion.tick(600003,buddy::State::Unknown,false);assert(!motion.calm);
  }
  // Unsigned time rollover must not freeze or prematurely trigger either timer.
  buddy::Motion wrap;wrap.rng=42;wrap.tick(0xfffff000,buddy::State::Idle,true);
  uint32_t deadline=wrap.nextPlay;wrap.tick(deadline-1,buddy::State::Idle,true);
  assert(wrap.play==buddy::Gesture::None);wrap.tick(deadline,buddy::State::Idle,true);
  assert(wrap.play!=buddy::Gesture::None);
  int cases=0;
  auto compare=[&](const buddy::Page& page,const buddy::Motion& m,uint32_t now){
    buddy::render(full,0,page,m,now,"11/24  09:41");
    for(int band=0;band<10;band++){
      buddy::render(strip,band*24,page,m,now,"11/24  09:41");strip.pushSprite(0,band*24);
    }
    for(int y=0;y<240;y++)for(int x=0;x<240;x++){
      assert(full.readPixel(x,y)==composed.readPixel(x,y));
      if((x-119.5f)*(x-119.5f)+(y-119.5f)*(y-119.5f)>120*120)assert(full.readPixel(x,y)==0);
    }
    cases++;
  };
  for(int state=0;state<5;state++)for(int phase=0;phase<4;phase++)
    for(int quota:{-1,0,10,25,74,100})for(uint32_t now:{0u,350u,900u,3800u})
    for(int load=1;load<=(state==int(buddy::State::Working)?7:1);load++){
      buddy::Page page;page.reliable=true;page.state=buddy::State(state);page.working=load==7?100:load;
      page.activity=buddy::Activity(phase);page.quotaAvailable=quota>=0;page.remainingPercent=quota;
      for(int i=0;i<24;i++){page.occupied[i]=true;page.dots[i]=buddy::State(i%5);}
      buddy::Motion m;m.tick(now,page.state,true);compare(page,m,now);
    }
  for(auto state:{buddy::State::Idle,buddy::State::Completed})for(int kind=1;kind<=6;kind++)
    for(uint32_t now:{0u,500u,1400u,2500u}){
      buddy::Page page;page.state=state;page.reliable=true;page.quotaAvailable=true;page.remainingPercent=74;
      for(int i=0;i<24;i++){page.occupied[i]=true;page.dots[i]=buddy::State::Completed;}
      buddy::Motion m;m.calm=true;m.play=buddy::Gesture(kind);m.playStart=0;
      compare(page,m,now);
      buddy::Motion neutral;buddy::render(baseline,0,page,neutral,now,"11/24  09:41");
      for(int y=0;y<240;y++)if(y<72||y>=192)for(int x=0;x<240;x++)assert(full.readPixel(x,y)==baseline.readPixel(x,y));
    }
  // Every attention kind is distinct and contained below the session dots.
  std::set<uint64_t> attentionHashes;
  for(auto kind:{buddy::Attention::Unknown,buddy::Attention::Question,buddy::Attention::Approval})
    for(uint32_t now:{0u,500u,1400u,2500u}){
      buddy::Page page;page.reliable=true;page.state=buddy::State::Waiting;page.attention=kind;
      for(int i=0;i<24;i++){page.occupied[i]=true;page.dots[i]=buddy::State::Waiting;}
      buddy::Motion m;compare(page,m,now);
      buddy::Page neutral=page;neutral.state=buddy::State::Idle;
      buddy::render(baseline,0,neutral,m,now,"11/24  09:41");
      for(int y=0;y<240;y++)if(y<72||y>=192)for(int x=0;x<240;x++)assert(full.readPixel(x,y)==baseline.readPixel(x,y));
      if(now==0){
        uint64_t hash=1469598103934665603ULL;
        for(int y=72;y<192;y++)for(int x=30;x<215;x++){hash^=full.readPixel(x,y);hash*=1099511628211ULL;}
        attentionHashes.insert(hash);
      }
    }
  assert(attentionHashes.size()==3);
  // All six workload expressions differ. Six and larger counts share a face.
  auto faceHash=[&](lgfx::LGFXBase& sprite){
    uint64_t hash=1469598103934665603ULL;
    for(int y=75;y<191;y++)for(int x=30;x<211;x++){hash^=sprite.readPixel(x,y);hash*=1099511628211ULL;}
    return hash;
  };
  std::set<uint64_t> faces;
  buddy::Page page;page.reliable=true;page.state=buddy::State::Working;
  buddy::Motion m;
  for(int load=1;load<=6;load++){page.working=load;buddy::render(full,0,page,m,0,"");faces.insert(faceHash(full));}
  assert(faces.size()==6);
  auto six=faceHash(full);page.working=100;page.page=4;page.pages=5;
  buddy::render(full,0,page,m,0,"");assert(faceHash(full)==six);
  // The continuous phase loops do not depend on a random gesture firing.
  for(int phase=0;phase<4;phase++){
    page.activity=buddy::Activity(phase);
    buddy::render(full,0,page,m,0,"");buddy::render(composed,0,page,m,500,"");
    assert(faceHash(full)!=faceHash(composed));
  }
  page.quotaAvailable=true;page.remainingPercent=25;buddy::render(full,0,page,m,0,"");
  assert(full.readPixel(120,6)==buddy::colour(buddy::State::Working,.95f));
  assert(full.readPixel(6,120)==buddy::rgb(25,35,40));
  page.remainingPercent=0;buddy::render(full,0,page,m,0,"");assert(full.readPixel(120,6)==buddy::rgb(25,35,40));
  // Wi-Fi is a local transport flag; it must not change the face, dots or ring.
  page.wifiConnected=false;buddy::render(baseline,0,page,m,0,"11/24  09:41");
  page.wifiConnected=true;compare(page,m,0);
  int wifiPixels=0;
  for(int y=0;y<240;y++)for(int x=0;x<240;x++){
    bool changed=full.readPixel(x,y)!=baseline.readPixel(x,y);
    if(changed){assert(x>=110&&x<=130&&y>=14&&y<=29);wifiPixels++;}
  }
  assert(wifiPixels>20);
  std::cout<<cases<<" strip/full comparisons; clipping, six workload faces, phase loops, protected dots/clock, 5–15 s personality and rollover passed\n";
}
