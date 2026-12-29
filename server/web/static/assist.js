(() => {
  const tr=window.assistText || (value=>value);
  const notice=tr.status || tr;
  const $ = id => document.getElementById(id);
  let state, cue, ready = false, taking = false, external = false;
  let sequence = 0, timer, outputError = "", previousInput = "";
  let deckPick=null, changing=false, nextMessage={};
  let mapKey="", mapRequest=0;
  const titleOf=item=>item?.remote?.title || item?.video || "";
  const showError = text => { $("error").textContent = text; };
  const run = fn => async () => {
    showError("");
    try { await fn(); } catch (e) { showError(e.message); }
  };
  async function api(path, params={}, body=null) {
    const r = await fetch("/"+path+"?"+new URLSearchParams(params), body === null ? {} : {
      method:"POST", headers:{"X-Assist":"1","Content-Type":"application/json"}, body:JSON.stringify(body)
    });
    const result = await r.json();
    if (!r.ok) throw Error(notice(typeof result.detail==="string" ? result.detail : "") || tr("操作に失敗しました。"));
    return result;
  }
  async function post(path, params={}, body={}) {
    const result = await api(path, params, body);
    await refresh();
    return result;
  }
  async function devices() {
    const items = await api("devices");
    const old = state?.input || $("input").value;
    $("input").replaceChildren(new Option(tr("録音入力を選択"), ""));
    for(const item of items) $("input").add(new Option(item.name,item.id));
    $("input").value = items.find(d=>d.id===old)?.id ||
      items.find(d=>/syncroom/i.test(d.name))?.id || "";
  }
  function buttons() {
    if (!state) return;
    $("take").disabled = !ready || !cue || taking || state.held;
    if($("remoteTake")) $("remoteTake").disabled=$("take").disabled;
    $("generate").disabled = state.held || taking;
    $("external").disabled = external || !!state.track || state.seconds<6;
    $("remember").disabled = !state.track || !!cue?.remote || !!deckPick;
    $("queue").disabled=$("take").disabled;
    $("saveVideo").disabled=!mapKey || !ready || !cue || taking || state.held;
    $("rememberRow").hidden=!!deckPick || !!cue?.remote;
    $("saveDeck").disabled=$("saveVideo").disabled;
    $("assign").disabled=$("take").disabled || ![1,2].includes(deckPick?.deck);
    $("deckPick").hidden=!deckPick;
    const who=deckPick?.dj?"DJ "+deckPick.dj+" · ":"";
    $("pickInfo").textContent=deckPick?who+(deckPick.deck?"Deck "+deckPick.deck:tr("デッキ未確定"))+" ／ "+deckPick.title:"";
    $("assign").textContent=deckPick?.deck?"Deck "+deckPick.deck+tr(" 今回だけ割り当て"):tr("割り当て不可");
    $("standby").hidden=state.standby===undefined;
    $("nextTitle").textContent=$("nextTitle").title=titleOf(state.standby)||tr("空き");
    $("queue").textContent=state.standby?tr("待機を入れ替え"):tr("待機に入れる");
    for(const id of ["queue","assign"]){
      if($(id+"Remote")){
        $(id+"Remote").disabled=$(id).disabled;
        $(id+"Remote").textContent=$(id).textContent;
      }
    }
    $("nextStatus").textContent=!state.standby?tr("次の1本を待機"):nextMessage.token===state.standby.token?notice(nextMessage.text):tr("読込中…");
    $("playNext").disabled=!state.standby || taking || state.held;
    $("cancelNext").disabled=!state.standby || taking;
    $("auto").disabled = state.auto===undefined || (!state.auto && state.held);
    $("auto").setAttribute("aria-pressed",!!state.auto);
    $("auto").textContent = state.auto ? tr("音声自動 ON") : tr("音声自動 OFF");
    $("approve").disabled = !!deckPick || state.auto===undefined || !state.track || !!cue?.remote || $("take").disabled || cue?.video===state.approved;
    $("revoke").disabled = !state.approved || state.held;
    $("approved").textContent = state.approved ? tr("自動許可済み　")+state.approved :
      state.allow_clips ? tr("動画の音声が一致したら自動出力") : tr("自動時は未許可の曲に生成映像を表示");
    $("approved").title = state.approved || "";
    $("allowClips").disabled=!state.clips || (!state.allow_clips && state.held);
    $("allowClips").setAttribute("aria-pressed",!!state.allow_clips);
    $("allowClips").textContent=tr("動画の音声一致 ")+(state.allow_clips?"ON":"OFF");
    $("matchInfo").textContent=state.matched?tr("音声一致　")+state.matched:tr("フォルダ単位の自動出力");
    $("matchInfo").title=state.matched || "";
    $("hold").setAttribute("aria-pressed",state.held);
    $("hold").textContent = state.held ? tr("HOLD 解除") : "HOLD";
  }
  // Keep the visible preview independent from the current search/TAKE selection.
  let showing=null;
  visuals.sync({visual:"tunnel"});
  visuals.attach($("previewStage"));
  function disposePreview(item){
    if(!item || item.closed) return;
    item.closed=true;
    clearTimeout(item.timeout);
    item.player?.destroy();
    if(item.local){
      item.local.onplaying=item.local.onerror=item.local.onwaiting=null;
      item.local.pause();
      item.local.removeAttribute("src");
      item.local.load();
    }
    item.frame.remove();
  }
  function clearCue() {
    if(cue!==showing) disposePreview(cue);
    if(cue?.remote) $("watch").replaceChildren();
    cue=null;
    ready=false;
    $("cue").textContent=showing?tr("再生継続中 ／ ")+titleOf(showing):tr("生成映像 ／ 下の候補から映像を選択");
    buttons();
  }
  function beginPreview(item){
    clearCue();
    const frame=document.createElement("div");
    frame.className="media";
    $("preview").appendChild(frame);
    cue={...item,frame};
    $("cue").textContent=tr("読込中 ／ ")+titleOf(cue);
    previewTimeout(cue);
    buttons();
    return cue;
  }
  function previewTimeout(item){
    if(item.closed || item.timeout) return;
    item.timeout=setTimeout(()=>previewFailed(item,tr("プレビューの読み込みが止まりました。")),15000);
  }
  function previewFailed(item,message){
    if(item.closed) return;
    if(showing===item){
      showing=null;
      $("previewBG").style.opacity="1";
    }
    disposePreview(item);
    if(cue===item) clearCue();
    if(!cue && !showing) $("cue").textContent=tr("生成映像 ／ 下の候補から映像を選択");
    if(message) showError(message);
  }
  function previewPlaying(item){
    if(item.closed) return;
    clearTimeout(item.timeout);
    item.timeout=null;
    if(cue!==item) return;
    if(showing!==item) disposePreview(showing);
    showing=item;
    item.frame.className="media visible";
    $("previewBG").style.opacity="0";
    $("cue").textContent=titleOf(item);
    ready=true;
    buttons();
  }
  function preview(item, response, button) {
    if((!deckPick && response.revision!==state.revision) || response.generation!==state.generation) return;
    const current=beginPreview({video:item.video});
    for(const b of $("list").children) b.setAttribute("aria-selected",b===button);
    const player=current.local=document.createElement("video");
    current.frame.appendChild(player);
    player.muted=player.loop=player.playsInline=true;
    player.onplaying=()=>previewPlaying(current);
    player.onwaiting=()=>previewTimeout(current);
    player.onerror=()=>previewFailed(current,tr("この動画を再生できません。"));
    player.src="/video?name="+encodeURIComponent(item.video);
    player.play().catch(()=>previewFailed(current,tr("この動画を再生できません。")));
  }
  async function candidates() {
    const seq=++sequence;
    const data=await api("candidates",{q:$("search").value});
    if(seq!==sequence || (!deckPick && data.revision!==state.revision) || data.generation!==state.generation) return;
    $("list").replaceChildren();
    data.items.forEach((item,i)=>{
      const button=document.createElement("button"),key=document.createElement("kbd");
      key.textContent=i+1;
      const text=document.createElement("span");
      text.textContent=item.video;
      if(item.tag) {
        const tag=document.createElement("small");
        tag.textContent=tr(item.tag);
        text.appendChild(tag);
      }
      button.append(key,text);
      button.onclick=()=>preview(item,data,button);
      $("list").appendChild(button);
    });
    if(!data.items.length) {
      const p=document.createElement("p");
      p.textContent=!state.videos?tr("音源・映像設定から映像フォルダを選択してください。"):
        state.track||$("search").value?tr("一致する映像がありません。別のキーワードで検索できます。"):
        tr("曲を認識すると候補が表示されます。手動検索もできます。");
      $("list").appendChild(p);
    }
  }
  let requestId=0;
  $("pulseDB").onchange=run(()=>post("pulse-db",{enabled:$("pulseDB").checked}));
  function monitor(){
    $("pulseRow").hidden=!state.pulse_db;
    if(state.pulse_db){
      const db=state.pulse_db;
      $("pulseDB").checked=db.enabled;
      $("pulseCount").textContent=notice(db.error) || (db.enabled?db.count+tr(" 件 ／ 読み取り専用・先頭5文字一致も対象"):"OFF");
    }
    visuals.sync({visual:state.program.visual});
    window.fxAdmin?.sync(state.live_fx);
    const obs=state.output_reports?.filter(r=>r.obs) || [];
    const ready=!!obs.length && !state.legacy_obs && obs.every(r=>r.fx && r.player_version>=3);
    $("obsState").textContent=ready?tr("OBS 接続"):state.legacy_obs||obs.length?tr("OBS 要更新"):tr("OBS 未確認");
    $("obsState").dataset.live=String(ready);
    const next=state.output_reports?.find(r=>r.token===state.standby?.token && r.next);
    if(next) nextMessage={token:next.token,text:next.next};
  }
  let renderedLoads="";
  let lastBalance;
  function balance(mix){
    const [a,b]=[0,1].map(i=>mix?.sources?.[i+1]?mix.levels?.[i]||0:0);
    const left=a+b?Math.round(100*a/(a+b)):null;
    if(left===lastBalance) return;
    lastBalance=left;
    $("balance").hidden=!(a+b);
    if(!(a+b)) return;
    $("mixLeft").textContent="D1  "+left+"%";
    $("mixRight").textContent=(100-left)+"%  D2";
    $("mixBar").style.width=left+"%";
  }
  function transitions(){
    const t=state.transition;
    $("transitions").hidden=!t;
    if(!t || changing) return;
    $("silenceLabel").style.display=state.silence_enabled===undefined?"none":"";
    $("silence").checked=!!state.silence_enabled;
    $("style").value=t.style;
    $("duration").value=String(t.ms);
    $("mixMode").value=t.fader;
    $("style").disabled=state.held;
    $("duration").disabled=state.held || t.style==="cut";
    $("mixMode").disabled=state.held || !state.linked;
    const mix=state.mix;
    balance(mix);
    $("mixState").textContent=state.held?"HOLD":state.idle?tr("無音"):mix?.levels?tr("MIX 目標"):"";
    $("mixHint").textContent=state.idle?tr("無音検出 ／ 生成映像を出力中"):state.held?tr("HOLD ／ 切替停止中"):t.fader==="play"?
      tr("PLAY 自動MIX ／ 手動割り当て優先・VJ DBが1本のときも本番出力"):!mix?"":!mix.levels?
      tr("MIDI待ち　使用するフェーダーを一度ずつ動かしてください"):
      !Object.keys(mix.sources).length && Object.keys(mix.cued||{}).length?tr("コントローラーのPLAYを押してください"):
      !Object.keys(mix.sources).length?tr("DJ LOADの曲を選んで映像を割り当ててください"):tr("Deck 1＝左　Deck 2＝右 ／ 手動TAKEで連動解除");
    if(mix?.follow_play && !state.held){
      const [a,b]=mix.levels.map((v,i)=>mix.sources[i+1]?v:0);
      $("mixHint").textContent=a+b?tr("再生デッキとフェーダーに連動中"):tr("次のデッキ待ち ／ 直前の映像を保持中");
    }
    for(const i of [1,2]){
      const source=state.assigned[i]||mix?.sources[i];
      $("slot"+i).textContent=$("slot"+i).title="Deck "+i+"　"+(titleOf(source)||tr("映像未設定"));
      $("clear"+i).disabled=!state.assigned[i]||state.held;
    }
  }
  $("silence").onchange=run(()=>post("silence",{enabled:$("silence").checked}));
  for(const id of ["style","duration","mixMode"]) $(id).onchange=run(async()=>{
    changing=true;
    try{
      await post("transition",{},{style:$("style").value,ms:Number($("duration").value),fader:$("mixMode").value});
    }finally{changing=false;transitions();}
  });
  function pickDeck(row){
    deckPick=row;
    mappingTarget();
    $("search").value=row.title;
    $("search").oninput();
    clearCatalog();
    $("words").value=[row.artist,row.title].filter(Boolean).join(" ");
    workspace("browse");
  }
  let srRevision, srFields, srDirty=false;
  const SR_SELF=-1;
  const srName=m=>m===SR_SELF?tr("自分（このPC）"):tr("メンバー ")+m;
  function srPlan(){
    const members=srFields.map(f=>Number(f.pick.value));
    const used=members.filter(Boolean);
    const live=state.dj_live, active=live && members[live-1];
    $("srLocal").hidden=!members.includes(SR_SELF);
    if($("srLocal").hidden) $("srMonitor").checked=false;
    const monitor=$("srMonitor").checked;
    const invalid=new Set(used).size!==used.length?tr("自分と各メンバーはそれぞれ1枠までです。"):
      !used.length?tr("DJごとに音声の割り当てを選んでください。"):
      live && !active?tr("本番のDJ ")+live+tr(" にも割り当てが必要です。"):"";
    const muted=members.flatMap((m,i)=>m && (m!==SR_SELF || monitor) && i+1!==live?["DJ "+(i+1)]:[]);
    const plan=(live?tr("本番 DJ ")+live+" → "+srName(active):tr("本番DJ未選択"))+
      (muted.length?tr("　／　音量0 → ")+muted.join("・"):"");
    const message=!("self_monitor" in state.syncroom)?
      tr("「自分」を使うにはVJ ASSISTの再起動が必要です。"):invalid || plan;
    if($("srPlan").textContent!==message) $("srPlan").textContent=message;
    $("srPlan").dataset.error=String(!!invalid && !!used.length);
    $("srApply").disabled=state.held || !!invalid;
    srFields.forEach(({box,gain},i)=>{
      const self=members[i]===SR_SELF;
      box.dataset.self=String(self);
      gain.hidden=self && !monitor;
    });
  }
  function syncroomPanel(sr){
    $("srPanel").hidden=!sr;
    if(!sr) return;
    if(!srFields){
      const edit=()=>{
        srDirty=true;
        $("srNotice").textContent=tr("変更は未適用です。");
        srPlan();
      };
      $("srMonitor").onchange=edit;
      srFields=Array.from({length:6},(_,i)=>{
        const box=document.createElement("div"),label=document.createElement("b");
        const pick=document.createElement("select"),vol=document.createElement("input");
        const level=document.createElement("output"),gain=document.createElement("label");
        label.textContent="DJ "+(i+1);
        pick.setAttribute("aria-label",label.textContent+tr(" のSYNCROOMメンバー"));
        pick.add(new Option(tr("未割り当て"),"0"));
        if("self_monitor" in sr) pick.add(new Option(srName(SR_SELF),String(SR_SELF)));
        for(let n=1;n<=5;n++)pick.add(new Option(tr("メンバー ")+n,String(n)));
        vol.type="number";vol.min="1";vol.max="127";vol.step="1";
        vol.setAttribute("aria-label",label.textContent+tr(" の本番音量"));
        gain.append(tr("本番"),vol);
        box.append(label,pick,gain,level);
        $("srRoutes").append(box);
        pick.onchange=vol.oninput=edit;
        return {box,pick,vol,level,gain};
      });
      $("srApply").onclick=run(async()=>{
        await post("dj/syncroom",{},{
          members:srFields.map(f=>Number(f.pick.value)),
          volumes:srFields.map(f=>f.gain.hidden?74:Number(f.vol.value)),
          self_monitor:$("srMonitor").checked
        });
        $("srNotice").textContent=tr("適用済み。SYNCROOM側のフェーダーを確認してください。");
      });
      $("srStop").onclick=run(async()=>{
        await post("dj/syncroom/stop");
        $("srNotice").textContent=tr("送信を停止しました。音量は手動で戻してください。");
      });
      $("srPrepare").onclick=run(async()=>{
        await post("dj/syncroom/prepare");
        $("srNotice").textContent=tr("専用ポート準備済み。MIDI IN を確認してください。");
      });
    }
    $("srStop").disabled=!sr.enabled;
    $("srState").dataset.error=String(!!sr.error);
    $("srState").textContent=notice(sr.error) || (!sr.enabled?"OFF":sr.fading?tr("ON　フェード中"):
      state.dj_live?"ON　DJ "+state.dj_live+" → "+srName(sr.members[state.dj_live-1]):tr("ON　本番DJ未選択"));
    srFields.forEach(({pick,vol,level},i)=>{
      if(sr.revision!==srRevision){
        pick.value=sr.members[i];vol.value=sr.volumes[i];
      }
      const m=sr.members[i];
      level.textContent=m===SR_SELF && !sr.self_monitor?tr("自分の音量は手動"):
        m?(m===SR_SELF?tr("モニター"):"M"+m)+tr("  送信 ")+(sr.levels[m]??"—"):"—";
    });
    if(sr.revision!==srRevision){
      srDirty=false;
      $("srMonitor").checked=!!sr.self_monitor;
      $("srNotice").textContent="";
      srRevision=sr.revision;
    }
    srPlan();
  }
  let rosterKey="";
  function showRoster(){
    const roster=state.dj_roster||[];
    $("lineup").hidden=!roster.length;
    if(roster.length) syncroomPanel(state.syncroom);
    const key=JSON.stringify([roster,state.held,state.invite_ready,state.syncroom?.revision]);
    if(key===rosterKey) return;
    rosterKey=key;
    if(!roster.length) return;
    $("djCount").textContent=roster.filter(s=>s.connected).length+tr(" / 6 接続　")+
      (state.dj_live?tr("本番 DJ ")+state.dj_live:tr("本番DJ未選択"));
    $("guests").replaceChildren();
    for(const {dj,connected,live,tracks,midi,waiting} of roster){
      const box=document.createElement("div"), name=document.createElement("b");
      box.dataset.live=String(live);
      name.textContent="DJ "+dj+"　"+(live?tr("● 本番"):connected?tr("接続済み"):tr("未接続"));
      box.append(name);
      const copy=document.createElement("button");
      copy.disabled=!state.invite_ready;
      copy.textContent=tr("招待コードをコピー");
      copy.onclick=run(async()=>{
        const {code}=await api("dj/invitation",{dj},{});
        await navigator.clipboard.writeText(code);
        copy.textContent="DJ "+dj+tr(" コピー済み");
        setTimeout(()=>copy.textContent=tr("招待コードをコピー"),1800);
      });
      const select=document.createElement("button");
      select.textContent=live?tr("本番連動中"):tr("本番DJにする");
      const sr=state.syncroom, member=sr?.members[dj-1];
      select.disabled=!connected || live || state.held || (sr?.enabled && (!member || !!sr.error));
      if(sr?.enabled) name.textContent+=member===SR_SELF?tr(" · 自分"):member?" · M"+member:tr(" · 音声未設定");
      select.onclick=run(()=>{
        if(state.syncroom?.enabled && srDirty) throw Error(tr("SYNCROOMの変更を適用してから切り替えてください。"));
        return post("dj/live",{dj});
      });
      box.append(copy,select);
      if(connected){
        const note=document.createElement("small");
        note.textContent=(midi==="connected"?tr("MIDI 接続"):tr("MIDI 待ち"))+(tracks.length?"":tr(" ／ LOAD 待ち"));
        if(waiting) note.textContent+=tr(" ／ デッキ未確定　")+waiting.title;
        box.append(note);
      }
      for(const row of tracks){
        const pick=document.createElement("button");
        pick.textContent=(row.assigned?"✓ ":"")+"D"+row.deck+(row.playing?" ▶ ":"　")+row.title;
        pick.title=[row.artist,row.title].filter(Boolean).join(" ／ ");
        pick.onclick=()=>pickDeck(row);
        box.append(pick);
      }
      $("guests").append(box);
    }
  }
  function showLoads(){
    showRoster();
    $("loads").hidden=!state.linked;
    if(!state.linked) return;
    const rows=state.dj_loads || [];
    const waiting=rows.find(row=>row.deck==null);
    $("placement").hidden=!waiting || !["test","local"].includes(state.link_mode);
    for(const i of [1,2]){
      $("place"+i).disabled=state.held;
      $("place"+i).onclick=run(async()=>{
        if(waiting) await post("dj/place",{},{deck:i,title:waiting.title,artist:waiting.artist});
      });
    }
    const checks=Object.entries(state.deck_checks||{});
    $("loadSource").textContent=checks.length?
      tr("自動判定")+"　"+checks.map(([deck,label])=>"D"+deck+" "+notice(label)).join("　／　"):
      state.link_mode==="local"?tr("このPC ／ 外部DJ未接続"):state.link;
    const signature=JSON.stringify([rows,state.link,!!state.dj_loads,state.dj_live]);
    if(renderedLoads===signature) return;
    renderedLoads=signature;
    $("deckTracks").replaceChildren();
    if(!rows.length){
      const note=document.createElement("small");
      note.textContent=state.dj_loads?tr("曲情報の受信待ち　")+state.link:tr("LOAD一覧はVJ ASSIST再起動後に表示されます。");
      $("deckTracks").appendChild(note);
    }
    for(const row of rows){
      const btn=document.createElement("button"),deck=document.createElement("b"),info=document.createElement("small");
      btn.dataset.master=String(row.master);
      deck.textContent=row.deck?"Deck "+row.deck+(row.master?" · MASTER":"")+(row.playing?" · PLAY":""):tr("デッキ未確定");
      info.textContent=[row.artist,notice(row.status),tr("クリックで検索欄に反映")].filter(Boolean).join("　／　");
      btn.append(deck,row.title,info);
      btn.title=[row.artist,row.title].filter(Boolean).join(" / ");
      btn.onclick=()=>pickDeck({...row,dj:state.dj_live});
      $("deckTracks").appendChild(btn);
    }
  }
  // Handle older Senders even if the running server predates the field filter.
  function hideOpaqueTracks(next){
    const opaque=row=>row && [row.title,row.artist].some(s=>/^\s*\$A\d+:/i.test(s));
    const clean=rows=>(rows||[]).filter(row=>!opaque(row));
    if(next.dj_loads?.some(opaque)){
      next.dj_loads=clean(next.dj_loads);
      next.link+=tr(" ／ 曲名を取得できません。DJ Senderの自動照合を確認してください");
    }
    for(const seat of next.dj_roster||[]){
      if(opaque(seat.waiting)) seat.waiting=null;
      seat.tracks=clean(seat.tracks);
    }
  }
  async function refresh() {
    const id=++requestId;
    const next=await api("status");
    if(id!==requestId) return;
    const changedLanguage = !savingLanguage && tr.change?.(next.language);
    if(changedLanguage) relabel();
    next.link=notice(next.link);
    hideOpaqueTracks(next);
    const first=!state;
    if(!first && next.mapping_revision!==state.mapping_revision) mapKey="";
    const rows=deckPick?.dj && deckPick.dj!==next.dj_live?
      next.dj_roster?.find(s=>s.dj===deckPick.dj)?.tracks:next.dj_loads;
    const lost=deckPick && (!next.linked || !rows?.some(row=>
      row.deck===deckPick.deck && row.artist===deckPick.artist && row.title===deckPick.title));
    const updated=first || lost || next.generation!==state.generation || (!deckPick && next.revision!==state.revision);
    const changed=state && next.program.number!==state.program.number;
    state=next;
    monitor();
    if(first){
      $("music").value=state.music;
      $("videos").value=state.folder;
      $("settings").hidden=!!((state.count || state.clips) && state.videos);
    }
    if(first || changed) $("visual").value=state.program.visual;
    const p=state.progress;
    $("collection").disabled=p.running || state.auto===undefined;
    $("clips").disabled=p.running || !state.videos || state.clips===undefined;
    $("indexed").textContent=tr("動画の音声 ")+(state.clips||0)+tr(" 本を登録済み");
    $("link").textContent=state.link;
    if(state.linked && state.link_mode) $("djMode").value=state.link_mode;
    djFields();
    transitions();
    showLoads();
    $("djHost").disabled=$("djKey").disabled=$("useCollection").disabled=state.linked;
    if(state.linked) $("useCollection").checked=state.use_collection;
    $("prepared").textContent=state.prepared?.length?tr("準備済み　")+state.prepared.join(" / "):tr("曲名とアーティストが指紋DBで一意に一致し、許可された映像を準備します。");
    $("djStatus").textContent=state.linked?[state.link,tr("準備 ")+state.prepared.length+tr(" 本"),notice(state.cue_note)].join("　"):"";
    $("index").textContent=p.running?tr("登録を中断"):tr("指紋を追加・更新");
    $("progress").textContent=tr("登録済み ")+state.count+tr(" 曲　")+(p.total===undefined?"":
      (p.collection?"rekordbox　":p.clips?tr("動画の音声　"):"")+(p.cancelled||p.aborted?tr("中断　"):p.running?tr("処理中　"):tr("完了　"))+p.done+" / "+p.total+
      tr("　変更なし ")+p.skipped+tr("　失敗 ")+p.errors+"　"+notice(p.failure)+
      (p.excluded===undefined?"":tr("　対象外 ")+p.excluded+tr("　不明 ")+p.missing+tr("　重複 ")+p.duplicates));
    $("files").textContent=state.videos+tr(" 本　")+state.folder;
    $("count").textContent=tr("音源 ")+state.count+tr(" 曲 / 映像 ")+state.videos+tr(" 本");
    const obsReports=state.output_reports?.filter(r=>r.obs) || [];
    const airError=obsReports.length ? obsReports.find(r=>r.outputError)?.outputError :
      state.output_reports?.find(r=>r.outputError)?.outputError || outputError;
    $("air").textContent=notice(airError) || (state.mix && ("MIX　"+[1,2].map(i=>titleOf(state.mix.sources[i])||"—").join(" ／ "))) || state.program.remote?.title || state.program.video ||
      tr("生成映像　")+Array.from($("visual").options).find(o=>o.value===state.program.visual)?.text;
    $("listen").textContent=state.input?tr("受信停止"):tr("受信開始");
    $("input").disabled=!!state.input;
    if(state.input && previousInput!==state.input) $("input").value=state.input;
    previousInput=state.input;
    $("network").textContent=state.input?tr("● 受信中"):tr("○ 待機中");
    if(state.error) showError(notice(state.error));
    const hit=state.track;
    $("detect").textContent=hit?tr("ローカル一致　推定 ")+hit.position.toFixed(1)+tr(" 秒付近"):tr("ローカル音声認識");
    const windowSeconds=state.clips?3:6;
    $("track").textContent=hit?.title || (!state.input?tr("入力待ち"):!state.count && !state.clips?tr("音源未登録"):
      state.seconds<windowSeconds?tr("音声を待っています　")+state.seconds+" / "+windowSeconds+tr(" 秒"):tr("照合中・曲未確定"));
    $("artist").textContent=hit?.artist || "";
    buttons();
    if(updated){
      await backToTrack();
    } else mappingTarget();
  }
  async function backToTrack(){
    deckPick=null;
    mappingTarget();
    clearTimeout(timer);
    clearCue();
    clearCatalog();
    $("words").value=[state.track?.artist,state.track?.title].filter(Boolean).join(" ");
    $("list").replaceChildren();
    $("search").value="";
    await candidates();
  }
  $("back").onclick=run(backToTrack);
  function command(video=false) {
    return {video:video?cue.video:"",visual:$("visual").value,program:state.program.number,
      generation:state.generation,revision:state.revision,remember:video && !deckPick && !!state.track && $("remember").checked};
  }
  function selection(){
    const cmd=command(!cue.remote);
    if(cue.remote){
      cmd.remote_id=cue.remote.id;
      cmd.remote_title=cue.remote.title.slice(0,300);
    }
    return cmd;
  }
  function mappingTarget(){
    const target=deckPick || state.track;
    const key=target?.title && state.silence_enabled!==undefined ? JSON.stringify({
      from_deck:!!deckPick,dj:deckPick?.dj,deck:deckPick?.deck??null,artist:target.artist||"",title:target.title
    }):"";
    if(key===mapKey) return;
    mapKey=key;
    ++mapRequest;
    $("mapping").hidden=!key;
    $("deckSaved").textContent="";
    $("saved").replaceChildren();
    if(!key) return;
    $("mapTarget").textContent=(deckPick?.dj?"DJ "+deckPick.dj+" · ":"")+
      (deckPick?(deckPick.deck?"Deck "+deckPick.deck:tr("未確定")):tr("認識曲"))+
      "　"+[target.artist,target.title].filter(Boolean).join(" ／ ");
    run(()=>savedVideos("list"))();
  }
  async function savedVideos(action, remove_id){
    if(!mapKey) return;
    const seq=++mapRequest;
    const cmd=action==="save"?selection():command();
    const items=await api("saved",{},{...cmd,...JSON.parse(mapKey),remember:false,action,remove_id});
    if(seq!==mapRequest) return;
    if(deckPick){
      const label=items[0]?.pulse?"BLITZ PULSE":"VJ DB";
      $("deckSaved").textContent=!items.length?tr("未登録 ／ 次回も使うにはVJ DBに保存"):
        items.length>1?tr("候補 ")+items.length+tr(" 本 ／ 自動切替は保留"):
        label+(items[0].disabled?tr(" ／ 利用不可"):items[0].prefix?tr(" ／ 先頭5文字一致"):tr(" ／ 登録済み"));
    }
    $("saved").replaceChildren();
    if(!items.length) $("saved").textContent=tr("保存済みの映像なし");
    for(const item of items){
      const row=document.createElement("div"),open=document.createElement("button"),remove=document.createElement("button");
      row.className="row";
      const kind=item.remote?(item.remote.id.startsWith("nico:")?tr("ニコニコ"):"YouTube"):tr("ローカル");
      open.textContent=(item.disabled?tr("利用不可　"):"▶ ")+(item.pulse?"BLITZ PULSE　":"")+(item.prefix?tr("先頭5文字一致　"):"")+kind+"　"+titleOf(item);
      open.title=item.prefix || titleOf(item);
      open.disabled=item.disabled;
      open.onclick=()=>item.remote?watch(item.remote):preview(item,state,open);
      remove.textContent=tr("登録解除");
      remove.hidden=!!(item.prefix || item.alias || item.pulse);
      remove.onclick=run(()=>savedVideos("remove",item.key));
      row.append(open,remove);
      $("saved").appendChild(row);
    }
  }
  $("saveVideo").onclick=run(()=>savedVideos("save"));
  $("saveDeck").onclick=$("saveVideo").onclick;
  function slot(row){
    return {dj:row.dj??state.dj_live,deck:row.deck,artist:row.artist,title:row.title};
  }
  for(const i of [1,2]) $("clear"+i).onclick=run(async()=>{
    const row=state.dj_loads.find(r=>r.deck===i);
    if(row) await post("assign",{},{...command(),...slot(row)});
  });
  $("assign").onclick=run(()=>post("assign",{},{...selection(),remember:false,...slot(deckPick)}));
  $("queue").onclick=run(()=>post("standby",{},{...selection(),remember:false}));
  for(const id of ["playNext","cancelNext"]) $(id).onclick=run(async()=>{
    if(!state.standby || taking) return;
    taking=true;buttons();
    try{await post("release",{token:state.standby.token,play:id==="playNext"});}
    finally{taking=false;buttons();}
  });
  async function take(video) {
    if(!state || taking || state.held || (video && (!cue || !ready))) return;
    const cmd=video?selection():command();
    taking=true;buttons();
    try {
      await post("take",{},cmd);
    } finally { taking=false;buttons(); }
  }
  $("listen").onclick=run(async()=>{
    if(!state.input && !$("input").value) throw Error(tr("受信する録音入力を選択してください。"));
    await post("listen",{device:state.input?"":$("input").value});
  });
  $("refresh").onclick=run(devices);
  $("take").onclick=run(()=>take(true));
  $("generate").onclick=run(()=>take(false));
  $("hold").onclick=run(()=>post("hold",{enabled:!state.held}));
  $("allowClips").onclick=run(async()=>{
    const cmd=command();
    if(!state.allow_clips && !confirm(state.folder+tr("\n登録済みの動画 ")+state.clips+tr(" 本を対象に、音声が一致した映像の自動出力を許可しますか？ 曲ごとの許可を優先します。自動ONのときは即時反映されます。"))) return;
    await post("allow-clips",{enabled:!state.allow_clips},cmd);
  });
  $("auto").onclick=run(async()=>{
    const cmd=command();
    if(!state.auto && !confirm(tr("自動出力を開始しますか？ 曲ごとの許可")+(state.allow_clips?tr("、または登録済み動画の音声一致"):"")+tr("で本番に出し、それ以外は生成映像に切り替えます。"))) return;
    await post("auto",{enabled:!state.auto},cmd);
  });
  $("approve").onclick=run(async()=>{
    if(deckPick) return;
    const cmd=command(true);
    if(!confirm(state.track.artist+" / "+state.track.title+"\n"+cmd.video+tr("\nこの組み合わせを自動出力に登録しますか？ 自動ONのときは今すぐ本番に出ます。"))) return;
    await post("approve",{},cmd);
    if(!$("search").value) await candidates();
  });
  $("revoke").onclick=run(()=>post("approve",{},command()));
  $("copy").onclick=run(async()=>{
    await navigator.clipboard.writeText(location.origin+"/output");
    $("copy").textContent=tr("コピーしました");
    setTimeout(()=>$("copy").textContent=tr("OBS URL をコピー"),1600);
  });
  function workspace(view){
    for(const mode of ["live","browse","focus"]){
      document.body.classList.toggle(mode,mode===view);
      $(mode+"Mode").setAttribute("aria-pressed",String(mode===view));
    }
    if(view==="browse"){
      $("online").open=true;
      $("words").focus({preventScroll:true});
      $("words").select();
      if(window.matchMedia("(min-width:1100px)").matches) {
        $("online").parentElement.scrollTop=0;
        window.scrollTo(0,0);
      }else $("online").scrollIntoView({block:"center"});
    } else window.scrollTo(0,0);
  }
  for(const mode of ["live","browse","focus"]) $(mode+"Mode").onclick=()=>workspace(mode);
  $("setup").onclick=()=>{ workspace("live"); $("settings").hidden=!$("settings").hidden; };
  $("djSettings").onclick=()=>{
    workspace("live");
    $("settings").hidden=false;
    $("dj").open=true;
    $("dj").scrollIntoView({block:"center"});
  };
  function djFields(){
    if(!state) return;
    const room=$("djMode").value==="room";
    $("djMode").disabled=state.linked;
    $("vpnFields").hidden=$("djMode").value!=="vpn";
    $("roomHint").hidden=!room;
    $("connectDj").disabled=!state.linked && ((room && !state.link_mode) || ($("djMode").value==="test" && !state.dj_loads));
    $("connectDj").textContent=state.linked?(room?tr("招待を終了"):tr("DJ接続を解除")):room?tr("招待を作成"):tr("DJに接続");
  }
  $("djMode").onchange=djFields;
  $("connectDj").onclick=run(async()=>{
    if(!state) return;
    const mode=$("djMode").value,vpn=mode==="vpn";
    const host=vpn?$("djHost").value.trim():"",key=vpn?$("djKey").value.trim():"";
    if(vpn && !state.linked && !host) throw Error(tr("VPNアドレスを入力してください。"));
    await post("dj",{},{enabled:!state.linked,invite:mode==="room",loopback:mode==="test",host,key,use_collection:$("useCollection").checked});
    $("djKey").value="";
  });
  for (const [button,field] of [["pickMusic","music"],["pickVideos","videos"]]) {
    $(button).onclick=run(async()=>{
      const path=await api("browse",{music:field==="music"},{});
      if(path) $(field).value=path;
    });
  }
  $("index").onclick=run(()=>state.progress.running?post("cancel"):post("index",{path:$("music").value}));
  $("collection").onclick=run(()=>post("collection"));
  $("clips").onclick=run(async()=>{
    if($("videos").value!==state.folder) throw Error(tr("先に映像一覧を更新してください。"));
    await post("clips");
  });
  $("load").onclick=run(()=>post("videos",{path:$("videos").value}));
  $("search").oninput=()=>{
    if(deckPick && !$("search").value) return run(backToTrack)();
    clearTimeout(timer);++sequence;clearCue();$("list").replaceChildren();
    timer=setTimeout(run(candidates),180);
  };
  let catalogVersion=0;
  const providers=["youtube","niconico","url","youtube_api"];
  function clearCatalog(){
    ++catalogVersion;
    if(cue?.remote) clearCue();
    $("results").replaceChildren();
    $("watch").replaceChildren();
    $("catalogStatus").textContent="";
  }
  function watch(item){
    const nico=/^nico:(?:sm|so|nm)\d{1,12}$/.test(item.id);
    if(!nico && !/^[A-Za-z0-9_-]{11}$/.test(item.id)) return;
    const id=nico?item.id.slice(5):item.id;
    const current=beginPreview({remote:item});
    const frame=current.frame,link=document.createElement("a");
    link.href=nico?"https://www.nicovideo.jp/watch/"+id:"https://www.youtube.com/watch?v="+id;
    link.target="_blank";
    link.rel="noopener noreferrer";
    link.textContent=(nico?tr("ニコニコ動画"):"YouTube")+tr(" で開く ↗");
    const close=document.createElement("button");
    close.dataset.uiLabel="選択解除";
    close.textContent=tr("選択解除");
    close.onclick=clearCue;
    const take=document.createElement("button"),actions=document.createElement("div");
    actions.className="row";
    take.className="primary";
    take.id="remoteTake";
    take.disabled=$("take").disabled;
    take.dataset.uiLabel="この動画を本番に出す";
    take.textContent=tr("この動画を本番に出す");
    take.onclick=()=>{ if(cue?.remote===item) $("take").click(); };
    actions.append(link,close);
    for(const id of ["queue","assign"]){
      if(id==="assign" && ![1,2].includes(deckPick?.deck)) continue;
      if(!state.transition) continue;
      const btn=document.createElement("button");
      btn.id=id+"Remote";
      btn.textContent=$(id).textContent;
      btn.disabled=$(id).disabled;
      btn.onclick=()=>{if(cue?.remote===item) $(id).click();};
      actions.appendChild(btn);
    }
    actions.appendChild(take);
    $("watch").replaceChildren(item.title,actions);
    const playing=()=>{
      previewPlaying(current);
      if(cue!==current) return;
      $("catalogStatus").textContent=tr("プレビュー再生確認済み");
    };
    function failed(code){
      if(current.closed) return;
      const selected=cue===current;
      previewFailed(current);
      if(!selected) return;
      if([0,100,101,150].includes(code)){
        for(const btn of $("results").children) if(btn.dataset.video===item.id) btn.remove();
        $("catalogStatus").textContent=tr("再生できない動画を候補から外しました。");
        run(async()=>{
          await api("unplayable",{video:item.id,code},{});
          if(mapKey) await savedVideos("list");
        })();
      }else $("catalogStatus").textContent=tr("再生を確認できません。通信環境を確認して再試行してください。");
    }
    $("catalogStatus").textContent=tr("無音で再生を確認中…");
    if(nico){
      current.player=createNicoPlayer(frame,item.id,{
        ready(){},playing,error(reason){failed(reason==="player"?0:null);}
      });
      current.player.playVideo();
    }else loadPreviewApi().then(YT=>{
      if(cue!==current) return;
      const mount=document.createElement("div");
      frame.appendChild(mount);
      current.player=new YT.Player(mount,{
        videoId:id,width:"100%",height:"100%",playerVars:{playsinline:1,origin:location.origin,loop:1,playlist:id},
        events:{
          onReady(e){if(cue===current){e.target.mute();e.target.playVideo();}},
          onStateChange(e){
            if(current.closed) return;
            if(e.data===YT.PlayerState.PLAYING) playing();
            if(e.data===YT.PlayerState.BUFFERING) previewTimeout(current);
            if(e.data===YT.PlayerState.ENDED){
              previewTimeout(current);
              e.target.seekTo(0,true);
              e.target.playVideo();
            }
          },
          onError(e){failed(e.data);},
          onAutoplayBlocked(){previewFailed(current,tr("自動再生できません。再度選択してください。"));}
        }
      });
    }).catch(()=>failed(null));
  }
  function filterResults(){
    let count=0;
    for(const btn of $("results").children){
      btn.hidden=btn.dataset.unchecked==="true" && !$("unchecked").checked;
      if(btn.hidden) count++;
    }
    $("catalogStatus").textContent=(!$("results").children.length?tr("候補がありません。別の検索語を試してください。"):
      count===$("results").children.length?tr("確認済みの候補がありません。"):tr("候補を選んでプレーヤーを開く"))+
      (count?tr("　未確認 ")+count+tr(" 件を非表示"):"");
  }
  $("unchecked").onchange=filterResults;
  $("words").oninput=clearCatalog;
  $("online").ontoggle=()=>{ if(!$("online").open) clearCatalog(); };
  for(const provider of providers) $(provider).onclick=run(async()=>{
    if(!state) return;
    clearCatalog();
    const query=$("words").value.trim(),revision=state.revision,version=catalogVersion;
    if(!query) throw Error(tr("曲名または動画URLを入力してください。"));
    for(const key of providers) $(key).disabled=true;
    $("catalogStatus").textContent=tr("確認中…");
    try{
      const items=await api("catalog",{},{provider,query,revision});
      if(version!==catalogVersion || state.revision!==revision) return;
      for(const item of items){
        const button=document.createElement("button"),meta=document.createElement("small");
        button.dataset.video=item.id;
        button.dataset.unchecked=String(item.checked===false);
        button.textContent=item.title;
        meta.textContent=[item.id.startsWith("nico:")?tr("ニコニコ動画"):"YouTube",item.channel,item.checked===false?tr("未確認"):""].filter(Boolean).join(" · ");
        button.appendChild(meta);
        button.onclick=()=>watch(item);
        $("results").appendChild(button);
      }
      filterResults();
      if(provider==="url" && items.length) watch(items[0]);
    }catch(e){
      if(version===catalogVersion) $("catalogStatus").textContent=notice(e.message);
    }finally{
      for(const key of providers) $(key).disabled=false;
    }
  });
  $("external").onclick=run(async()=>{
    if(!confirm(tr("直近6秒の音声から作った指紋を非公式のShazam APIに1回送信します。私的な評価用です。送信しますか？"))) return;
    external=true;buttons();
    try {
      const result=await api("external",{revision:state.revision},{});
      if(!result.title) throw Error(tr("外部照合でも見つかりませんでした。"));
      $("search").value=result.title;
      $("search").oninput();
      showError(tr("外部照合の候補　")+result.artist+" / "+result.title);
    } finally { external=false;buttons(); }
  });
  document.addEventListener("keydown",e=>{
    if(e.ctrlKey && e.code==="KeyK" && !e.isComposing){
      e.preventDefault();
      if(!e.repeat) workspace("browse");
      return;
    }
    if(!state || e.ctrlKey || e.altKey || e.metaKey || e.isComposing ||
      e.target.matches("input,select,textarea") || e.target.closest("#online,#loads,#dj,#lineup,#standby,#deckPick,#live-fx")) return;
    if(e.code==="Space" || /^[1-9hH]$/.test(e.key)) {
      e.preventDefault();
      if(e.repeat) return;
      if(e.code==="Space") $("take").click();
      else if(e.key.toLowerCase()==="h") $("hold").click();
      else $("list").children[Number(e.key)-1]?.click();
    }
  });
  window.addEventListener("message",e=>{
    if(e.origin!==location.origin || e.source!==$("program").contentWindow) return;
    if(e.data.standby) nextMessage=e.data.standby;
    else outputError=e.data.outputError;
  });
  function meter(){
    const ws=new WebSocket("ws://"+location.host+"/live?view=control");
    ws.onmessage=e=>{
      const data=JSON.parse(e.data);
      window.fxAdmin?.sync(data.live_fx);
      if("fx_clock" in data) window.fxAdmin?.clock(data.fx_clock);
      balance(data.mix);
      visuals.meter(data);
      const {db,bpm,faders}=data;
      $("faders").hidden=!faders?.status;
      if(faders?.status){
        $("midiStatus").textContent=({busy:tr("MIDI 使用中"),offline:tr("MIDI 未接続"),connected:"MIDI"})[faders.status]||"MIDI";
        if(faders.assign) $("midiStatus").textContent+= "  " + faders.assign.map((v,i)=>v??(i?"B*":"A*")).join("/");
        for(const key of ["left","right","cross"]){
          $(key).value=faders[key]??0;
          $(key+"Val").textContent=faders[key]??"—";
        }
      }
      $("db").textContent=db<=-90?"−∞ dB":db+" dB";
      $("level").style.width=Math.max(0,Math.min(100,(60+db)*100/60))+"%";
      $("bpm").textContent=bpm||"—";
    };
    ws.onclose=()=>{ $("faders").hidden=true; setTimeout(meter,1500); };
  }
  async function poll(){
    try{await refresh();}catch(e){$("network").textContent=tr("再接続中");showError(e.message);}
    setTimeout(poll,650);
  }
  // Re-render the console without reloading any player or discarding pending routing.
  let savingLanguage=false;
  function relabel(){
    rosterKey=renderedLoads=mapKey="";
    if($("input").options[0]) $("input").options[0].text=tr("録音入力を選択");
    if(!cue) $("cue").textContent=showing?tr("再生継続中 ／ ")+titleOf(showing):tr("生成映像 ／ 下の候補から映像を選択");
    else if(!ready) $("cue").textContent=tr("読込中 ／ ")+titleOf(cue);
    srFields?.forEach(({pick,vol,gain},i)=>{
      for(const opt of pick.options) opt.text=Number(opt.value)===0?tr("未割り当て"):srName(Number(opt.value));
      pick.setAttribute("aria-label","DJ "+(i+1)+tr(" のSYNCROOMメンバー"));
      vol.setAttribute("aria-label","DJ "+(i+1)+tr(" の本番音量"));
      gain.firstChild.data=tr("本番");
    });
    if(srDirty) $("srNotice").textContent=tr("変更は未適用です。");
    if(state) run(candidates)();
  }
  if($("language")) $("language").onchange=run(async()=>{
    const selector=$("language");
    selector.disabled=savingLanguage=true;
    try{
      const result=await api("language",{code:selector.value},{});
      if(tr.change(result.language)) relabel();
    }finally{
      selector.value=tr.code;
      selector.disabled=savingLanguage=false;
    }
    await refresh();
  });
  meter();poll();run(devices)();
})();
