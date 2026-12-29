import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const html=readFileSync(new URL("../server/web/static/assist.html",import.meta.url),"utf8");
const script=readFileSync(new URL("../server/web/static/assist.js",import.meta.url),"utf8");
function node(){
  return {
    style:{},dataset:{},children:[],options:[],value:"",appendChild(x){this.children.push(x);},
    append(...xs){this.children.push(...xs);},replaceChildren(...xs){this.children=xs;},
    remove(){this.removed=true;},setAttribute(){},removeAttribute(){},load(){},pause(){},play(){return Promise.resolve();},
    click(){if(!this.disabled)return this.onclick?.();},add(option){this.options.push(option);}
  };
}
const tick=()=>new Promise(r=>setImmediate(r));
test("DJ 6 can be self with independent monitor opt-in and a pre-apply mute list",async()=>{
  const elements=Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],node()]));
  const sr={revision:1,enabled:false,members:Array(6).fill(0),volumes:Array(6).fill(74),self_monitor:false,levels:{}};
  const state={generation:0,revision:0,progress:{},prepared:[],dj_loads:[],auto:false,held:false,assigned:{},outputs:1,
    transition:{style:"mix",ms:3000,fader:"play"},program:{number:0,visual:"tunnel"},
    dj_live:6,dj_roster:[1,6].map(dj=>({dj,live:dj===6,connected:true,tracks:[]})),syncroom:sr};
  const configs=[];
  vm.runInNewContext(script,{
    document:{getElementById:id=>elements[id],createElement:node,addEventListener(){}},
    window:{addEventListener(){}},Option:class{constructor(text,value){this.text=text;this.value=value;}},
    WebSocket:class{},location:{host:"localhost"},setTimeout(){return 1;},clearTimeout(){},URLSearchParams,
    visuals:{sync(){},attach(){}},
    async fetch(url,config){
      const name=url.split("?")[0];
      if(name==="/dj/syncroom"){
        const body=JSON.parse(config.body);
        configs.push(body);
        Object.assign(sr,body,{revision:sr.revision+1,enabled:true,levels:{1:0,"-1":74}});
      }
      const result={"/status":state,"/devices":[],"/candidates":{items:[],generation:0,revision:0}};
      return {ok:true,json:async()=>result[name]||{}};
    }
  });
  await tick();
  const rows=elements.srRoutes.children;
  const choose=(i,v)=>{const pick=rows[i-1].children[1];pick.value=String(v);pick.onchange();};
  assert.equal(rows[5].children[1].options.find(o=>o.value==="-1").text,"自分（このPC）");
  choose(1,1);
  assert.ok(elements.srApply.disabled);
  choose(6,-1);
  assert.equal(elements.srLocal.hidden,false);
  assert.ok(rows[5].children[2].hidden);
  assert.match(elements.srPlan.textContent,/DJ 6 → 自分.*音量0 → DJ 1/);
  choose(5,-1);
  assert.ok(elements.srApply.disabled);
  choose(5,0);
  await elements.srApply.click();
  assert.deepEqual(configs[0],{members:[1,0,0,0,0,-1],volumes:Array(6).fill(74),self_monitor:false});
  assert.match(elements.srState.textContent,/ON.*自分/);
  assert.match(rows[5].children[3].textContent,/手動/);
  elements.srMonitor.checked=true;
  elements.srMonitor.onchange();
  assert.equal(rows[5].children[2].hidden,false);
  await elements.srApply.click();
  assert.equal(configs[1].self_monitor,true);
  assert.match(rows[5].children[3].textContent,/モニター.*74/);
  choose(6,2);
  assert.ok(elements.srLocal.hidden && !elements.srMonitor.checked);
});
test("preview loops independently of TAKE, search, replacement, errors and OBS output",async()=>{
  const elements=Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],node()]));
  const players=[];
  const state={generation:0,revision:0,progress:{},prepared:[],dj_loads:[],auto:false,held:false,assigned:{},outputs:1,
    output_reports:[{obs:false,outputError:"stale browser error"},{obs:true,outputError:""}],
    transition:{style:"mix",ms:3000,fader:"play"},program:{number:0,visual:"tunnel"}};
  state.linked=true;
  state.link="DJ 1";
  state.dj_loads.push({deck:null,artist:"$A7:v1:example",title:"$A7:v1:sample"});
  const api={PlayerState:{PLAYING:1,BUFFERING:3,ENDED:0},Player:class{
    constructor(m,opts){this.opts=opts;players.push(this);}
    playVideo(){this.running=true;}
    seekTo(n){this.seek=n;}
    emit(data){this.opts.events.onStateChange({target:this,data});}
    destroy(){this.destroyed=true;}
  }};
  const item={id:"abcde123456",title:"Test",checked:true};
  const ctx={
    document:{getElementById:id=>elements[id],createElement:node,addEventListener(){}},
    window:{addEventListener(){}},Option:class{},WebSocket:class{},location:{host:"localhost"},
    setTimeout(){return 1;},clearTimeout(){},URLSearchParams,visuals:{sync(){},attach(){}},
    loadPreviewApi:()=>Promise.resolve(api),
    async fetch(url,config){
      const name=url.split("?")[0];
      if(name==="/take")state.program={number:1,visual:"tunnel",remote:{id:JSON.parse(config.body).remote_id}};
      const result={"/status":state,"/devices":[],"/candidates":{items:[],generation:0,revision:0},"/catalog":[item]};
      return {ok:true,json:async()=>result[name]||{}};
    }
  };
  vm.runInNewContext(script,ctx);
  await tick();
  assert.match(elements.link.textContent,/曲名を取得できません/);
  assert.equal(elements.deckTracks.children.length,1);
  assert.ok(!elements.deckTracks.children[0].onclick);
  assert.ok(!JSON.stringify(elements.deckTracks.children).includes("$A7"));
  assert.match(elements.air.textContent,/生成映像/);
  elements.words.value="test";
  await elements.youtube.click();
  await elements.results.children[0].click();
  await tick();
  const p=players[0];
  assert.equal(p.opts.playerVars.loop,1);
  p.emit(1);
  assert.equal(elements.take.disabled,false);
  await elements.take.click();
  assert.equal(state.program.remote.id,item.id);
  assert.ok(!elements.program.hidden && !p.destroyed);
  elements.words.oninput();
  assert.ok(elements.take.disabled && !p.destroyed);
  p.emit(0);
  assert.equal(p.seek,0);
  assert.ok(p.running);
  await elements.youtube.click();
  await elements.results.children[0].click();
  await tick();
  assert.ok(!p.destroyed);
  players[1].emit(1);
  assert.ok(p.destroyed);
  players[1].opts.events.onError({data:5});
  assert.equal(elements.previewBG.style.opacity,"1");
  assert.ok(elements.take.disabled);
});

for(const autoDeck of [false,true]) test(autoDeck?
  "a cued AutoDeck video shows localized PLAY guidance instead of asking for an assignment":
  "switching console language leaves the program title and pending settings intact",async()=>{
  const langScript=readFileSync(new URL("../server/web/static/assist_lang.js",import.meta.url),"utf8");
  const elements=Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],node()]));
  const label={data:" ライブ "}, nodes=[label], writes=[];
  const state={language:"ja",generation:0,revision:0,progress:{},prepared:[],dj_loads:[],assigned:{},outputs:1,
    transition:{style:"mix",ms:3000,fader:"play"},program:{number:0,video:"接続中"},dj_roster:[]};
  if(autoDeck) Object.assign(state,{
    transition:{...state.transition,fader:"vertical"},
    linked:true,link_mode:"test",deck_checks:{"2":"PLAY 待ち ／ VJ DB"},
    mix:{levels:[1,1],sources:{},cued:{"2":{video:"intro.mp4"}}}});
  const context=vm.createContext({
    document:{documentElement:{},getElementById:id=>elements[id],createElement:node,addEventListener(){},
      createTreeWalker:()=>({nextNode:()=>nodes.shift()}),querySelectorAll:()=>[]},
    NodeFilter:{SHOW_TEXT:4},window:{addEventListener(){},blitzLocale:{code:"ja",messages:{
      "PLAY 待ち":["Waiting for PLAY","PLAY 대기 중"],
      "コントローラーのPLAYを押してください":["Press PLAY","PLAY를 누르세요"],
      "ライブ":["Live","라이브"],"接続中":["Connecting","연결 중"],"受信開始":["Start","시작"]}}},
    WebSocket:class{},location:{host:"localhost"},setTimeout(){return 1;},clearTimeout(){},URLSearchParams,
    visuals:{sync(){},attach(){}},Option:class{},
    async fetch(url,config){
      const [path,params]=url.split("?");
      if(config.method==="POST") writes.push(path);
      if(path==="/language") state.language=new URLSearchParams(params).get("code");
      const data={"/status":state,"/language":{language:state.language},"/devices":[],
        "/candidates":{items:[],generation:0,revision:0}};
      return {ok:true,json:async()=>data[path]||{}};
    }
  });
  vm.runInContext(langScript,context);
  vm.runInContext(script,context);
  await tick();
  elements.djKey.value="ライブ";
  for(const [code,caption,action] of [["en","Live","Start"],["ko","라이브","시작"],["ja","ライブ","受信開始"]]){
    elements.language.value=code;
    await elements.language.onchange();
    await tick();
    assert.equal(elements.error.textContent,"");
    assert.equal(context.document.documentElement.lang,code);
    assert.equal(label.data," "+caption+" ");
    assert.equal(elements.listen.textContent,action);
    if(autoDeck){
      const waiting={en:"Waiting for PLAY",ko:"PLAY 대기 중",ja:"PLAY 待ち"};
      assert.ok(elements.loadSource.textContent.includes("D2 "+waiting[code]+" ／ VJ DB"));
      assert.equal(elements.mixHint.textContent,
        {en:"Press PLAY",ko:"PLAY를 누르세요",ja:"コントローラーのPLAYを押してください"}[code]);
    }else assert.equal(elements.air.textContent,"接続中");
    assert.equal(elements.djKey.value,"ライブ");
  }
  assert.deepEqual(writes,["/language","/language","/language"]);
});
