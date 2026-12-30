"""Mosaic Report desktop launcher, loopback HTTP transport and smoke test."""
import os
import sys
import argparse
import gzip
import json
import secrets
import shutil
import tempfile
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("MPLBACKEND","Agg")
from workspace import Workspace, VERSION, BASE, jsonbytes


def self_test():
    import openpyxl
    from figures import export_figure
    with tempfile.TemporaryDirectory() as tmp:
        w=Workspace(tmp)
        w.load({"copies":3,"replace":True})
        sections=list(w.sections.values())
        opts=json.loads((BASE/"settings.json").read_text())
        opts.update(methods=["area","clusters","neighbors","lda"],source="CD45p",target="ECADp",phenotype="Cluster")
        w.run({"settings":opts},sections)
        for s in sections:
            d=s.df
            assert len(d)==10991 and d.CD45pECADp.sum()==510 and d.ROI.sum()==1492
            assert (d.Region==1).sum()==6121 and d.ClusterID.max()==17
            assert (d.ClusterID>0).sum()==2114 and d.final_topics.notna().all()
            assert d.final_topics.equals(sections[0].df.final_topics)
        outputs=export_figure([(s.df,s.meta,dict(kind="map",mode=12,marker="final_topics"))],
            dict(width_mm=90,height_mm=90,dpi=300,formats=["pdf","png","jpg"]),tmp)
        assert all((Path(tmp)/("figure."+s)).stat().st_size>1000 for s in ("png","pdf","jpg"))
        if os.environ.get("MOSAIC_CHECK_EMBEDDINGS") == "1":
            from advanced import analyze
            result,_=analyze([(s.meta,s.df.iloc[:64])],dict(methods=["umap","phenograph","tsne"],
                features=["CD45","ECAD","SMA"],k=5,perplexity=8))
            matrix=result[s.meta["id"]]
            assert matrix.shape==(64,5) and matrix.notna().all().all()
            print("PASS standalone UMAP, t-SNE and Jaccard/Louvain graph clustering")
        print("PASS Mosaic Report",VERSION,"3 x 10,991 Exemplar-001 cells, spatial analysis and scientific export")


class ReportServer(ThreadingHTTPServer):
    # Chrome requests the UI scripts and styles together. Leave enough room
    # for the whole burst even if the Windows accept loop is briefly busy.
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,data,mime="application/json",code=200,name=None):
        stream = isinstance(data, Path)
        if not stream and not isinstance(data,bytes):data=jsonbytes(data)
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'")
        if name:self.send_header("Content-Disposition",'attachment; filename="'+name+'"')
        if not stream and len(data)>75000 and mime=="application/json" and "gzip" in self.headers.get("Accept-Encoding",""):
            data=gzip.compress(data,compresslevel=1)
            self.send_header("Content-Encoding","gzip")
        self.send_header("Content-Length",str(data.stat().st_size if stream else len(data)))
        self.end_headers()
        try:
            if stream:
                with data.open("rb") as source:
                    shutil.copyfileobj(source, self.wfile, length=1024**2)
            else:
                self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass

    def allowed(self):
        return (self.headers.get("Host")==self.server.host and self.path.startswith(self.server.prefix)
                and self.headers.get("Origin", "http://"+self.server.host)=="http://"+self.server.host)

    def do_GET(self):
        if not self.allowed():return self.send({},code=403)
        page=self.path[len(self.server.prefix):].split("?")[0]
        if page=="progress":return self.send(self.server.state.progress)
        if page.startswith("file/"):
            path=self.server.state.files.get(page[5:])
            if path and path.is_file():
                if path.suffix==".csv":return self.send(path.read_bytes(),"text/csv; charset=utf-8",name=path.name)
                if path.suffix==".png":return self.send(path.read_bytes(),"image/png")
                return self.send(path,"application/octet-stream",name=path.name)
        if page=="tutorial":
            return self.send((BASE/"docs"/"index.html").read_bytes(),"text/html; charset=utf-8")
        page=page or "index.html"
        mime={"html":"text/html; charset=utf-8","js":"text/javascript; charset=utf-8","css":"text/css; charset=utf-8"}
        if page in {"index.html","app.js","compare.js","charts.js","style.css","analysis.js","pop.js","spatial-ui.js","figure-ui.js","immune-ui.js","cohort.js","prepare.js","studio.js","projects.js","regional.js","update.js","studio.css","cohort.css","mosaic-import.js","csv-downloads.js","csv-downloads.css"}:
            return self.send((BASE/"web"/page).read_bytes(),mime[page.rsplit(".",1)[-1]])
        return self.send({},code=404)

    def do_POST(self):
        if not self.allowed() or self.path!=self.server.prefix+"api" or self.headers.get_content_type()!="application/json":
            return self.send({},code=403)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<1_200_000_000: raise ValueError("Import smaller groups of files.")
            payload=json.loads(self.rfile.read(length))
            if payload["action"]=="quit":
                self.send({})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            with self.server.lock:
                self.server.state.progress={}
                result=self.server.state.dispatch(payload)
            return self.send(result)
        except Exception as err:
            if not isinstance(err,(ValueError,KeyError)):traceback.print_exc()
            return self.send({"error":str(err) or "Could not complete the operation."},code=400)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--port",type=int,default=0)
    args=parser.parse_args()
    if args.self_test:return self_test()
    with tempfile.TemporaryDirectory(prefix="mosaic-report-") as tmp, ReportServer(("127.0.0.1",args.port),Handler) as server:
        server.host="127.0.0.1:"+str(server.server_port)
        server.state=Workspace(tmp)
        server.lock=threading.Lock()
        server.prefix="/"+secrets.token_urlsafe(24)+"/"
        url="http://"+server.host+server.prefix
        print(f"Mosaic Report {VERSION} | Keep this window open. Press Ctrl+C to stop.",flush=True)
        print(url,flush=True)
        if not args.no_browser:webbrowser.open(url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
