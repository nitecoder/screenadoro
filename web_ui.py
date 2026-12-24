"""Embedded browser UI; no external dependencies or browser-side persistence."""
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
<div class="controls"><label for="interval">Auto-refresh</label><select id="interval">
<option value="0">Off</option><option value="30">30 seconds</option>
<option value="60">1 minute</option><option value="120">2 minutes</option>
<option value="300">5 minutes</option></select>
<button id="refresh" type="button">Refresh</button>
<button id="logout" type="button" class="secondary">Sign out</button></div></header>
<main class="screen"><p id="empty">Request an authorized screenshot to begin.</p>
<img id="image" alt="Last authorized screenshot" hidden></main>
<footer><p id="status" role="status" aria-live="polite">Ready</p>
<p class="sub">Screen sharing is indicated on the laptop. Images are not saved by Screenpeek.</p></footer>
<script src="/viewer.js" defer></script></body></html>""").encode()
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
[hidden]{display:none!important}@media(max-width:650px){.viewer-layout{padding:10px}.controls{width:100%}header{align-items:flex-start}.controls select{max-width:150px}footer .sub{font-size:12px}}"""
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
const refresh=document.getElementById('refresh'), logout=document.getElementById('logout'), interval=document.getElementById('interval'), image=document.getElementById('image'), empty=document.getElementById('empty'), status=document.getElementById('status'), info=document.getElementById('capture-info');
const stale=document.getElementById('stale');
let busy=false, timer=null, imageUrl=null, ended=false;
const headers={'X-Screenpeek-Request':'1'};
function stopTimer(){if(timer!==null){clearTimeout(timer);timer=null;}}
function clearImage(){stale.hidden=true;info.textContent='No screenshot yet';if(imageUrl){URL.revokeObjectURL(imageUrl);imageUrl=null;}image.removeAttribute('src');image.hidden=true;empty.hidden=false;}
function schedule(){
  stopTimer();if(!ended&&!busy&&!document.hidden&&Number(interval.value)>0){timer=setTimeout(capture,Number(interval.value)*1000);}
}
function signedOut(){ended=true;stopTimer();interval.value='0';clearImage();location.replace('/');}
async function capture(){
  if(ended||busy||document.hidden)return;
  busy=true;stopTimer();refresh.disabled=true;status.textContent='Requesting screenshot...';
  try{
    const r=await fetch('/v1/screenshot',{method:'POST',headers,credentials:'same-origin',cache:'no-store',redirect:'error'});
    if(ended)return;
    if(r.status===401){signedOut();return;}
    if(r.status===403||r.status===504){interval.value='0';throw new Error((await r.text())+' Auto-refresh off.');}
    if(!r.ok){throw new Error(await r.text());}
    if(r.headers.get('Content-Type')!=='image/jpeg')throw new Error('Invalid response.');
    const blob=await r.blob();if(ended)return;if(blob.size>20*1024*1024)throw new Error('Image too large.');
    const candidate=URL.createObjectURL(blob);
    try{const probe=new Image();probe.src=candidate;await probe.decode();if(ended){URL.revokeObjectURL(candidate);return;}
      if(imageUrl)URL.revokeObjectURL(imageUrl);imageUrl=candidate;
      image.src=imageUrl;image.hidden=false;stale.hidden=true;empty.hidden=true;
      info.textContent=probe.naturalWidth+' x '+probe.naturalHeight+' | Received '+new Date().toLocaleString();
      status.textContent='Screenshot received.';
    }catch(e){URL.revokeObjectURL(candidate);throw e;}
  }catch(e){if(!ended){stale.hidden=!imageUrl;status.textContent=(e.message||'Capture failed.')+(imageUrl?' Last successful screenshot retained.':'');}}
  finally{busy=false;refresh.disabled=false;schedule();}
}
refresh.addEventListener('click',capture);
interval.addEventListener('change',()=>{status.textContent=Number(interval.value)>0?'Auto-refresh enabled while this tab is visible.':'Auto-refresh off.';schedule();});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopTimer();else schedule();});
logout.addEventListener('click',async()=>{ended=true;stopTimer();interval.value='0';clearImage();logout.disabled=true;
  try{const r=await fetch('/v1/logout',{method:'POST',headers,credentials:'same-origin',cache:'no-store',redirect:'error'});if(!r.ok)throw new Error('Sign out failed.');signedOut();}
  catch(e){status.textContent='Sign out failed. Retry or close this tab.';logout.disabled=false;}
});
window.addEventListener('pagehide',()=>{stopTimer();interval.value='0';clearImage();});
window.addEventListener('pageshow',e=>{if(e.persisted)location.replace('/');});
interval.value='0';if(location.pathname==='/view'){history.replaceState(null,'','/');capture();}
"""
