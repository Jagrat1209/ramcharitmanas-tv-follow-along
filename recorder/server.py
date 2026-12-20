"""Paath Recorder. Local-only rehearsal capture, independent of all live positions."""
import argparse
import json
import os
import re
import shutil
import sys
import threading
import time
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from guides import ROOT, plans
from capture import Capture, Hardware, RATE
from background import render

LIBRARY=ROOT/"test data"/"Guided recordings"
TAKE=re.compile(r"[0-9]{8}-[0-9]{6}-[a-z]+-[0-9a-f]{8}")
ASSETS={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript"),
        "/Sundarkand.pdf":("../output/pdf/Sundarkand.pdf","application/pdf"),
        "/style.css":("style.css","text/css"),"/hindi.ttf":("../web/assets/NotoSansDevanagari.ttf","font/ttf")}


def write(folder,data):
    pending=folder/"take.pending"
    with pending.open("w",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(pending,folder/"take.json")


def notes(body):
    fields=body.get("notes",{})
    if not isinstance(fields,dict):
        raise ValueError("Check the take notes.")
    result={}
    for name in ("singers","sound","actual","comments"):
        value=fields.get(name,"")
        if not isinstance(value,str) or len(value)>5000:
            raise ValueError("Keep each note under 5,000 characters.")
        result[name]=value
    return result


class Studio:
    def __init__(self,root,hardware):
        self.root=root
        self.hardware=hardware
        self.guides=plans()
        self.lock=threading.RLock()
        self.capture=self.current=None
        self.last=None
        self.message=""
        self.heartbeat=time.monotonic()
        self.devices=hardware.devices()

    def read(self,key):
        if not isinstance(key,str) or not TAKE.fullmatch(key):
            raise ValueError("Invalid take.")
        return json.loads((self.root/key/"take.json").read_text("utf8"))

    def has_mixes(self,key):
        return (self.root/key/"simulated"/"mix.json").is_file()

    def listing(self):
        result=[]
        for f in self.root.glob("*/take.json"):
            try:
                item=self.read(f.parent.name)
                item["mixes"]=self.has_mixes(f.parent.name)
                if item["status"]=="recording" and item["id"]!=self.current:
                    item["status"]="interrupted"
                result.append(item)
            except (ValueError,KeyError,OSError):
                continue
        return sorted(result,key=lambda t:t["created"],reverse=True)

    def start(self,body,test):
        selected={}
        for key in ("k9","room"):
            idx=body.get(key)
            if idx is None:
                continue
            d=next((d for d in self.devices if d["id"]==idx),None)
            if not d or d in selected.values():
                raise ValueError("Choose different inputs or switch one off.")
            selected[key]=d
        if not selected:
            raise ValueError("Choose at least one input.")
        self.message=""
        folder=None
        if not test:
            plan=next((p for p in self.guides if p["id"]==body.get("plan")),None)
            if not plan:
                raise ValueError("Choose a reading first.")
            if shutil.disk_usage(self.root.parent).free<512*1024**2:
                raise ValueError("Free at least 512 MB before recording.")
            now=datetime.now().astimezone()
            key=now.strftime("%Y%m%d-%H%M%S-")+plan["id"]+"-"+uuid.uuid4().hex[:8]
            folder=self.root/key
            meta=dict(schema=1,id=key,created=now.isoformat(),plan=plan,notes=notes(body),
                      devices=selected,rate=RATE,status="recording",marks=[],seconds=0)
            folder.mkdir(parents=True)
            write(folder,meta)
            self.current=key
        self.capture=Capture(self.hardware,selected,folder)
        if not self.capture.ready.wait(7) or self.capture.halt.is_set():
            self.finish("Input did not start. Refresh inputs and check microphone access.")
            raise ValueError(self.message)
        self.heartbeat=time.monotonic()

    def finish(self,reason=""):
        cap=self.capture
        if cap:
            cap.stop()
            self.message=cap.error or reason
            if self.current:
                item=self.read(self.current)
                item.update(seconds=round(cap.duration,4),quality=cap.result,warning=self.message,
                            status="draft" if cap.duration else "interrupted")
                write(self.root/self.current,item)
                self.last=self.current
            self.current=self.capture=None

    def maintain(self):
        if self.capture:
            if not self.capture.thread.is_alive():
                self.finish()
            elif time.monotonic()-self.heartbeat>90:
                self.finish("Recorder page disconnected. Capture stopped automatically.")
            elif self.current and shutil.disk_usage(self.root).free<100*1024**2:
                self.finish("Disk space is low. Recording stopped.")

    def state(self):
        cap=self.capture
        mode=("recording" if self.current else "testing") if cap else "idle"
        return dict(mode=mode,id=self.current,last=self.last,message=self.message,
                    **(cap.view() if cap else {"seconds":0,"meters":{}}))

    def command(self,body):
        with self.lock:
            self.maintain()
            op=body.get("op")
            if op in ("init","poll","record","test"):
                self.heartbeat=time.monotonic()
            if op in ("record","test","refresh") and self.capture:
                raise ValueError("Stop the current session first.")
            if op=="refresh":
                self.devices=self.hardware.devices(True)
            elif op in ("record","test"):
                self.start(body,op=="test")
            elif op=="stop":
                self.finish()
            elif op in ("save","submit","mark"):
                item=self.read(body["id"])
                if op=="mark":
                    if item["id"]!=self.current or not self.capture:
                        raise ValueError("No active recording.")
                    index=body["index"]
                    if not isinstance(index,int) or not 0<=index<len(item["plan"]["cards"]):
                        raise ValueError("Unknown prompt.")
                    item["marks"].append(dict(card=index,at_s=self.capture.view()["seconds"],source="prompt navigation"))
                else:
                    item["notes"]=notes(body)
                    if op=="submit":
                        if item["status"] not in ("draft","submitted") or item["seconds"]<=0:
                            raise ValueError("Finish a playable take first.")
                        item["status"]="submitted"
                        item["submitted"]=datetime.now().astimezone().isoformat()
                write(self.root/item["id"],item)
                item["mixes"]=self.has_mixes(item["id"])
                return item
            elif op=="mix":
                if self.capture:
                    raise ValueError("Stop recording before making background copies.")
                key=body["id"]
                item=self.read(key)
                if item["status"]!="submitted" or item["id"]!=key:
                    raise ValueError("Submit the original recording first.")
                directory=self.root/key
                tracks={k:directory/(k+".wav") for k in ("k9","room") if k in item["devices"]}
                render(directory,tracks,key)
                return {"mixes":True}
            elif op=="folder":
                folder=self.root
                if body.get("id"):
                    folder=folder/self.read(body["id"])["id"]
                folder.mkdir(parents=True,exist_ok=True)
                os.startfile(folder)
            elif op not in ("poll","init","list"):
                raise ValueError("Unknown request.")
            result=self.state()
            if op in ("init","list","refresh","stop"):
                result.update(devices=self.devices,takes=self.listing())
            if op=="init":
                result.update(plans=self.guides)
            return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def headers_for(self,code,mime,size):
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(size))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'")
        self.end_headers()

    def valid(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        path=urlsplit(self.path).path
        try:
            if path in ASSETS:
                name,mime=ASSETS[path]
                data=(HERE/name).read_bytes()
                self.headers_for(200,mime,len(data))
                self.wfile.write(data)
                return
            match=re.fullmatch(r"/audio/([^/]+)/(k9|room)(?:-(light|medium|strong))?\.wav",path)
            if not match or not TAKE.fullmatch(match[1]):
                return self.send_error(404)
            folder=self.server.studio.root/match[1]
            src=(folder/"simulated"/(match[2]+"-"+match[3]+".wav") if match[3]
                 else folder/(match[2]+".wav"))
            with src.open("rb") as f:
                size=os.fstat(f.fileno()).st_size
                start,end=0,size-1
                header=self.headers.get("Range","")
                part=re.fullmatch(r"bytes=(\d+)-(\d*)",header)
                if part:
                    start=int(part[1])
                    end=min(end,int(part[2] or end))
                    if start>end:
                        return self.send_error(416)
                self.send_response(206 if part else 200)
                if part:
                    self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                self.send_header("Accept-Ranges","bytes")
                self.send_header("Cross-Origin-Resource-Policy","same-origin")
                self.send_header("Content-Type","audio/wav")
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length",str(end-start+1))
                self.end_headers()
                f.seek(start)
                remaining=end-start+1
                while remaining:
                    block=f.read(min(65536,remaining))
                    if not block: break
                    self.wfile.write(block)
                    remaining-=len(block)
        except ConnectionError:
            pass
        except FileNotFoundError:
            self.send_error(404)

    def do_POST(self):
        if (not self.valid() or self.path!="/api" or self.headers.get("X-Paath")!="recorder"
                or self.headers.get("Origin")!="http://"+self.headers["Host"]):
            return self.send_error(403)
        try:
            size=int(self.headers["Content-Length"])
            if not 0<size<=128000:
                raise ValueError("Notes too long.")
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):
                raise ValueError("Bad request.")
            result=self.server.studio.command(body)
            code=200
        except Exception as exc:
            result={"error":str(exc)}
            code=400
        data=json.dumps(result,ensure_ascii=False).encode("utf8")
        self.headers_for(code,"application/json",len(data))
        self.wfile.write(data)


def check_startup(studio):
    """Check the local page and device discovery without opening audio inputs."""
    from urllib.request import Request, build_opener, ProxyHandler
    client=build_opener(ProxyHandler({}))
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        server.studio=studio
        url=f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            for path in ASSETS:
                with client.open(url+path,timeout=10) as r:
                    if not r.read():
                        raise ValueError("Missing "+path)
            request=Request(url+"/api",b'{"op":"init"}',headers={"Origin":url,"X-Paath":"recorder"})
            with client.open(request,timeout=10) as r:
                data=json.load(r)
            print("Reading plans",len(data["plans"]))
            print("Inputs",data["devices"])
        finally:
            server.shutdown()


def serve(studio,port=0,launch=False):
    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
        server.studio=studio
        server.timeout=.5
        url=f"http://127.0.0.1:{server.server_port}/"
        print(url,flush=True)
        print("Paath Recorder | Keep this window open. Press Ctrl+C to finish and exit.",flush=True)
        if launch:
            webbrowser.open(url)
        try:
            while True:
                server.handle_request()
                with studio.lock:
                    studio.maintain()
        except KeyboardInterrupt:
            pass
        finally:
            with studio.lock:
                studio.finish("Recorder closed during capture.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    studio=Studio(LIBRARY,Hardware())
    if args.check:
        check_startup(studio)
    else:
        serve(studio,launch=args.open)

