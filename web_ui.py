"""Embedded browser UI; local timeline code lives in timeline.js."""
BASE_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Screenpeek</title><link rel="stylesheet" href="/style.css"></head>"""
LOGIN = (BASE_HEAD + """<body class="login-layout"><main class="login-card">
<h1>Screenpeek</h1><p class="sub">Sign in to view an authorized desktop.</p>
<form id="login"><label for="password">Password</label>
<input id="password" type="password" autocomplete="current-password" required maxlength="256" autofocus>
<button id="sign-in" type="submit">Sign in &amp; view</button>
<p id="status" role="status" aria-live="polite"></p></form></main>
<script src="/login.js" defer></script></body></html>""").encode()
VIEWER = (BASE_HEAD + """<body class="viewer-layout"><header>
<div><h1>Screenpeek</h1><p class="sub"><strong id="stale" role="status" hidden>Stale image | </strong><span id="capture-info">No screenshot yet</span></p></div>
<form id="message-form" aria-label="Send a desktop message">
<div class="message-row">
<select id="mode" aria-label="Message style" aria-describedby="hint">
<option value="gentle">Gentle</option><option value="important">Important</option>
<option value="shark">Grandpa Shark</option></select>
<input id="message-text" type="text" aria-label="Message" maxlength="300" required autocomplete="off" placeholder="Write a message to the desktop">
<button type="submit" id="send">Send</button>
</div>
<div class="presets">
<span class="sub" id="hint">Notification only</span>
<button type="button" class="link" data-text="Dinner is ready!">Dinner</button>
<button type="button" class="link" data-text="Back to homework, please.">Homework</button>
<button type="button" class="link" data-text="Time for bed!">Bedtime</button>
</div>
</form>
<div class="controls">
<button id="refresh" type="button">Refresh</button>
<button id="download" type="button" class="secondary" disabled>Download</button>
<button id="logout" type="button" class="secondary">Sign out</button></div></header>
<div class="workspace">
<main class="screen"><p id="empty">Request an authorized screenshot to begin.</p>
<img id="image" alt="Last authorized screenshot" hidden></main>
<aside aria-label="Timeline">
<div class="rail-head"><h2>Timeline</h2><button class="link" id="filter" aria-pressed="false">Pinned</button></div>
<p class="sub">This browser &middot; 24 hours unless pinned</p>
<p id="storage" role="status" hidden></p>
<div id="selection" class="rail-head" hidden>
<button id="download-selected">Download JPEG</button>
<button id="clear-selection" class="link">Clear selection</button>
</div>
<div id="entries"></div>
<button id="older" class="secondary" hidden>Show older</button>
</aside></div>
<dialog id="preview" aria-labelledby="preview-title">
<div class="rail-head"><h2 id="preview-title">Saved screenshot</h2><button class="secondary" id="close-preview">Close</button></div>
<img id="saved-image" alt="Saved screenshot">
<div class="actions"><button id="saved-download">Download JPEG</button>
<button class="secondary" id="saved-pin">Pin</button><button class="link danger" id="remove">Delete</button></div>
</dialog>
<footer><p id="status" role="status" aria-live="polite">Ready</p>
<p class="sub">Screen sharing is indicated on the laptop. History stays in this browser.</p></footer>
<script src="/viewer.js" defer></script><script src="/timeline.js" defer></script></body></html>
""").encode()
STYLE = b"""*{box-sizing:border-box}body{margin:0;font:15px system-ui,-apple-system,sans-serif;color:#16212d;background:#f5f7fa}
h1{font-size:23px;letter-spacing:-.5px;margin:0;font-weight:650}
.sub{color:#526173;font-size:13px;margin:5px 0 0}
#stale{color:#a12828}label{font-weight:600}input,button,select{font:inherit;border:1px solid #c9d2dd;border-radius:7px;padding:10px 12px}
input,select{background:#fff;color:inherit}
button{background:#145abf;color:#fff;border-color:#145abf;cursor:pointer;font-weight:600}
button.secondary{background:#fff;color:#334155;border-color:#c9d2dd}
button:disabled{opacity:.6;cursor:wait}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #9fc6ff;outline-offset:2px}
.login-layout{min-height:100dvh;display:grid;place-items:center;padding:20px}
.login-card{width:min(390px,100%);background:white;border:1px solid #dce2ea;border-radius:12px;padding:28px}
.login-card form{display:grid;gap:12px;margin-top:22px}#status{margin:0;overflow-wrap:anywhere}
.login-card #status{min-height:1.25em;color:#a12828;font-size:13px}
.viewer-layout{display:flex;flex-direction:column;min-height:100dvh;height:100dvh;padding:16px;gap:12px}
header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.controls label{font-size:13px;color:#526173}
.screen{display:grid;place-items:center;min-height:100px;flex:1;background:#20252c;color:#d1d9e3;border-radius:9px;overflow:hidden}
.screen img{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;min-width:0;min-height:0;grid-area:1/1}
.screen #empty{padding:15px;text-align:center}
footer{display:flex;justify-content:space-between;align-items:start;gap:10px;flex-wrap:wrap;font-size:13px}
[hidden]{display:none!important}@media(max-width:650px){.viewer-layout{padding:10px}.controls{width:100%}header{align-items:flex-start}.controls select{max-width:150px}footer .sub{font-size:12px}}
.workspace{display:flex;gap:14px;flex:1;min-height:0}
.screen{grid-template: minmax(0,1fr) / minmax(0,1fr)}
aside,dialog{border:1px solid #d7dfe8;background:white;color:inherit;border-radius:12px;padding:16px}
aside{width:305px;overflow:auto}
h2{font-size:18px;margin:0}
.rail-head,.actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rail-head{justify-content:space-between}
#message-form{flex:1;min-width:350px;max-width:760px}
.message-row,.presets{display:flex;align-items:center;gap:6px}
.message-row input{flex:1;min-width:0}
.presets{flex-wrap:wrap;margin-top:4px}
.presets .link{padding:2px 4px}
#hint{margin:0 auto 0 0}
#send{background:#106555;border-color:#106555}
@media(max-width:1130px){
#message-form{order:3;min-width:0;flex-basis:100%;max-width:none}
}
@media(max-width:560px){
.message-row{display:grid;grid-template-columns:minmax(0,1fr) auto}
.message-row input{grid-column:1/-1;grid-row:1}
#hint{font-size:12px}
.presets{gap:2px}
}

.link{background:none;color:#145abf;border:0;font-size:13px;padding:6px}
.link[aria-pressed=true]{background:#dfecff}
.danger,#storage{color:#a12828}
.entry{display:flex;align-items:center;gap:9px;border-top:1px solid #e6ebf1;padding:12px 0}
#selection{position:sticky;top:-16px;background:white;padding:10px 0;z-index:1}
#selection button{font-size:13px;padding:7px}
.entry.image{display:grid;grid-template-columns:auto minmax(0,1fr);row-gap:1px}
.pick{width:17px;height:17px;cursor:pointer;accent-color:#145abf;margin:0}
.shot-actions{grid-column:2;display:flex;gap:6px;padding-left:80px;flex-wrap:wrap}
.shot-actions button{padding:4px 6px}
.entry:first-child{margin-top:12px}
.entry img{width:76px;height:50px;object-fit:contain;background:#20252c;border-radius:6px}
.entry .details{min-width:0;flex:1;overflow-wrap:anywhere;font-size:13px}
.entry strong,.entry time{display:block}
.entry time{color:#526173;margin-top:4px;font-size:12px}
.entry p{margin:4px 0 0}
.shot{display:flex;align-items:center;flex:1;gap:10px;background:none;border:0;color:inherit;text-align:left;padding:0}
.event-mark{display:grid;place-items:center;border-radius:50%;background:#eef4ff;color:#145abf;width:30px;height:30px;font-weight:bold}
.ack .event-mark{color:#196d51;background:#e5f5ec}
dialog{width:min(440px,94vw);max-height:94dvh;padding:22px;box-shadow:0 16px 60px #10204033}
dialog::backdrop{background:#101b30aa}
#preview{width:fit-content;max-width:96vw}
#saved-image{display:block;max-width:88vw;max-height:70dvh;margin:12px auto}
@media(max-width:850px){
.viewer-layout{height:auto;padding:10px}
.workspace{flex-direction:column;flex:none}
.screen{flex:none;height:50dvh}
aside{width:100%;max-height:60dvh}
.controls button,.controls select{padding:8px}
.controls{gap:6px}
}
"""
LOGIN_JS = b"""'use strict';
const form=document.getElementById('login'), password=document.getElementById('password'), signIn=document.getElementById('sign-in'), status=document.getElementById('status');
form.addEventListener('submit',async e=>{
  e.preventDefault();if(signIn.disabled)return;signIn.disabled=true;status.textContent='Signing in...';
  try{
    const r=await fetch('/v1/login',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json','X-Screenpeek-Request':'1'},body:JSON.stringify({password:password.value})});
    if(!r.ok)throw new Error(await r.text());password.value='';location.replace('/view');
  }catch(e){status.textContent=e.message||'Sign in failed.';password.value='';password.focus();}
  finally{signIn.disabled=false;}
});"""
VIEWER_JS = b"""'use strict';
const refresh=document.getElementById('refresh'), logout=document.getElementById('logout'), image=document.getElementById('image'), empty=document.getElementById('empty'), status=document.getElementById('status'), info=document.getElementById('capture-info');
const stale=document.getElementById('stale');
let busy=false, imageUrl=null, ended=false;
const headers={'X-Screenpeek-Request':'1'};
function clearImage(){window.timeline?.stop();stale.hidden=true;info.textContent='No screenshot yet';if(imageUrl){URL.revokeObjectURL(imageUrl);imageUrl=null;}image.removeAttribute('src');image.hidden=true;empty.hidden=false;}
function signedOut(){ended=true;clearImage();location.replace('/');}
async function capture(){
  if(ended||busy||document.hidden)return;
  busy=true;refresh.disabled=true;status.textContent='Requesting screenshot...';
  try{
    const r=await fetch('/v1/screenshot',{method:'POST',headers,credentials:'same-origin',cache:'no-store',redirect:'error'});
    if(ended)return;
    if(r.status===401){signedOut();return;}
    if(!r.ok){throw new Error(await r.text());}
    if(r.headers.get('Content-Type')!=='image/jpeg')throw new Error('Invalid response.');
    const blob=await r.blob();if(ended)return;if(blob.size>20*1024*1024)throw new Error('Image too large.');
    const candidate=URL.createObjectURL(blob);
    try{const probe=new Image();probe.src=candidate;await probe.decode();if(ended){URL.revokeObjectURL(candidate);return;}
      if(imageUrl)URL.revokeObjectURL(imageUrl);imageUrl=candidate;
      image.src=imageUrl;image.hidden=false;stale.hidden=true;empty.hidden=true;
      info.textContent=probe.naturalWidth+' x '+probe.naturalHeight+' | Received '+new Date().toLocaleString();
      status.textContent='Screenshot received.';
      window.timeline?.addScreenshot(blob,probe);
    }catch(e){URL.revokeObjectURL(candidate);throw e;}
  }catch(e){if(!ended){stale.hidden=!imageUrl;status.textContent=(e.message||'Capture failed.')+(imageUrl?' Last successful screenshot retained.':'');}}
  finally{busy=false;refresh.disabled=false;}
}
refresh.addEventListener('click',capture);
logout.addEventListener('click',async()=>{ended=true;clearImage();logout.disabled=true;
  try{const r=await fetch('/v1/logout',{method:'POST',headers,credentials:'same-origin',cache:'no-store',redirect:'error'});if(!r.ok)throw new Error('Sign out failed.');signedOut();}
  catch(e){status.textContent='Sign out failed. Retry or close this tab.';logout.disabled=false;}
});
window.addEventListener('pagehide',()=>{ended=true;clearImage();});
window.addEventListener('pageshow',e=>{if(e.persisted)location.replace('/');});
if(location.pathname==='/view'){
  history.replaceState(null,'','/');
  document.addEventListener('DOMContentLoaded',capture,{once:true});
}
"""
