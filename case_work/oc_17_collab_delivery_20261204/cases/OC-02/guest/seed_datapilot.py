#!/usr/bin/env python3
"""Seed a genuine but deliberately stale Calc DataPilot before the episode.

This is one-time fixture preparation through LibreOffice's public UNO API,
not an extension or macro shipped to Agents. The task still requires actors
to update the source and refresh the DataPilot in the Calc GUI.
"""
from __future__ import annotations
import argparse, json, os, shutil, socket, subprocess, sys, time
from pathlib import Path

def prop(uno,name,value):
    p=uno.createUnoStruct("com.sun.star.beans.PropertyValue");p.Name=name;p.Value=value;return p

def main():
    ap=argparse.ArgumentParser();ap.add_argument("ods",type=Path);ap.add_argument("profile",type=Path);a=ap.parse_args()
    try:import uno
    except Exception as e:raise SystemExit("UNO_PYTHON_BRIDGE_UNAVAILABLE: "+type(e).__name__)
    soffice=shutil.which("soffice") or shutil.which("libreoffice")
    python=shutil.which("python3") or sys.executable
    if not soffice:raise SystemExit("LIBREOFFICE_NOT_FOUND")
    a.profile.mkdir(parents=True,exist_ok=True)
    with socket.socket() as s:s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    url=f"uno:socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext"
    proc=subprocess.Popen([soffice,"--headless","--norestore","--nodefault","--nofirststartwizard",
        f"-env:UserInstallation={a.profile.as_uri()}",f"--accept=socket,host=127.0.0.1,port={port};urp;StarOffice.ServiceManager"],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    doc=None
    try:
        local=uno.getComponentContext();resolver=local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver",local)
        remote=None
        for _ in range(80):
            try:remote=resolver.resolve(url);break
            except Exception:time.sleep(.25)
        if remote is None:raise RuntimeError("UNO_SERVICE_DID_NOT_START")
        desktop=remote.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop",remote)
        doc=desktop.loadComponentFromURL(uno.systemPathToFileUrl(str(a.ods.resolve())),"_blank",0,(prop(uno,"Hidden",True),prop(uno,"ReadOnly",False),prop(uno,"UpdateDocMode",3)))
        if doc is None:raise RuntimeError("ODS_OPEN_FAILED")
        src=doc.Sheets.getByName("Pivot_Source");dst=doc.Sheets.getByName("Pivot_View")
        tables=dst.getDataPilotTables();desc=tables.createDataPilotDescriptor()
        # Cover the complete 60 SKU x 4 site source table (header + 240 rows).
        # Leaving the original two-row sample here would make the refreshed
        # DataPilot appear live while silently ignoring almost every row.
        desc.setSourceRange(src.getCellRangeByName("A1:F241").getRangeAddress())
        fields=desc.getDataPilotFields()
        ROW=uno.Enum("com.sun.star.sheet.DataPilotFieldOrientation","ROW")
        DATA=uno.Enum("com.sun.star.sheet.DataPilotFieldOrientation","DATA")
        SUM=uno.Enum("com.sun.star.sheet.GeneralFunction","SUM")
        fields.getByName("sku").Orientation=ROW
        fields.getByName("site").Orientation=ROW
        fields.getByName("category").Orientation=ROW
        for name in ("demand","usable_supply","shortage"):
            f=fields.getByName(name);f.Orientation=DATA;f.Function=SUM
        address=dst.getCellRangeByName("A1").getCellAddress()
        tables.insertNewByName("OC02_PriorRevision",address,desc)
        doc.store()
        table_names=list(dst.getDataPilotTables().getElementNames())
        if "OC02_PriorRevision" not in table_names:raise RuntimeError("DATAPILOT_TABLE_NOT_STORED")
        print(json.dumps({"ok":True,"seeded_genuine_datapilot":True,"deliberately_stale":True,"source_range":"Pivot_Source.A1:F241","table_names":table_names,"target":"Pivot_View.A1"}))
    finally:
        if doc is not None:
            try:doc.close(True)
            except Exception:pass
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

if __name__=="__main__":main()
