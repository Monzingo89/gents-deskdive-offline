"""Local-only Gents orchestrator. Emits decisions, evidence and observed tool events,
not internal model reasoning. Never executes model-provided shell commands."""
from __future__ import annotations
import ast, json, os, re, secrets, subprocess, threading, time
from decimal import Decimal, localcontext
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError
import mimetypes

ROOT=Path(__file__).resolve().parent
RUNTIME=Path(os.environ["GENTS_RUNTIME"])
HOST="127.0.0.1"; PORT=18790
MODELS={"small":("http://127.0.0.1:18795/v1/chat/completions","qwen3-vl-4b-instruct"),"vision":("http://127.0.0.1:18794/v1/chat/completions","qwen3-vl-8b-instruct")}
PORTABLE = os.environ.get("GENTS_PORTABLE") == "1"
CALCULATOR = not PORTABLE or os.environ.get("GENTS_ENABLE_CALCULATOR") == "1"
if PORTABLE and os.environ.get("GENTS_PORTABLE_VISION") != "1":
    MODELS["vision"] = MODELS["small"]
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
http=build_opener(ProxyHandler({}),NoRedirect())
lock=threading.Lock(); busy=threading.Lock(); cancel=threading.Event()
task=None; armed_until=0.0
MODEL_NAME="gents-local"

def event(actor, room, state, detail, model=""):
    with lock:
        task["events"].append({"actor":actor,"room":room,"state":state,"detail":str(detail)[:400],"model":model,"time":time.time()})
def check_cancel():
    if cancel.is_set(): raise InterruptedError("Stopped by operator")
def model(role,prompt,system,model_key="vision",max_tokens=650,structured=False):
    check_cancel()
    url,alias=MODELS[model_key]
    actor,room=role
    event(actor,room,"started","Running local model",alias)
    start=time.monotonic()
    body={"model":alias,"messages":[{"role":"system","content":system},{"role":"user","content":prompt}],"max_tokens":max_tokens,"temperature":0,"stream":False}
    if structured:body["response_format"]={"type":"json_object"}
    try:
        with http.open(Request(url,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"}),timeout=120) as r:
            data=json.load(r)
        ans=data["choices"][0]["message"]["content"]
        if not isinstance(ans,str) or not ans.strip():raise ValueError("empty local response")
        event(actor,room,"finished",f"Local model returned in {time.monotonic()-start:.1f}s",alias)
        check_cancel()
        return ans.strip()
    except Exception:
        event(actor,room,"failed","Local model call did not complete",alias);raise

def parse_json(t):
    if t.startswith("```"):t=re.sub(r"^```(?:json)?\s*|\s*```$","",t)
    return json.loads(t)

def arithmetic(prompt):
    text=prompt.lower().strip().rstrip("?.")
    text=re.sub(r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten)\b",lambda m:str(["zero","one","two","three","four","five","six","seven","eight","nine","ten"].index(m[0])),text)
    for a,b in [("multiplied by","*"),("times","*"),("divided by","/"),("plus","+"),("minus","-"),("×","*"),("÷","/")]:text=text.replace(a,b)
    text=re.sub(r"\s+using (?:the )?calculator.*$","",text)
    m=re.search(r"(?:calculate\s+|what is\s+|calculator\s+(?:and\s+)?(?:calculate\s+)?)?([0-9]+(?:\.[0-9]+)?(?:\s*[+*/-]\s*[0-9]+(?:\.[0-9]+)?){1,4})\s*$",text)
    if not m:return None
    expr=re.sub(r"\s","",m[1])
    if len(expr)>32:return None
    try:tree=ast.parse(expr,mode="eval")
    except (SyntaxError,ValueError):return None
    def calc(n):
        if isinstance(n,ast.Expression):return calc(n.body)
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):return Decimal(str(n.value))
        if isinstance(n,ast.BinOp) and type(n.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div):
            a,b=calc(n.left),calc(n.right)
            if isinstance(n.op,ast.Add):return a+b
            if isinstance(n.op,ast.Sub):return a-b
            if isinstance(n.op,ast.Mult):return a*b
            return a/b
        raise ValueError("unsupported expression")
    try:
        with localcontext() as ctx:
            ctx.prec=20; result=calc(tree)
        if not result.is_finite() or abs(result)>Decimal("1000000000000"):return None
        return expr,format(result.normalize(),"f")
    except (ArithmeticError,ValueError):return None

def route_request(prompt):
    forced=re.match(r"^(simple|medium|hard)\s*:\s*(.*)$",prompt,flags=re.I|re.S)
    if forced:
        route=forced[1].lower();prompt=forced[2]
        event("Router","ceo","finished","Operator selected "+route,"")
        return route,prompt
    calc=arithmetic(prompt)
    if calc and "calculator" in prompt.lower():
        event("Router","ceo","finished","Calculator request matched the restricted local tool","")
        return ("medium" if sum(calc[0].count(x) for x in "+-*/")>1 else "simple"),prompt
    raw=model(("Router","ceo"),prompt,"Classify request complexity only. Return JSON {\"complexity\":\"simple\"|\"medium\"|\"hard\"}. Simple: quick fact or direct question; medium: multi-step explanation or comparison; hard: multi-part architecture, reasoning or validation. Do not answer request.","small",80,True)
    try: value=parse_json(raw).get("complexity")
    except Exception:value=None
    route=value if value in {"simple","medium","hard"} else "medium"
    event("Router","ceo","finished","Selected "+route+" route"+(" (fallback for invalid route JSON)" if value!=route else ""),MODELS["small"][1])
    return route,prompt

def calculator(prompt):
    global armed_until
    pair=arithmetic(prompt)
    if not pair:return "The current Calculator adapter supports bounded arithmetic such as 7*8. It does not execute arbitrary commands."
    expr,expected=pair
    if not CALCULATOR:
        return f"Local arithmetic: {expr} = {expected}. Native desktop control is disabled; no GUI action was attempted."
    event("Worker","engineering","finished","Parsed bounded arithmetic; independent decimal check ready")
    if time.monotonic()>armed_until:
        event("Operator","mcp","blocked","Mac Calculator action needs local one-time approval")
        return f"Local arithmetic check: {expr} = {expected}. The actual Calculator action has not run. Arm the Calculator in the Building panel, then send this task again."
    armed_until=0.0
    event("Operator","engineering","started","Requesting only the macOS Calculator through DeskDive",MODELS["vision"][1])
    cmd=[__import__("sys").executable,str(ROOT/"calculator_worker.py"),expr,expected,str(RUNTIME)]
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    outcome=None
    try:
        for line in proc.stdout:
            check_cancel()
            try: item=json.loads(line)
            except Exception:continue
            if item.get("type")=="event":event("Operator","mcp","started",item["detail"],MODELS["vision"][1])
            if item.get("type")=="result":outcome=item
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
    if outcome and outcome.get("verified"):
        event("Operator","mcp","finished","Mac Calculator tool completed")
        event("Reviewer","testing","finished","Actual Calculator display independently matched: "+expected)
        return f"Calculator displayed **{expected}**. Independently verified against {expr}."
    reason=outcome.get("reason","Calculator tool did not complete") if outcome else "Calculator tool unavailable"
    event("Operator","mcp","failed",reason)
    event("Reviewer","testing","finished","Arithmetic result verified separately; actual GUI result not verified")
    return f"Local arithmetic check: {expr} = {expected}. The actual macOS Calculator run stopped: {reason}. I did not verify its display."

def run(prompt):
    global task
    cancel.clear()
    with lock:task={"id":secrets.token_hex(8),"route":None,"status":"running","events":[]}
    event("Router","ceo","started","Received local chat request")
    try:
        route,prompt=route_request(prompt)
        with lock:task["route"]=route
        event("Router","engineering" if route=="simple" else "library","handoff","Dispatched "+route+" work to the selected local room")
        if re.search(r"\bcalculator\b",prompt,re.I):
            result=calculator(prompt)
        elif route=="simple":
            result=model(("Worker","engineering"),prompt,"Answer directly and accurately. You have no internet, current external data, file or desktop access in this route.","small",750)
        else:
            plan=model(("Planner","library"),prompt,"Produce a concise actionable plan, assumptions and measurable checks, without answering the task; do not expose hidden reasoning.",max_tokens=300)
            event("Planner","engineering","handoff","Plan completed and handed to the worker")
            evidence=""
            if route=="hard":
                evidence=model(("Research","library"),prompt,"From your existing local knowledge only, identify independent constraints, risks, and missing information. Do not pretend to search the internet.",max_tokens=500)
                event("Research","engineering","handoff","Local knowledge review handed to worker; no external search")
            result=model(("Worker","engineering"),"Request: "+prompt+"\nPlan: "+plan+"\nLocal review: "+evidence,"Answer the user's request. Use only evidence given and local knowledge. Do not claim external or Mac actions.",max_tokens=1200)
            for round_no in range(2):
                event("Worker","testing","handoff","Submitted answer for review")
                review=model(("Reviewer","testing"),"Request: "+prompt+"\nAnswer: "+result,"Critique answer against request, identify concrete errors. Return JSON {\"pass\":true/false,\"feedback\":\"short observable criticism\"}. Don't claim objective accuracy for subjective tasks.",max_tokens=220,structured=True)
                try:rev=parse_json(review);ok=rev.get("pass") is True;feedback=str(rev.get("feedback",""))[:280]
                except (ValueError,TypeError,AttributeError):ok=False;feedback="Reviewer did not return valid structured evidence"
                event("Reviewer","testing","finished",("Reviewer pass (model judgement, not independent ground truth): " if ok else "Review flagged: ")+feedback)
                if ok:
                    event("Reviewer","ceo","handoff","Model review complete; returning answer")
                    break
                if round_no==1:result+="\n\nLocal reviewer still flagged an unresolved issue: "+feedback;break
                result=model(("Worker","engineering"),"Original request: "+prompt+"\nPrevious answer: "+result+"\nReview: "+feedback,"Revise to address the specific criticism. Do not invent evidence.",max_tokens=1200)
        check_cancel()
        with lock:task["status"]="complete"
        return result
    except InterruptedError:
        with lock:task["status"]="stopped"
        return "Stopped locally."
    except Exception as e:
        print("Runtime error:",type(e).__name__,file=__import__("sys").stderr,flush=True)
        event("Reviewer","testing","failed","Run failed closed; inspect local runtime log")
        with lock:task["status"]="failed"
        return "Local run failed closed. No cloud fallback. See the local runtime logs."

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_json(self,code,body):
        payload=json.dumps(body).encode();self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(payload)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(payload)
    def valid_host(self):return self.headers.get("Host","") in ("127.0.0.1:18790","localhost:18790")
    def do_GET(self):
        if not self.valid_host():return self.send_json(403,{"error":"local host only"})
        if self.path=="/v1/models":return self.send_json(200,{"object":"list","data":[{"id":MODEL_NAME,"object":"model","created":0,"owned_by":"local-gents"}]})
        if self.path=="/health":return self.send_json(200,{"status":"ready"})
        if self.path=="/api/status":
            with lock: snapshot=json.loads(json.dumps(task))
            try:
                raw=json.loads((ROOT/"local-data/training-state.json").read_text()); training={key:raw.get(key) for key in ("status","phase","attempt","max_attempts","baseline_validation","best_validation","baseline_test","candidate_test","stop_reason","promoted")}
            except (ValueError,OSError):training=None
            return self.send_json(200,{"task":snapshot,"training":training,"armed":time.monotonic()<armed_until,"models":("Qwen3-VL 4B · " + ("8B · " if os.environ.get("GENTS_PORTABLE_VISION")=="1" else "") + "loopback" if PORTABLE else "Qwen3-VL 4B · 8B · Whisper · loopback"),"calculator_available":CALCULATOR,"speech_available":not PORTABLE})
        if self.path=="/":p=ROOT/"ui/index.html"
        elif self.path.startswith("/ui/"):p=ROOT/self.path.lstrip("/")
        elif self.path.startswith("/assets/"):p=ROOT.parent/"web"/self.path.lstrip("/")
        else:return self.send_json(404,{"error":"not found"})
        p=p.resolve()
        if not (p.is_relative_to(ROOT/"ui") or p.is_relative_to(ROOT.parent/"web/assets")):return self.send_json(403,{"error":"invalid asset"})
        if not p.is_file():return self.send_json(404,{"error":"not found"})
        data=p.read_bytes();self.send_response(200);self.send_header("Content-Type",mimetypes.guess_type(p)[0] or "application/octet-stream")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-src http://127.0.0.1:18792; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.send_header("Permissions-Policy",'microphone=(self "http://127.0.0.1:18792")')
        self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def do_POST(self):
        global armed_until
        if not self.valid_host():return self.send_json(403,{"error":"local host only"})
        origin=self.headers.get("Origin")
        if origin and origin!="http://127.0.0.1:18790":return self.send_json(403,{"error":"foreign origin"})
        if self.path=="/api/transcribe":
            if PORTABLE:return self.send_json(403,{"error":"portable speech is disabled"})
            if origin!="http://127.0.0.1:18790":return self.send_json(403,{"error":"local microphone only"})
            try:
                size=int(self.headers.get("Content-Length","0"))
                mime=self.headers.get("Content-Type","").split(";")[0]
                if not 0<size<=10000000 or mime not in {"audio/webm","audio/ogg","audio/wav","audio/mp4","audio/mpeg"}:raise ValueError()
                audio=self.rfile.read(size)
                boundary=secrets.token_hex(16)
                parts=[f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\nwhisper-1\r\n'.encode(),f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\nen\r\n'.encode(),f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="recording"\r\nContent-Type: {mime}\r\n\r\n'.encode(),audio,f'\r\n--{boundary}--\r\n'.encode()]
                with http.open(Request("http://127.0.0.1:18796/v1/audio/transcriptions",data=b"".join(parts),headers={"Content-Type":f"multipart/form-data; boundary={boundary}"}),timeout=50) as r: result=json.load(r)
                transcript=result.get("text")
                if not isinstance(transcript,str) or not transcript.strip():raise ValueError()
                return self.send_json(200,{"text":transcript})
            except (ValueError,HTTPError,TimeoutError,ConnectionError):return self.send_json(400,{"error":"Local audio transcription did not complete"})
        if self.headers.get("Content-Type","").split(";")[0]!="application/json":return self.send_json(415,{"error":"JSON only"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=262144:raise ValueError()
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):raise ValueError()
        except (ValueError,TypeError):return self.send_json(400,{"error":"invalid JSON"})
        if self.path=="/api/arm":
            if not CALCULATOR:return self.send_json(403,{"error":"native control disabled"})
            if origin!="http://127.0.0.1:18790":return self.send_json(403,{"error":"local building approval required"})
            armed_until=time.monotonic()+90;return self.send_json(200,{"armed_for_seconds":90})
        if self.path=="/api/stop":
            if origin!="http://127.0.0.1:18790":return self.send_json(403,{"error":"local building only"})
            cancel.set();return self.send_json(200,{"stopping":True})
        if self.path!="/v1/chat/completions" or body.get("model")!=MODEL_NAME:return self.send_json(404,{"error":"unknown model or endpoint"})
        try:
            messages=body.get("messages",[])
            texts=[m for m in messages if m.get("role")=="user"]
            prompt=texts[-1]["content"]
            if isinstance(prompt,list):prompt=" ".join(x.get("text","") for x in prompt if x.get("type")=="text")
            if not isinstance(prompt,str) or not 0<len(prompt)<=8000:raise ValueError()
        except (IndexError,KeyError,ValueError,TypeError,AttributeError):return self.send_json(400,{"error":"only bounded text tasks supported"})
        if not busy.acquire(blocking=False):return self.send_json(429,{"error":"one local task at a time"})
        try:answer=run(prompt)
        finally:busy.release()
        id="chatcmpl-"+secrets.token_hex(5);base={"id":id,"created":int(time.time()),"model":MODEL_NAME}
        if body.get("stream"):
            self.send_response(200);self.send_header("Content-Type","text/event-stream");self.send_header("Cache-Control","no-cache");self.end_headers()
            try:
                for delta,finish in [({"role":"assistant","content":answer},None),({}, "stop")]:
                    obj={**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                    self.wfile.write(("data: "+json.dumps(obj)+"\n\n").encode());self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
            except (BrokenPipeError,ConnectionResetError):pass
        else:self.send_json(200,{**base,"object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":answer},"finish_reason":"stop"}]})

if __name__=="__main__":
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
