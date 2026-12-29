import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const script=readFileSync(new URL("../server/web/static/assist_output.js",import.meta.url),"utf8");
function runtime(){
  const timers=new Map(), sockets=[], players=[], reports=[];
  let serial=0;
  function element(tag){
    return {tag,style:{},children:[],getBoundingClientRect(){},
      appendChild(n){n.parent=this;this.children.push(n);},
      remove(){this.removed=true;},load(){},removeAttribute(){},pause(){},play(){return Promise.resolve();}};
  }
  const screen=element("screen");
  const fx={settings:[],visuals:[],samples:[],attach(node){this.master=node;},
    sync(s){this.settings.push(s);},clock(s){this.samples.push(s);}};
  const window={YT:{PlayerState:{PLAYING:1,ENDED:0,BUFFERING:3},Player:class {
    constructor(el,opts){this.el=el;this.opts=opts;this.events=opts.events;players.push(this);}
    mute(){this.muted=true;}
    playVideo(){this.started=true;}
    getCurrentTime(){return this.time||0;}
    getPlayerState(){return this.state;}
    seekTo(seconds,allow){this.seek=[seconds,allow];}
    destroy(){this.destroyed=true;}
    emit(data){this.state=data;this.events.onStateChange({data});}
    ready(){this.events.onReady({target:this});}
  }}};
  window.liveFX=fx;
  vm.runInNewContext(script,{
    window,parent:window,location:{host:"localhost",origin:"http://localhost"},performance,
    document:{getElementById:()=>screen,createElement:element},
    visuals:{meter(){},sync(s){fx.visuals.push(s);},clock(){},attach(node,covered){fx.covered=covered;}},
    WebSocket:class{constructor(){sockets.push(this);this.readyState=1;}send(s){reports.push(JSON.parse(s));}},
    setTimeout(fn,ms){timers.set(++serial,{fn,ms});return serial;},clearTimeout(id){timers.delete(id);},
    createNicoPlayer(node,id,events){
      const player={events,playVideo(){this.started=true;},destroy(){this.destroyed=true;}};
      players.push(player);return player;
    }
  });
  function tick(ms){for(const [id,v] of [...timers])if(v.ms===ms&&timers.delete(id))v.fn();}
  async function show(program,data={}){
    sockets.at(-1).onmessage({data:JSON.stringify({program:{visual:"tunnel",...program},...data})});
    await new Promise(r=>setImmediate(r));
  }
  return {show,screen,players,sockets,tick,reports,fx};
}
const remote={id:"abcde123456"};
test("MIDI PLAY starts only the released deck, with no autoplay on LOAD",async()=>{
  const {show,players}=runtime();
  const left={remote,token:13},right={remote:{id:"nico:sm55"},token:14};
  const send=(sources,cued,levels=[1,1])=>show({number:0},{mix:{sources,cued,levels}});
  await send({},{1:left,2:right});
  const yt=players.find(p=>p.opts),nico=players.find(p=>!p.opts);
  yt.ready(); nico.events.ready();
  await send({},{1:left,2:right},[0,1]);
  assert.ok(!yt.started && !nico.started);
  await send({1:left},{2:right},[0,1]);
  assert.ok(yt.started && !nico.started);
  yt.emit(1);
  await send({1:left,2:right},{});
  assert.ok(nico.started);
  assert.equal(players.length,2);
  assert.equal(yt.opts.playerVars.loop,1);
  assert.ok(!yt.destroyed);
});
test("local deck waits after buffering and starts on PLAY without a reload",async()=>{
  const {show,screen}=runtime();
  const item={video:"waiting.mp4",token:10};
  await show({number:0},{mix:{levels:[1,1],sources:{},cued:{1:item}}});
  const layer=screen.children[0].children[0].children[0];
  const clip=layer.children[0];
  let starts=0;
  clip.play=async()=>{starts++;};
  clip.oncanplay();
  assert.equal(starts,0);
  for(const levels of [[1,0],[0,1],[1,1]]){
    await show({number:0},{mix:{levels,sources:{1:item},cued:{}}});
  }
  assert.equal(starts,1);
  assert.equal(layer.children.length,1);
  assert.ok(clip.loop);
});
test("PLAY before player readiness survives, replacing a cued song cancels it",async()=>{
  const {show,players}=runtime();
  const first={remote,token:10},second={remote:{id:"bbbbbbbbbbb"},token:11};
  const send=(sources,cued)=>show({number:0},{mix:{levels:[1,0],sources,cued}});
  await send({},{1:first});
  await send({},{1:second});
  assert.ok(players[0].destroyed);
  players[0].ready();
  assert.ok(!players[0].started);
  await send({1:second},{});
  assert.ok(!players[1].started);
  players[1].ready();
  assert.ok(players[1].started);
  assert.equal(players.length,2);
});
test("local deck with a cue offset loops beyond the end",async()=>{
  const {show,screen}=runtime();
  await show({number:0},{mix:{levels:[1,0],sources:{1:{video:"clip.mp4",seek:23}}}});
  const clip=screen.children[0].children[0].children[0].children[0];
  assert.equal(clip.loop,true);
  clip.duration=10;
  clip.onloadedmetadata();
  assert.ok(clip.currentTime>=3 && clip.currentTime<4);
});
test("a closed deck that reaches the end is still available when raised",async()=>{
  const {show,players,screen,reports}=runtime();
  const mix=levels=>show({number:0},{mix:{levels,sources:{2:{remote,token:7}}}});
  await mix([1,0]);
  const p=players[0];
  p.ready();p.emit(1);p.emit(0);
  assert.deepEqual(p.seek,[0,true]);
  assert.equal(p.opts.playerVars.loop,1);
  assert.ok(!p.destroyed);
  p.emit(1);
  await mix([0,1]);
  assert.equal(screen.children[0].children[0].style.opacity,"1");
  assert.equal(players.length,1);
  assert.ok(!reports.some(r=>r.outputError?.includes("再生終了")));
});
test("a timed out deck retries once when opened, not on every update",async()=>{
  const {show,players,tick,reports}=runtime();
  const mix=v=>show({number:0},{mix:{levels:[1-v,v],sources:{2:{remote,token:8}}}});
  await mix(0);
  tick(18000);await mix(0);tick(18000);await mix(0);
  assert.match(reports.at(-1).outputError,/タイムアウト/);
  assert.equal(players.length,2);
  await mix(.1);await mix(.2);await mix(1);
  assert.equal(players.length,3);
  players[2].ready();players[2].emit(1);
  assert.equal(reports.at(-1).outputError,"");
});
test("a duplicate load uses one standby iframe and freezes only the covered base layer",async()=>{
  const {show,players,fx}=runtime();
  const deck_preload={1:{remote},2:{remote}};
  await show({number:0},{deck_preload});
  assert.equal(players.length,1);
  assert.equal(fx.covered(performance.now()+5000),false);
  const p=players[0];p.ready();
  const mix={follow_play:true,levels:[1,0],sources:{1:{remote,play_id:1}}};
  await show({number:1,remote},{mix});
  p.emit(1);
  assert.equal(fx.covered(performance.now()),false);
  assert.equal(fx.covered(performance.now()+5000),true);
  await show({number:1,remote},{mix,live_fx:{visual:"tunnel",visual_mode:"always"}});
  assert.equal(fx.covered(performance.now()+5000),false);
  assert.equal(players.length,1);
  await show({number:2},{deck_preload:{},live_fx:{visual:"off"}});
  assert.equal(fx.covered(performance.now()+5000),false);
});
test("buffer starvation avoids another seek and a false PLAYING cannot cancel failover",async()=>{
  const {show,players,tick,reports}=runtime();
  const take={number:1,remote};
  await show(take);
  const p=players[0];
  p.getDuration=()=>100;p.getVideoLoadedFraction=()=>.44;
  p.ready();p.emit(1);p.time=44;p.emit(3);tick(3000);
  assert.match(reports.at(-1).outputError,/44秒.*バッファ中.*44%.*遅延/);
  assert.equal(p.seek,undefined);
  p.emit(1);tick(500);tick(1500);
  await show(take);
  assert.equal(players.length,2);
  assert.equal(players[1].opts.playerVars.start,44);
  players[1].ready();players[1].emit(1);
  assert.ok(p.destroyed);
  assert.equal(reports.at(-1).outputError,"");
});
test("PLAY promotes the actual cued iframe and cancels stale deck loads",async()=>{
  const {show,players,tick}=runtime();
  const deck_preload={1:{remote},2:{remote:{id:"fghij654321"}}};
  await show({number:1},{deck_preload});
  const [p,stale]=players;
  const cues=[];
  p.cuePlaylist=(list,index,seconds)=>cues.push([list[0],index,seconds]);
  p.setLoop=value=>{p.loop=value;};
  p.ready();
  assert.deepEqual(cues,[[remote.id,0,0]]);
  assert.ok(p.muted && p.loop && !p.started);
  p.emit(5);
  await show({number:1},{deck_preload:{1:{remote}}});
  assert.ok(stale.destroyed);
  const mix={follow_play:true,levels:[1,0],sources:{1:{remote,play_id:77}}};
  await show({number:2},{mix});
  assert.ok(p.started && !p.destroyed);
  p.emit(1);tick(2500);
  await show({number:3},{mix});
  assert.equal(players.length,2);
  assert.ok(!p.destroyed);
});
test("master FX stay independent of players and fallback during a mix",async()=>{
  const {show,screen,players,fx}=runtime();
  const mix={levels:[1,1],sources:{1:{remote},2:{remote:{id:"nico:sm22"}}}};
  const live_fx={effect:"rgb",visual:"laser",visual_mode:"overlay",sync:"deck"};
  await show({number:2},{mix,live_fx,fx_clock:{bpm:130}});
  assert.equal(fx.master,screen);
  assert.equal(fx.visuals.at(-1).base_visual,"tunnel");
  assert.equal(fx.visuals.at(-1).visual,"laser");
  assert.equal(fx.samples.at(-1).bpm,130);
  await show({number:2},{mix,live_fx:{...live_fx,effect:"glitch",visual_mode:"always"}});
  assert.equal(screen.style.opacity,"0");
  assert.equal(fx.settings.at(-1).effect,"glitch");
  await show({number:2},{mix,live_fx:{effect:"off",visual:"off"},fx_clock:null});
  assert.equal(screen.style.opacity,"1");
  assert.equal(fx.samples.at(-1),null);
  assert.equal(players.length,2);
  assert.ok(players.every(p=>!p.destroyed));
});
test("NEXT primes a muted embed once, takes without rebuilding, and survives reconnect",async()=>{
  const {show,players,sockets,tick,reports}=runtime();
  await show({number:0},{standby:{token:3,remote}});
  const p=players[0];
  p.ready();
  assert.ok(p.muted && !p.started);
  assert.equal(reports.at(-1).token,3);
  const {controls,fs,disablekb}=p.opts.playerVars;
  assert.deepEqual([controls,fs,disablekb],[0,0,1]);
  const take={number:1,token:3,remote};
  await show(take);
  assert.ok(p.started);
  assert.match(reports.at(-1).outputError,/自動復旧 ON/);
  p.emit(1);
  assert.equal(reports.at(-1).outputError,"");
  sockets[0].onclose();tick(1200);
  await show(take);
  assert.equal(players.length,1);
  p.emit(3);p.emit(1);tick(3000);tick(5000);
  assert.ok(!p.destroyed && !p.seek);
  p.time=38.5;
  p.emit(3);tick(3000);
  assert.deepEqual(p.seek,[38.5,true]);
  assert.match(reports.at(-1).outputError,/38秒/);
  p.emit(3);tick(5000);
  await show(take);
  const spare=players[1];
  assert.equal(spare.opts.playerVars.start,38);
  assert.equal(spare.opts.videoId,remote.id);
  spare.ready();
  assert.ok(spare.muted && spare.started && !p.destroyed);
  assert.equal(spare.el.parent.style.opacity,"0");
  spare.emit(1);
  assert.ok(p.destroyed && !spare.destroyed);
  assert.equal(spare.el.parent.style.opacity,"1");
  assert.equal(reports.at(-1).outputError,"");
  p.emit(0);tick(1060);tick(15000);
  assert.ok(!spare.destroyed);
});
test("a frozen clock is retried, and the original player can still win",async()=>{
  const {show,players,tick,reports}=runtime();
  const take={number:1,remote};
  await show(take);
  const p=players[0];
  p.ready();p.emit(1);
  p.time=13;tick(2500);tick(3000);
  assert.ok(!p.seek);
  tick(2500);tick(3000);
  assert.deepEqual(p.seek,[13,true]);
  tick(5000);
  await show(take);
  const spare=players[1];
  p.emit(1);
  assert.ok(!spare.destroyed);
  p.time=13.4;tick(500);
  spare.ready();spare.emit(1);
  tick(15000);tick(5000);
  assert.ok(!p.destroyed && spare.destroyed && !spare.started);
  assert.equal(reports.at(-1).outputError,"");
  assert.equal(players.length,2);
});
test("a stalled mixed deck retries with backoff without dropping the composite",async()=>{
  const {show,screen,players,tick}=runtime();
  const mix={levels:[1,1],follow_play:true,sources:{1:{remote,play_id:2},2:{remote:{id:"nico:sm22"}}}};
  const send=()=>show({number:1},{mix});
  await send();
  const p=players.find(p=>p.opts), other=players.find(p=>!p.opts);
  p.ready();p.emit(1);other.events.ready();other.events.playing();
  const group=screen.children[0].children[0];
  p.time=51;p.emit(3);tick(3000);tick(5000);
  await send();
  tick(15000);
  assert.ok(players[2].destroyed && !p.destroyed && !other.destroyed);
  assert.equal(group.style.opacity,"1");
  assert.equal(group.children[1].style.opacity,"0.5");
  tick(5000);await send();
  const spare=players[3];
  assert.equal(spare.opts.playerVars.loop,1);
  assert.equal(spare.opts.playerVars.start,51);
  await show({number:2},{transition:{style:"cut",ms:1000}});
  assert.ok(spare.destroyed && p.destroyed && other.destroyed);
  spare.emit(1);tick(15000);tick(10000);await new Promise(r=>setImmediate(r));
  assert.equal(players.length,4);
});
test("initial timeout preserves previous video until retry starts",async()=>{
  const {show,players,tick,reports}=runtime();
  await show({number:1,remote:{id:"nico:sm22"}});
  const n=players[0];
  n.events.ready();n.events.playing();
  const take={number:2,remote};
  await show(take);tick(18000);await show(take);
  assert.ok(!n.destroyed && !players[1].destroyed);
  const spare=players[2];
  spare.ready();spare.emit(1);
  tick(1040);tick(18000);
  assert.ok(n.destroyed && players[1].destroyed && !spare.destroyed);
  assert.equal(reports.at(-1).outputError,"");
});
test("unstarted standby and normal manual end do not trigger recovery",async()=>{
  const {show,players,tick,reports}=runtime();
  await show({number:0},{standby:{token:3,remote}});
  tick(18000);await new Promise(r=>setImmediate(r));
  assert.ok(players[0].destroyed);
  assert.match(reports.at(-1).next,/読込失敗/);
  await show({number:1,remote});
  const p=players[1];
  p.ready();p.emit(1);p.emit(3);p.emit(0);
  tick(1060);tick(3000);tick(5000);
  assert.ok(p.destroyed);
  assert.equal(players.length,2);
  assert.match(reports.at(-1).outputError,/再生終了/);
});
test("old source stays until the replacement plays, fade uses two halves",async()=>{
  const {show,screen,players,tick}=runtime();
  await show({number:1,remote});
  const p=players[0];p.ready();p.emit(1);
  await show({number:2,remote:{id:"nico:sm12"}},{transition:{style:"fade",ms:1000}});
  const n=players[1];
  n.events.ready();
  assert.ok(n.started && !p.destroyed);
  assert.equal(screen.style.opacity,"1");
  n.events.playing();
  assert.equal(screen.style.opacity,"0");
  tick(500);
  assert.ok(p.destroyed);
  assert.equal(screen.style.opacity,"1");
});
test("two decks mix over opaque left, silence reveals generator, no reload on movement",async()=>{
  const {show,screen,players}=runtime();
  const sources={1:{remote},2:{remote:{id:"nico:sm22"}}};
  const mix=levels=>show({number:0},{mix:{levels,sources}});
  await mix([1,1]);
  const yt=players.find(p=>p.opts),nico=players.find(p=>!p.opts);
  yt.ready();yt.emit(1);
  nico.events.ready();nico.events.playing();
  const group=screen.children[0].children[0], right=group.children[1];
  assert.equal(right.style.opacity,"0.5");
  assert.equal(group.style.opacity,"1");
  await mix([1,0]);
  assert.equal(right.style.opacity,"0");
  await mix([0,0]);
  assert.equal(group.style.opacity,"0");
  assert.equal(players.length,2);
});
test("PLAY mix never reveals generator between loaded decks or while buffering",async()=>{
  const {show,screen,players,tick}=runtime();
  const sources={1:{play_id:11,remote},2:{play_id:12,remote:{id:"nico:sm22"}}};
  let number=1;
  const send=levels=>show({number:number++},{mix:{levels,sources,follow_play:true},
    transition:{style:"mix",ms:3000}});
  await send([1,0]);
  const yt=players.find(p=>p.opts),nico=players.find(p=>!p.opts);
  yt.ready();yt.emit(1);
  const scene=screen.children[0],group=scene.children[0],right=group.children[1];
  assert.equal(yt.opts.playerVars.loop,1);
  assert.equal(scene.style.opacity,"1");
  assert.equal(group.style.opacity,"1");
  await send([0,1]);
  assert.equal(right.style.opacity,"0");
  assert.equal(group.style.opacity,"1");
  nico.events.ready();nico.events.playing();
  assert.equal(right.style.opacity,"1");
  assert.match(right.style.transition,/3000ms/);
  await send([.2,.2]);
  assert.equal(right.style.opacity,"0.5");
  assert.equal(group.style.opacity,"1");
  await send([0,0]);
  assert.equal(right.style.opacity,"0.5");
  assert.equal(group.style.opacity,"1");
  await send([.75,.25]);
  assert.equal(right.style.opacity,"0.25");
  assert.equal(players.length,2);
  delete sources[1];
  await send([0,1]);
  assert.equal(right.style.opacity,"1");
  assert.ok(!yt.destroyed);
  tick(3060);
  assert.ok(yt.destroyed && !nico.destroyed);
  assert.equal(group.style.opacity,"1");
  await show({number:number++});
  assert.equal(scene.style.opacity,"0");
});
test("local clip playback starts only on release and cuts cleanly",async()=>{
  const {show,screen}=runtime();
  const standby={token:12,video:"test.mp4"};
  await show({number:0},{standby});
  const view=screen.children.at(-1),video=view.children[0];
  video.oncanplay();
  assert.equal(view.style.opacity,"0");
  await show({number:1,...standby},{transition:{style:"cut",ms:500}});
  video.onplaying();
  assert.equal(view.style.opacity,"1");
  await show({number:2},{transition:{style:"cut",ms:500}});
  assert.ok(view.removed);
});
