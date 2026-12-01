#include <buddy_face.hpp>
#include <SDL.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <chrono>

int main(int argc,char** argv){
  std::string state=argc>1?argv[1]:"idle", out=argc>2?argv[2]:"";
  bool exportFrames=!out.empty();
  int seconds=argc>3?std::clamp(std::atoi(argv[3]),1,120):12;
  SDL_Init(exportFrames?0:SDL_INIT_VIDEO);
  lgfx::LGFX_Sprite frame;frame.setColorDepth(16);frame.createSprite(240,240);
  buddy::Page page;page.state=buddy::parseState(state.c_str());page.reliable=state!="offline";
  page.quotaAvailable=state!="offline"&&state!="quota_unknown";
  page.remainingPercent=74;
  if(state.rfind("quota_",0)==0 && state!="quota_unknown")page.remainingPercent=std::stof(state.substr(6));
  if(state.rfind("quota_",0)==0)page.state=buddy::State::Completed;
  if(state=="thinking"||state=="tools"||state=="replying"||state=="busy"){
    page.state=buddy::State::Working;page.activity=buddy::parseActivity(state.c_str());
  }
  page.wifiConnected=state=="wifi"||state=="wifi_offline";
  if(state=="wifi"||state=="usb")page.state=buddy::State::Completed;
  if(state=="wifi_offline")page.reliable=false;
  int total=state=="pagination"?100:state=="idle"?0:state=="multiple_input"?25:12;
  bool workload=state.rfind("work_",0)==0;
  int count=workload && state!="work_hidden"?std::stoi(state.substr(5)):1;
  if(workload){page.state=buddy::State::Working;total=state=="work_hidden"?40:std::max(12,count);}
  if(state.rfind("idle_",0)==0){page.state=buddy::State::Idle;total=0;}
  buddy::Gesture forced=buddy::Gesture::None;
  const char* gestures[]={"yawn","wink","look","doze","grin","puff"};
  for(int i=0;i<6;i++)if(state==std::string("idle_")+gestures[i])forced=buddy::Gesture(i+1);
  if(state=="pagination"||state=="mixed")page.state=buddy::State::Waiting;
  if(state=="multiple_input")page.state=buddy::State::Waiting;
  if(state=="celebration")page.state=buddy::State::Completed;
  bool attentionScene=state=="question"||state=="approval"||state=="attention_unknown"||state=="mixed_attention";
  if(attentionScene || state=="waiting_input"){
    page.state=buddy::State::Waiting;
    page.attention=state=="approval"?buddy::Attention::Approval:state=="attention_unknown"?buddy::Attention::Unknown:buddy::Attention::Question;
    if(state=="mixed_attention")total=40;
  }
  buddy::Motion motion;motion.rng=42;
  if(state=="celebration"){motion.last=buddy::State::Working;motion.celebrateUntil=2000;}
  SDL_Window* window=nullptr;SDL_Renderer* renderer=nullptr;SDL_Texture* texture=nullptr;
  if(!exportFrames){
    window=SDL_CreateWindow("Codex Buddy · shared firmware renderer",SDL_WINDOWPOS_CENTERED,SDL_WINDOWPOS_CENTERED,720,720,0);
    renderer=SDL_CreateRenderer(window,-1,0);texture=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_RGB24,SDL_TEXTUREACCESS_STREAMING,240,240);
  }else std::filesystem::create_directories(out);
  auto origin=std::chrono::steady_clock::now();bool running=true;int index=0;
  while(running){
    uint32_t now=exportFrames?index*1000/12:std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-origin).count();
    if(exportFrames && index>=seconds*12)break;
    if(state=="transitions"){
      int stage=std::min(4,int(now/2400));
      page.state=stage==0?buddy::State::Idle:stage==1?buddy::State::Working:stage==2?buddy::State::Waiting:stage==3?buddy::State::Working:buddy::State::Completed;
      total=stage?12:0;
    }
    page.page=state=="pagination"?(now/5000)%5:0;page.total=total;page.pages=std::max(1,(total+23)/24);
    for(int i=0;i<24;i++){
      int n=page.page*24+i;page.occupied[i]=n<total;
      page.dots[i]=page.state;
      if(page.state==buddy::State::Working && !workload)page.dots[i]=n==0?buddy::State::Working:buddy::State::Completed;
      if(workload)page.dots[i]=(state=="work_hidden"?n>=30 && n<36:n<count)?buddy::State::Working:buddy::State::Completed;
      if(state=="mixed"||state=="pagination"||state=="multiple_input")
        page.dots[i]=(n%13==0)?buddy::State::Waiting:(n%5==0)?buddy::State::Unknown:(n%3==0)?buddy::State::Working:buddy::State::Completed;
    }
    page.working=page.state==buddy::State::Working?(state=="work_hidden"?6:count):0;
    if(state=="pagination"||state=="mixed"||state=="multiple_input")page.working=3;
    if(attentionScene){
      page.attention=state=="approval"?buddy::Attention::Approval:state=="attention_unknown"?buddy::Attention::Unknown:
                     state=="mixed_attention" && now>=6000?buddy::Attention::Approval:buddy::Attention::Question;
      for(int i=0;i<24;i++)page.dots[i]=i==0?buddy::State::Waiting:buddy::State::Completed;
    }
    motion.tick(now,page.state,page.reliable);
    if(forced!=buddy::Gesture::None){motion.calm=true;motion.play=forced;motion.playStart=now-now%5000;}
    buddy::render(frame,0,page,motion,now,"11/24  09:41");
    uint8_t pixels[240*240*3];
    for(int y=0;y<240;y++)for(int x=0;x<240;x++){
      auto rgb=frame.readPixelRGB(x,y);int k=(y*240+x)*3;
      bool inside=(x-119.5f)*(x-119.5f)+(y-119.5f)*(y-119.5f)<120*120;
      pixels[k]=inside?rgb.R8():20;pixels[k+1]=inside?rgb.G8():24;pixels[k+2]=inside?rgb.B8():29;
    }
    if(exportFrames){char name[40];snprintf(name,sizeof(name),"/%04d.ppm",index);std::ofstream f(out+name,std::ios::binary);f<<"P6\n240 240\n255\n";f.write((char*)pixels,sizeof(pixels));}
    else{
      SDL_UpdateTexture(texture,nullptr,pixels,720);SDL_RenderClear(renderer);SDL_RenderCopy(renderer,texture,nullptr,nullptr);SDL_RenderPresent(renderer);
      SDL_Event event;while(SDL_PollEvent(&event))if(event.type==SDL_QUIT || (event.type==SDL_KEYDOWN && event.key.keysym.sym==SDLK_ESCAPE))running=false;
      SDL_Delay(83);
    }
    index++;
  }
  if(texture)SDL_DestroyTexture(texture);if(renderer)SDL_DestroyRenderer(renderer);if(window)SDL_DestroyWindow(window);
  SDL_Quit();return 0;
}
