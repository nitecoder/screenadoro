"""Run the actual viewer script with a fake DOM and synthetic responses."""
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).with_name("web")
VIEWER_JS = (WEB / "viewer.js").read_bytes()
LOGIN_JS = (WEB / "login.js").read_bytes()


class Viewer(unittest.TestCase):
    def test_stale_until_success(self):
        script = """
const elements={}, document={hidden:false,getElementById(id){
  return elements[id]={hidden:true,addEventListener(k,f){this[k]=f},removeAttribute(){}};
},addEventListener(){}},window={addEventListener(){}},location={pathname:'/'};
const URL={createObjectURL(){return 'blob:synthetic'},revokeObjectURL(){}};
class Image {async decode(){}}
let ok=true;
async function fetch(){
  return {ok,headers:{get(){return 'image/jpeg'}},async blob(){return {size:12}},
          async text(){return 'Locked'}};
}
""" + VIEWER_JS.decode() + """
(async function(){
  await capture();
  const timestamp=info.textContent;
  if(image.hidden||!stale.hidden||!timestamp.includes('Received'))throw Error('initial');
  ok=false;
  await capture();
  if(stale.hidden||info.textContent!==timestamp||image.hidden)throw Error('stale');
  ok=true;
  await capture();
  if(!stale.hidden||image.hidden)throw Error('recovery');
  return 'PASS';
})()
"""
        script = "new Function(" + repr(LOGIN_JS.decode()) + ");\n" + script
        if shutil.which("node"):
            cmd = ["node", "-e", script + ".then(console.log)"]
        elif shutil.which("osascript"):
            cmd = ["osascript", "-l", "JavaScript", "-e",
                   script + ".then(x=>console.log(x),e=>console.log(String(e)))"]
        else:
            self.skipTest("needs Node.js or macOS JavaScriptCore")
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        self.assertIn("PASS", result.stdout + result.stderr)
