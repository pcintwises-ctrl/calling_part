import os
import time
import json
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

app = FastAPI()

templates = Jinja2Templates(directory="templates")

# --- ระบบ Database ง่ายๆ ด้วย JSON ---
DB_FILE = "database.json"

def load_db():
    if not os.path.exists(DB_FILE):
        return {"alerts": [], "nodes": {}}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # ตรวจสอบโครงสร้างข้อมูลให้ถูกต้อง
            if "alerts" not in data: data["alerts"] = []
            if "nodes" not in data: data["nodes"] = {}
            return data
    except Exception as e:
        print(f"Error loading DB: {e}")
        return {"alerts": [], "nodes": {}}

def save_db(data):
    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving DB: {e}")

# โหลดข้อมูลเริ่มต้น
db = load_db()
active_alerts = db["alerts"]
nodes_info = db["nodes"]

# --- Pydantic Models ---
class PartRequest(BaseModel):
    mac_address: str
    status: str

class ClearRequest(BaseModel):
    mac_address: str

class PingRequest(BaseModel):
    mac_address: str
    status: str

class AddNodeRequest(BaseModel):
    mac_address: str

# Model สำหรับตอนลบ Node
class DeleteNodeRequest(BaseModel):
    mac_address: str

# --- Routes ---

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

# API: ดึงข้อมูลรวมสำหรับอัปเดตหน้าเว็บ (Optimization)
@app.get("/api/get_dashboard_data")
async def get_dashboard_data():
    current_time = time.time()
    display_nodes = {}
    
    # คำนวณสถานะ Online/Offline
    for mac, info in nodes_info.items():
        is_online = info.get("last_seen", 0) > 0 and (current_time - info.get("last_seen", 0)) < 25
        display_nodes[mac] = {
            "status": info.get("status", "Unknown"),
            "online": is_online
        }
    
    return {
        "alerts": active_alerts,
        "nodes": display_nodes
    }

@app.post("/api/request_part")
async def request_part(data: PartRequest):
    global db, active_alerts
    if data.mac_address not in active_alerts:
        active_alerts.append(data.mac_address)
        # ตรวจสอบว่าเครื่องมีในฐานข้อมูลหรือยัง ถ้าไม่มีให้แอดอัตโนมัติ
        if data.mac_address not in nodes_info:
            nodes_info[data.mac_address] = {}
        
        nodes_info[data.mac_address]["last_seen"] = time.time()
        nodes_info[data.mac_address]["status"] = "กำลังรออะไหล่ 🚨"
        
        # บันทึกลงไฟล์
        db["alerts"] = active_alerts
        db["nodes"] = nodes_info
        save_db(db)
        print(f"🚨 เครื่อง {data.mac_address} ขออะไหล่! (DB Saved)")
    return {"message": "Success", "current_queue": active_alerts}

@app.get("/api/check_alert")
async def check_alert():
    return active_alerts

@app.post("/api/clear_alert")
async def clear_alert(data: ClearRequest):
    global db, active_alerts
    if data.mac_address in active_alerts:
        active_alerts.remove(data.mac_address)
        if data.mac_address in nodes_info:
            nodes_info[data.mac_address]["status"] = "ปกติ ✅"
        
        # บันทึกลงไฟล์
        db["alerts"] = active_alerts
        db["nodes"] = nodes_info
        save_db(db)
        print(f"✅ เคลียร์คิว {data.mac_address} (DB Saved)")
    return {"status": "cleared"}

@app.post("/api/ping")
async def ping_node(data: PingRequest):
    # ไม่ต้องเซฟไฟล์ทุกครั้งที่ Ping เพื่อไม่ให้คอมทำงานหนัก (เซฟเฉพาะตอนสถานะเปลี่ยน)
    if data.mac_address in nodes_info:
        old_status = nodes_info[data.mac_address].get("status", "")
        nodes_info[data.mac_address]["last_seen"] = time.time()
        nodes_info[data.mac_address]["status"] = data.status
        
        # ถ้าสถานะเปลี่ยน (เช่น จาก Offline เป็น Online) ค่อยเซฟ
        if old_status != data.status and data.status == "ปกติ ✅":
             db["nodes"] = nodes_info
             save_db(db)
    return {"status": "ok"}

@app.post("/api/add_node")
async def add_node(data: AddNodeRequest):
    global db, nodes_info
    if data.mac_address not in nodes_info:
        nodes_info[data.mac_address] = {"last_seen": 0, "status": "รอการเชื่อมต่อ ⏳"}
        # บันทึกลงไฟล์
        db["nodes"] = nodes_info
        save_db(db)
        print(f"➕ เพิ่มเครื่อง {data.mac_address} โดยแอดมิน (DB Saved)")
    return {"status": "success"}

# --- API: ลบ Node ทิ้ง ---
@app.post("/api/delete_node")
async def delete_node(data: DeleteNodeRequest):
    global db, nodes_info, active_alerts
    deleted = False
    
    # 1. ลบออกจากรายชื่อเครื่อง
    if data.mac_address in nodes_info:
        del nodes_info[data.mac_address]
        deleted = True
        
    # 2. ลบออกจากคิวถ้าค้างอยู่
    if data.mac_address in active_alerts:
        active_alerts.remove(data.mac_address)
        deleted = True
        
    # บันทึกถ้ามีการลบจริง
    if deleted:
        db["nodes"] = nodes_info
        db["alerts"] = active_alerts
        save_db(db)
        print(f"🗑️ ลบเครื่อง {data.mac_address} ทิ้งเรียบร้อย (DB Saved)")
        
    return {"status": "success"}

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8001))
    print(f"🚀 Server (Production Mode) is running on http://0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port)