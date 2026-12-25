"""Bounded authorized arithmetic only. DeskDive performs actual native actions.
A model chooses each visible target, and local OCR verifies the final display."""
import base64,json,math,os,re,select,subprocess,sys,time
from pathlib import Path
from urllib.request import Request, urlopen
from decimal import Decimal
expr,expected=sys.argv[1:3]; runtime=Path(sys.argv[3]); root=Path(__file__).resolve().parent
if not re.fullmatch(r'[0-9.+*/-]{1,32}',expr):raise SystemExit(1)
helper=root/"runtime/calculator-scope"
dive=Path(os.environ["GENTS_DESKDIVE"])
conf=runtime/"calculator.toml"
conf.write_text('version=1\n[routing]\nbrain="disabled"\nspeech="disabled"\ndecide="local"\nmotor="direct"\nverify="os"\n[control]\nexecution_mode="standard"\nunknown_text_focus="block"\naction_block_enabled=true\n[watch]\nenabled=false\n')
proc=subprocess.Popen([str(dive),"--config",str(conf),"mcp","--headless"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
i=0
def emit(kind,**fields):print(json.dumps({"type":kind,**fields}),flush=True)
def rpc(method,params):
    global i
    i+=1;proc.stdin.write(json.dumps({"jsonrpc":"2.0","id":i,"method":method,"params":params})+"\n");proc.stdin.flush()
    if not select.select([proc.stdout],[],[],25)[0]:raise RuntimeError("DeskDive MCP timeout")
    r=json.loads(proc.stdout.readline())
    if "error" in r:raise RuntimeError("DeskDive refused or could not complete action")
    return r["result"]
def call(name,args):
    res=rpc("tools/call",{"name":name,"arguments":args})
    if res.get("isError"):raise RuntimeError("DeskDive reported an action error")
    if "structuredContent" in res:return res["structuredContent"],None
    return json.loads(res["content"][0]["text"]),res["content"][1]["data"] if len(res["content"])>1 else None
def observe(args=None):return call("desktop_observe",args or {})
def submit(meta,action):
    data,_=call("desktop_act",{"envelope":meta["envelope"],**action})
    if data.get("status") not in {"verified","executed","applied_unverified"}:raise RuntimeError("DeskDive stopped or requires human confirmation")
def scope(meta):
    try:w=json.loads(subprocess.check_output([str(helper)],timeout=5,stderr=subprocess.DEVNULL))
    except Exception:raise RuntimeError("Calculator main window could not be independently scoped; bring it to the foreground")
    monitors=meta.get("monitors") or []
    if len(monitors)!=1 or not monitors[0]["primary"]:raise RuntimeError("Calculator lab currently supports one display")
    m=monitors[0]
    if m["bounds"]["x"] or m["bounds"]["y"]:raise RuntimeError("unsupported display geometry")
    r={k:round(w[k]*m["scale_factor"]) for k in ("x","y","width","height")}
    b=meta["bounds"]
    if r["x"]<b["x"] or r["y"]<b["y"] or r["x"]+r["width"]>b["x"]+b["width"] or r["y"]+r["height"]>b["y"]+b["height"]:raise RuntimeError("Calculator window not completely visible")
    return w["id"],r
def point(image,label):
    params={"type":"object","properties":{"x":{"type":"integer","minimum":0,"maximum":1000},"y":{"type":"integer","minimum":0,"maximum":1000}},"required":["x","y"]}
    req={"model":"qwen3-vl-8b-instruct","messages":[{"role":"system","content":"You identify visible Calculator buttons. Return integer coordinates in a 0–1000 grid. The crop top left is (0,0), bottom right (1000,1000). Do not use fractions or pixel dimensions. Do not guess."},{"role":"user","content":[{"type":"text","text":"Click only the "+label+" button. Use the center of the visible arithmetic key."},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+image}}]}],"tools":[{"type":"function","function":{"name":"click","description":"Click visible requested Calculator key","parameters":params}}],"tool_choice":"required","temperature":0,"max_tokens":128,"stream":False}
    with urlopen(Request("http://127.0.0.1:18794/v1/chat/completions",data=json.dumps(req).encode(),headers={"Content-Type":"application/json"}),timeout=120) as r:res=json.load(r)
    calls=res["choices"][0]["message"].get("tool_calls",[])
    if len(calls)!=1 or calls[0]["function"]["name"]!="click":raise RuntimeError("Local vision model did not identify a unique button")
    p=json.loads(calls[0]["function"]["arguments"])
    x,y=p.get("x"),p.get("y")
    if type(x) is not int or type(y) is not int or not (0<=x<=1000 and 0<=y<=1000):raise RuntimeError("Model did not return integer normalized 0–1000 coordinates: "+str(p))
    x,y=x/1000,y/1000
    # Narrow validation against the visually inspected 4-column, 5-row
    # Apple Calculator Basic layout (460x816). The model still chooses
    # the actual point; if it misses the requested key, refuse to click.
    layout=[["delete","AC","%","÷"],["7","8","9","×"],["4","5","6","−"],["1","2","3","+"],["+/-","0",".","="]]
    expected_cell=next(((r,c) for r,row in enumerate(layout) for c,key in enumerate(row) if key==label),None)
    if expected_cell is None:raise RuntimeError("key outside calibrated arithmetic layout")
    r,c=expected_cell
    cx=(68+108*c)/460;cy=(314+108*r)/816
    if abs(x-cx)>0.085 or abs(y-cy)>0.052:raise RuntimeError("Local model missed requested "+label+" keypad button: "+str(p))
    return x,y
try:
    rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"gents-calculator","version":"1.0"}})
    meta,_=observe()
    try:id,roi=scope(meta)
    except RuntimeError:
        submit(meta,{"update":{"semantic_action":{"intent":"launch_app","target":"Calculator","expected_effect":"Calculator is visible in front"}}})
        emit("event",detail="DeskDive launched Calculator")
        for _ in range(6):
            time.sleep(.6);meta,_=observe()
            try:id,roi=scope(meta);break
            except RuntimeError:pass
        else:raise RuntimeError("Calculator opened, but correct foreground window did not verify; stop safely")
    for n,label in enumerate(["AC"]+list(expr)+["="]):
        label={"*":"×","/":"÷","-":"−"}.get(label,label)
        # Never reuse a stale point: fresh image and model call for each of
        # at most three attempts. Do not click if focus or geometry changed.
        for attempt in range(3):
            meta,im=observe({"roi":roi,"max_size":[1000,1000]})
            if scope(meta)!=(id,roi):raise RuntimeError("Calculator focus changed")
            if (meta.get("width"),meta.get("height"))!=(460,816):raise RuntimeError("Calculator layout differs from calibrated Basic keypad; stop")
            (runtime/f"calculator-key-{n:02}.jpg").write_bytes(base64.b64decode(im))
            x,y=point(im,label)
            fresh,now=observe({"roi":roi,"max_size":[1000,1000]})
            if scope(fresh)!=(id,roi):raise RuntimeError("Calculator focus or window geometry changed")
            if im==now:break
            emit("event",detail="Calculator image changed; discarding stale point and requesting fresh visual evidence")
            time.sleep(.7)
        else:raise RuntimeError("Calculator kept changing during inference; no unsafe clicks made")
        b=fresh["bounds"];p={"x":(roi["x"]+x*roi["width"]-b["x"])/b["width"],"y":(roi["y"]+y*roi["height"]-b["y"])/b["height"]}
        submit(fresh,{"action":{"click":{"target":{"point":p},"button":"left","count":1}}})
        emit("event",detail="Requested visible Calculator key "+label+" through DeskDive")
        time.sleep(.3)
    meta,_=observe()
    if scope(meta)!=(id,roi):raise RuntimeError("Calculator lost focus before verification")
    display={**roi,"height":round(roi["height"]*.31)}
    meta,img=observe({"roi":display,"max_size":[1000,350]})
    if scope(meta)!=(id,roi):raise RuntimeError("Calculator lost focus before display read")
    screenshot=runtime/"calculator-display.jpg";screenshot.write_bytes(base64.b64decode(img))
    rows=json.loads(subprocess.check_output([str(helper),"--ocr",str(screenshot)],timeout=10,stderr=subprocess.DEVNULL))
    # Last OCR number in display area, not a model-computed answer.
    numbers=[]
    for row in rows:
        value=row.replace(",","").replace("−","-").strip()
        if re.fullmatch(r"-?\d+(?:\.\d+)?",value):
            numbers.append(Decimal(value))
    if not numbers or numbers[-1]!=Decimal(expected):raise RuntimeError("Actual Calculator display did not independently match expected result")
    emit("result",verified=True,display=expected)
except Exception as e:
    emit("result",verified=False,reason=str(e)[:200])
finally:
    try:call("session_stop",{})
    except Exception:pass
    proc.stdin.close()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.terminate()
