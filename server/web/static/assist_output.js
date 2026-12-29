(() => {
  const screen = document.getElementById("screen"), stage = document.getElementById("stage");
  const videoBus=document.getElementById("videoBus");
  let socket, lastReport={};
  function feedback(data){
    lastReport={...lastReport,...data};
    if(parent===window && socket?.readyState===1) socket.send(JSON.stringify(data));
  }
  const report = (error = "") => {
    if (parent !== window) parent.postMessage({outputError:error}, location.origin);
    else feedback({outputError:error});
  };
  const cache = new Map();
  let youtubeReady, transition = {style:"mix",ms:1000};
  function youtube(){
    if(window.YT?.Player) return Promise.resolve(window.YT);
    if(!youtubeReady) youtubeReady=new Promise((resolve,reject)=>{
      window.onYouTubeIframeAPIReady=()=>resolve(window.YT);
      const script=document.createElement("script");
      script.src="https://www.youtube.com/iframe_api";
      script.onerror=()=>{youtubeReady=null;script.remove();reject(new Error("YouTube API"));};
      document.head.appendChild(script);
    });
    return youtubeReady;
  }
  function layer(parent){
    const node=document.createElement("div");
    node.className="layer";
    parent.appendChild(node);
    return node;
  }
  function opacity(node, value, ms=0, curve="ease-in-out"){
    if(node.style.opacity===String(value)) return;
    node.style.transition="opacity "+ms+"ms "+curve;
    node.style.opacity=String(value);
  }
  // Keep the lower picture solid during a dissolve. Fading both leaks the background.
  function replace(old, next, style, ms){
    const duration=style==="cut"?0:ms;
    if(next){
      next.node.getBoundingClientRect();
      opacity(next.node,1,duration);
    }
    if(old && (!next || next.transparent)) opacity(old.node,0,duration);
    if(old) {
      if(duration) setTimeout(old.close,duration+40);
      else old.close();
    }
  }
  function media(parent, source, now, ready, failed, standby){
    const remote=source.remote, name=source.video, repeat=source.play_id!=null || source.deckLoop===true;
    const node=remote?document.createElement("div"):cache.get(name)||document.createElement("video");
    if(!remote) cache.delete(name);
    let player, closed=false, playing=false, start, requested=!standby;
    let disposeYT, retryInitial, loadingYT;
    const timeout=()=>setTimeout(()=>{
      if(!retryInitial?.()) fail("読込タイムアウト");
    },remote?18000:8000);
    let timer=timeout();
    const entry={node,name,start(){
      if(closed || requested) return;
      requested=true;
      clearTimeout(timer);
      timer=timeout();
      loadingYT?.();
      start?.();
    },close(){
      if(closed) return;
      closed=true;
      clearTimeout(timer);
      disposeYT?.();
      if(remote) player?.destroy();
      else {
        node.onplaying=node.onerror=node.onended=node.onloadedmetadata=node.oncanplay=null;
        node.pause();
        node.removeAttribute("src");
        node.load();
      }
      node.remove();
    }};
    entry.remoteId=remote?.id;
    function loaded(begin){
      if(closed || start) return;
      start=begin;
      if(requested) begin();
      else {
        clearTimeout(timer);
        standby(remote?"プレーヤー待機中":"再生準備完了");
      }
    }
    function play(){
      if(closed || playing) return;
      playing=true;
      clearTimeout(timer);
      ready(entry);
    }
    function fail(reason){
      if(!closed) failed(entry,reason);
    }
    function rejected(code){
      if(closed || ![0,100,101,150].includes(code)) return;
      fetch("/unplayable?"+new URLSearchParams({video:remote.id,code}),
        {method:"POST",headers:{"X-Assist":"1"}}).catch(()=>{});
    }
    opacity(node,0);
    if(remote) node.className="remote";
    parent.appendChild(node);
    if(remote){
      if(/^nico:(?:sm|so|nm)\d{1,12}$/.test(remote.id)){
        player=createNicoPlayer(node,remote.id,{
          ready(){loaded(()=>player.playVideo());},playing:play,error(reason){
            if(reason==="player") rejected(0);
            fail("ニコニコ動画を再生できません");
          }
        });
      } else {
        // Keep recovery inside this media entry. A replacement must actually play
        // before it can take over the same mixer slot or NEXT token.
        let main, spare, watch, retry, deadline, verify, position=0, recovering=false, attempts=0;
        // Tell the operator when a manual TAKE is still waiting on the OBS
        // player. A preview or a queued, hidden deck is not proof of playback.
        let loading=false;
        loadingYT=()=>{
          if(parent!==current?.node || current.channels.length!==1) return;
          loading=true;
          report("YouTube 初回読み込み中（自動復旧 ON）");
        };
        if(requested) loadingYT();
        function discard(slot){
          if(!slot) return;
          clearTimeout(slot.cueTimer);
          slot.player?.destroy();
          slot.host.remove();
        }
        function cancelRecovery(){
          clearTimeout(watch);
          clearTimeout(verify);
          clearTimeout(retry);
          clearTimeout(deadline);
          retry=null;
          const old=spare;
          spare=null;
          discard(old);
        }
        disposeYT=()=>{
          cancelRecovery();
          clearTimeout(main?.cueTimer);
          main?.host.remove();
        };
        function sample(){
          let t;
          try { t=player?.getCurrentTime?.(); }
          catch { return false; }
          if(!Number.isFinite(t) || t<0 || Math.abs(position-t)<.05) return false;
          if(t===0 && position>0) return false;
          position=t;
          return true;
        }
        function progressed(){
          if(!sample()) return false;
          try { return player.getPlayerState()===window.YT.PlayerState.PLAYING; }
          catch { return false; }
        }
        function diagnostics(lag){
          let state, fraction, duration;
          try{
            state=player.getPlayerState?.();
            fraction=player.getVideoLoadedFraction?.();
            duration=player.getDuration?.();
          }catch{ /* An unresponsive iframe can still be replaced. */ }
          const buffering=state===window.YT.PlayerState.BUFFERING;
          const known=Number.isFinite(duration) && duration>0 && Number.isFinite(fraction) &&
            fraction>=0 && fraction<=1;
          const phase=buffering?"バッファ中":state===1?"再生位置停止":state===2?"一時停止":"応答待ち";
          const percent=known?" ／ 読込率 "+Math.round(100*fraction)+"%・位置 "+Math.round(100*position/duration)+"%":"";
          return {starved:buffering && known && fraction*duration<=position+1,
            text:phase+percent+" ／ タイマー遅延 "+Math.max(0,Math.round(lag))+"ms"};
        }
        function monitor(){
          clearTimeout(watch);
          watch=setTimeout(()=>{
            if(closed || !playing || retry || spare) return;
            if(sample()) monitor();
            else stalled();
          },2500);
        }
        function resumed(slot){
          if(slot===spare){
            const previous=main;
            spare=null;
            main=slot;
            player=slot.player;
            opacity(slot.host,1);
            discard(previous);
          }
          cancelRecovery();
          if(recovering || loading) report();
          loading=false;
          recovering=false;
          attempts=0;
          sample();
          play();
          monitor();
        }
        function retryLater(){
          clearTimeout(deadline);
          const old=spare;
          spare=null;
          discard(old);
          report("YouTubeの再接続待ち　"+Math.floor(position)+"秒地点から再試行します");
          retry=setTimeout(rebuild,Math.min(30000,5000*attempts));
        }
        function rebuild(){
          retry=null;
          if(closed || spare) return;
          if(playing && progressed()) return resumed(main);
          ++attempts;
          recovering=true;
          report("YouTube 再接続中　"+Math.floor(position)+"秒地点から復旧中");
          deadline=setTimeout(retryLater,15000);
          mount(true);
        }
        function stalled(){
          if(closed || !playing || retry || spare) return;
          clearTimeout(watch);
          sample();
          const since=performance.now();
          retry=setTimeout(()=>{
            if(closed) return;
            if(progressed()) return resumed(main);
            recovering=true;
            const info=diagnostics(performance.now()-since-3000);
            report("YouTube "+Math.floor(position)+"秒 ／ "+info.text+" ／ 再試行中");
            // Seeking back into an exhausted buffer can interrupt the pending
            // fetch. Give it a chance to finish and start failover sooner.
            retry=setTimeout(rebuild,info.starved?1500:5000);
            try{
              player.mute();
              if(!info.starved && position>0) player.seekTo(position,true);
              player.playVideo();
            }catch { /* A lost iframe will be replaced by the retry timer. */ }
          },3000);
        }
        retryInitial=()=>{
          if(closed || playing || !requested || attempts) return false;
          // Initial load also gets a second chance, without taking the previous video off air.
          rebuild();
          clearTimeout(deadline);
          timer=timeout();
          return true;
        };
        function mount(replacement){
          const slot={host:layer(node)};
          if(replacement){
            spare=slot;
            opacity(slot.host,0);
          } else main=slot;
          const valid=()=>!closed && (main===slot || spare===slot);
          const cued=()=>{
            if(!valid() || slot.cued) return;
            slot.cued=true;
            clearTimeout(slot.cueTimer);
            if(slot===spare) slot.player.playVideo();
            else loaded(()=>slot.player.playVideo());
          };
          const error=reason=>{
            if(!valid()) return;
            if(slot===spare && playing) retryLater();
            else if(slot===spare) return;
            else fail(reason);
          };
          youtube().then(YT=>{
            if(!valid()) return;
            const target=document.createElement("div");
            slot.host.appendChild(target);
            slot.player=new YT.Player(target,{
              width:"100%",height:"100%",videoId:remote.id,
              playerVars:{autoplay:0,mute:1,playsinline:1,origin:location.origin,controls:0,disablekb:1,fs:0,iv_load_policy:3,rel:0,cc_load_policy:0,
                ...(position>0?{start:Math.floor(position)}:{}),
                ...(repeat?{loop:1,playlist:remote.id}:{})},
              events:{
                onReady(e){
                  if(!valid()) return;
                  e.target.mute();
                  // BLITZ PULSE cues a muted single-item playlist on LOAD. A
                  // recovery iframe instead starts at the last known position.
                  if(!replacement && e.target.cuePlaylist){
                    slot.cueTimer=setTimeout(cued,2500);
                    try{
                      e.target.cuePlaylist([remote.id],0,0);
                      e.target.setLoop?.(repeat);
                    }catch{cued();}
                  }else cued();
                },
                onStateChange(e){
                  if(!valid()) return;
                  if(e.data===5) return cued();
                  if(!requested) return;
                  if(e.data===YT.PlayerState.PLAYING){
                    // A playVideo acknowledgement alone is not a recovery.
                    if(slot===main && playing && recovering && !progressed()){
                      clearTimeout(verify);
                      verify=setTimeout(()=>{
                        if(valid() && slot===main && recovering && progressed()) resumed(slot);
                      },500);
                      return;
                    }
                    resumed(slot);
                  }
                  else if(slot===main && e.data===YT.PlayerState.BUFFERING) stalled();
                  else if(slot===main && e.data===YT.PlayerState.ENDED){
                    cancelRecovery();
                    if(repeat){position=0;player.seekTo(0,true);player.playVideo();stalled();}
                    else fail("YouTube 再生終了");
                  }
                },
                onAutoplayBlocked(){error("YouTubeの自動再生がブロックされました");},
                onError(e){
                  if(!valid()) return;
                  if(slot===main) rejected(e.data);
                  if(playing && slot===main && e.data===5) stalled();
                  else error("YouTube エラー "+e.data);
                }
              }
            });
            if(slot===main) player=slot.player;
          }).catch(()=>error("YouTubeに接続できません"));
        }
        mount(false);
      }
      return entry;
    }
    node.muted=node.playsInline=true;
    node.preload="auto";
    const seek=Number.isFinite(source.start)?Math.max(0,now-source.start):source.seek;
    const received=performance.now();
    node.loop=repeat || !Number.isFinite(seek);
    node.onplaying=play;
    node.onerror=()=>fail("動画を再生できません");
    node.onended=()=>fail("");
    if(!node.src) node.src="/video?name="+encodeURIComponent(name);
    function begin(){
      if(closed) return;
      if(Number.isFinite(seek)){
        const position=seek+(performance.now()-received)/1000;
        if(position>=node.duration && (!repeat || !(node.duration>0))) return fail("");
        node.currentTime=repeat && node.duration>0 ? position%node.duration : position;
      }
      node.play().catch(()=>fail("動画を再生できません"));
    }
    if(standby){
      if(node.readyState>=3) loaded(begin);
      else node.oncanplay=()=>loaded(begin);
    } else if(!Number.isFinite(seek) || node.readyState>=1) begin();
    else node.onloadedmetadata=begin;
    return entry;
  }
  function channel(parent, changed, standby){
    let key, active, pending, activeKey, primed, primeId;
    let timedOut=false;
    function commit(next){
      const old=active;
      active=next;
      activeKey=next?key:null;
      pending=null;
      changed(old,next);
    }
    function load(source,now,wait){
        return media(parent,source,now,entry=>{
          if(entry===pending && timedOut){timedOut=false;report();}
          if(entry===pending) commit(entry);
        },(entry,reason)=>{
          if(entry===primed){
            entry.close();
            primed=null;
          } else if(entry===pending){
            entry.close();
            pending=null;
            timedOut=reason==="読込タイムアウト";
            if(standby) standby("読込失敗　"+reason);
            else report(reason+"　切替を保留しました");
          } else if(entry===active) {
            // A playing clip may end while its replacement is still buffering.
            active=null;
            changed(entry,null);
            if(reason) report(reason);
          }
        },wait);
    }
    return {
      prime(source){
        const id=source?.remote?.id || (source?.video ? "local:"+source.video : null);
        if(id===primeId) return;
        primed?.close();
        primed=null;
        primeId=id;
        if(id && id!==active?.remoteId && id!==pending?.remoteId){
          // Keep this iframe in its final mixer layer. Reparenting reloads it.
          primed=load({...source,play_id:0},0,()=>{});
        }
      },
      set(id, source, now){
        if(key===id) return;
        key=id;
        pending?.close();
        pending=null;
        if(!source || !(source.video || source.remote)) return commit(null);
        if(primed && (source.remote ? primed.remoteId===source.remote.id :
                      !primed.remoteId && primed.name===source.video)){
          pending=primed;
          primed=null;
          pending.start();
        }else pending=load(source,now,standby);
      },
      start(){standby=null;pending?.start();},
      retryTimeout(){
        // One retry per closed -> open transition. Never retry on every
        // meter update or retry a rejected embed.
        if(timedOut && !pending) key=undefined;
      },
      cancelLoad(){if(pending){pending.close();pending=null;key=activeKey;}},
      readyFor(id){return !!active && activeKey===id;},
      has(name){return active?.name===name || pending?.name===name;},
      get ready(){return !!active;},
      close(){primed?.close();pending?.close();active?.close();primed=pending=active=null;}
    };
  }
  let coveredAt=Infinity;
  visuals.sync({visual:"tunnel"});
  visuals.attach(stage,ms=>ms>=coveredAt && videoBus.style.opacity!=="0");
  window.liveFX?.attach(document.getElementById("master"));
  let effects=null;
  function syncEffects(data){
    if(!data.live_fx && visual===data.program.visual) return;
    if(data.live_fx) effects=data.live_fx;
    visual=data.program.visual;
    const fx=effects||{visual:"off"};
    const display=fx.visual!=="off" && fx.visual_mode!=="overlay";
    const base=display?(fx.resolved_visual||fx.visual):visual;
    visuals.sync({...fx,base_visual:base});
    if(effects) window.liveFX?.sync(effects);
    videoBus.style.opacity=display && fx.visual_mode==="always"?"0":"1";
  }
  let blackout, outgoing, visible, current, visual="tunnel", order=0;
  function switchView(next){
    clearTimeout(blackout);
    if(outgoing){outgoing.close();outgoing=null;}
    const old=visible;
    visible=next;
    if(next) next.node.style.zIndex=String(++order);
    const {style,ms}=transition;
    // Manual fader mixes can become transparent at any instant. For a solid
    // PLAY composite or a single clip, suspend only the hidden base canvas.
    coveredAt=next && !next.transparent ? performance.now()+(style==="cut"?0:ms)+200 : Infinity;
    if(style==="fade" && old!==next){
      outgoing=old;
      opacity(screen,0,ms/2);
      blackout=setTimeout(()=>{
        replace(old,next,"cut",0);
        outgoing=null;
        opacity(screen,1,ms/2);
      },ms/2);
    } else {
      opacity(screen,1,150);
      replace(old,next,style,ms);
    }
  }
  function mixer(follow){
    const node=layer(videoBus), group=layer(node), left=layer(group), right=layer(group);
    opacity(node,0);
    opacity(group,0);
    let levels, entered=false, closed=false, lastTotal=0, lastRight=0, updating=false;
    const keys=[null,null], retire=[null,null], open=[false,false];
    function retireHidden(i,ms){
      if(keys[i] || retire[i] || !channels[i].ready) return;
      retire[i]=setTimeout(()=>{
        retire[i]=null;
        if(!closed && !keys[i] && lastRight===1-i) channels[i].set(null,null);
      },ms+60);
    }
    function paint(){
      if(updating || closed || current!==view) return;
      const [a,b]=channels.map((ch,i)=>ch.readyFor(keys[i])?(levels?.[i]||0):0);
      const total=a+b;
      // Retain the last composite through a brief fader gap or a slow incoming player.
      // The server explicitly leaves this mixer after sustained audio silence.
      if(follow && !total) return;
      if(total){
        const ratio=b/total;
        const jump=follow && Math.abs(ratio-lastRight)>.98 && transition.style!=="cut";
        const ms=!lastTotal?0:jump?transition.ms:85;
        opacity(right,ratio,ms,"linear");
        lastRight=ratio;
        if(follow && (ratio===0 || ratio===1)) retireHidden(1-ratio,Math.max(ms,transition.ms));
      }
      opacity(group,total?1:0,follow?0:total&&lastTotal?85:220,"linear");
      lastTotal=total;
      if(!entered && (total || !levels?.some(v=>v>0) || !requested)){
        entered=true;
        switchView(view);
      }
    }
    let requested=false;
    const channels=[left,right].map(side=>channel(side,(old,next)=>{
      replace(old,next,transition.style==="cut"?"cut":"mix",old && (!follow || next)?transition.ms:0);
      paint();
    }));
    const view={node,channels,transparent:!follow,update(data){
      const {sources}=data.mix;
      levels=data.mix.levels;
      requested=!!levels?.some((v,i)=>v>0 && sources[i+1]);
      updating=true;
      channels.forEach((ch,i)=>{
        // A fader deck may wait longer than the clip. Keep it available
        // until unassigned, without looping manual TAKE or NEXT.
        const item=sources[i+1];
        const src=item ? {...item,deckLoop:true} : item;
        const up=levels?.[i]>0;
        if(!follow && up && !open[i]) ch.retryTimeout();
        open[i]=up;
        keys[i]=src?JSON.stringify(src):null;
        if(src && retire[i]){clearTimeout(retire[i]);retire[i]=null;}
        if(!follow || src) ch.set(keys[i],src,data.now);
        else ch.cancelLoad();
        // Keep the cued player in its final layer. Only a released source
        // reaches set() above and can call start() on the waiting player.
        if(!follow) ch.prime(data.mix.cued?.[i+1]);
      });
      updating=false;
      paint();
    },close(){
      closed=true;
      retire.forEach(id=>clearTimeout(id));
      channels.forEach(ch=>ch.close());
      node.remove();
    }};
    return view;
  }
  function program(standby){
    const node=layer(videoBus);
    opacity(node,0);
    let entered=false, target;
    const ch=channel(node,(old,next)=>{
      if(current!==view){old?.close();next?.close();return;}
      if(!entered && next){
        opacity(next.node,1);
        entered=true;
        switchView(view);
      } else if(!next){
        if(old) opacity(old.node,1);
        if(entered || !target.video && !target.remote){
          entered=false;
          switchView(null);
        }
        if(old) setTimeout(old.close,transition.ms+60);
      }
    },standby);
    const view={node,channels:[ch],update(data){
      target=data.program;
      ch.set(target.number,target,data.now);
    },close(){ch.close();node.remove();}};
    return view;
  }
  let lastKey="", queued, preparedMix, deckPreload={};
  function prepareDecks(data){
    if(data.deck_preload) deckPreload=data.deck_preload;
    const live=!!data.mix?.follow_play;
    if(!live && !deckPreload[1] && !deckPreload[2]){
      preparedMix?.close();
      preparedMix=null;
      return;
    }
    const view=live?current:(preparedMix??=mixer(true));
    const used=new Set([data.program.remote?.id,data.standby?.remote?.id,
      data.mix?.sources[1]?.remote?.id,data.mix?.sources[2]?.remote?.id]);
    view.channels.forEach((ch,i)=>{
      const source=deckPreload[i+1];
      const id=source?.remote?.id;
      ch.prime(id && !used.has(id) ? source : null);
      if(id) used.add(id);
    });
  }
  function prepareNext(item){
    if(queued?.token===item?.token) return;
    queued?.close();
    queued=null;
    if(!item) return;
    const view=program(text=>{
      if(queued!==view) return;
      if(text.startsWith("読込失敗")) view.failed=true;
      if(parent!==window) parent.postMessage({standby:{token:item.token,text}},location.origin);
      else feedback({token:item.token,next:text});
    });
    queued=view;
    view.token=item.token;
    view.update({program:{...item,number:item.token}});
  }
  function show(data){
    const p=data.program;
    syncEffects(data);
    if("fx_clock" in data){
      visuals.clock(data.fx_clock);
      window.liveFX?.clock(data.fx_clock);
    }
    transition=data.transition||transition;
    const key=data.mix?(data.mix.follow_play?"play-mix":"mix"):JSON.stringify([p.number,p.video,p.remote?.id,p.visual,p.start,p.token]);
    if(key!==lastKey){
      report();
      if(current && current!==visible) current.close();
      if(!data.mix && queued && !queued.failed && queued.token===p.token){
        current=queued;
        queued=null;
        current.channels[0].start();
      } else if(data.mix?.follow_play && preparedMix){
        current=preparedMix;
        preparedMix=null;
      } else current=data.mix?mixer(data.mix.follow_play):program();
      lastKey=key;
    }
    if(data.mix || !current.token) current.update(data);
    prepareNext(data.standby);
    if(parent===window) prepareDecks(data);
    if(data.preload) prepare(data.preload);
  }
  function prepare(names){
    for(const [name,node] of cache){
      if(names.includes(name)) continue;
      node.removeAttribute("src");
      node.load();
      cache.delete(name);
    }
    for(const name of names){
      if(cache.has(name)||current?.channels.some(ch=>ch.has(name))) continue;
      const video=document.createElement("video");
      video.preload="auto";
      video.muted=true;
      video.src="/video?name="+encodeURIComponent(name);
      video.load();
      cache.set(name,video);
    }
  }
  function connect(){
    const ws=new WebSocket("ws://"+location.host+"/live?view="+(parent===window?"output":"monitor")+"&mix=2&fx=1&player=3");
    socket=ws;
    ws.onopen=()=>feedback(lastReport);
    ws.onmessage=e=>{
      const data=JSON.parse(e.data);
      visuals.meter(data);
      show(data);
    };
    ws.onclose=()=>{
      visuals.meter({pulse:0,bands:Array(48).fill(0)});
      setTimeout(connect,1200);
    };
  }
  connect();
})();
