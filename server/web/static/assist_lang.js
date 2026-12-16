// Bind only the original UI. Track names, invite codes and user content stay untouched.
(() => {
  const {messages, code} = window.blitzLocale;
  const select = document.getElementById("language");
  const names = ["ja","en","ko"];
  const bindings = [];
  const byLength = Object.keys(messages).sort((a,b)=>b.length-a.length);
  const parts = new RegExp(byLength.map(s=>s.replace(/[.*+?^{}()|[\]\\]/g,"\\$&")).join("|"),"gu");
  function tr(value) {
    if (!value || tr.code==="ja") return value;
    const key = value.trim();
    if (!Object.hasOwn(messages,key)) return value;
    const text = messages[key][tr.code==="ko"?1:0];
    return value.replace(key,()=>text);
  }
  // Status packets remain in the original language so old clients and OBS work.
  tr.status = value => {
    if (!value || tr.code==="ja") return value;
    if (Object.hasOwn(messages,value.trim())) return tr(value);
    const match = /^(Deck \d+ 曲頭から再生　)(.*)$/s.exec(value);
    if (match) return match[1].replace(parts,tr)+match[2];
    return value.replace(parts,tr);
  };
  const walker = document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  for(let node=walker.nextNode();node;node=walker.nextNode()){
    const text = node.data;
    if (Object.hasOwn(messages,text.trim())) bindings.push(()=>{node.data=tr(text);});
  }
  for(const el of document.querySelectorAll("[placeholder],[aria-label],[title],[alt]")){
    for(const attr of ["placeholder","aria-label","title","alt"]){
      const text=el.getAttribute(attr);
      if(text && Object.hasOwn(messages,text.trim())) bindings.push(()=>el.setAttribute(attr,tr(text)));
    }
  }
  tr.change = lang => {
    if (!names.includes(lang) || lang===tr.code) return false;
    tr.code=lang;
    select.value=lang;
    document.documentElement.lang=lang;
    for(const bind of bindings) bind();
    for(const el of document.querySelectorAll("[data-ui-label]")) el.textContent=tr(el.dataset.uiLabel);
    return true;
  };
  tr.change(code);
  window.assistText=tr;
})();
