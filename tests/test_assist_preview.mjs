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
