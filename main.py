"""
RescueMesh — FastAPI Backend
=============================
Run with:  uvicorn main:app --host 0.0.0.0 --port 8000 --reload
 
All phones + laptop must be on the SAME WiFi/hotspot.
Find your laptop IP:
  Windows → ipconfig
  Mac/Linux → ifconfig
Then update SERVER_IP in frontend/websocket.js
"""
 
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from pydantic import BaseModel
from typing import Optional
import json
import uuid
import asyncio
 
from database import get_db, Message, Resource, Node, SessionLocal
from ai_matcher import match_resources, triage_symptoms, translate_message, summarize_situation
 
 
# ─────────────────────────────────────────────────────────
app = FastAPI(title="RescueMesh API", version="1.0.0")
 
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
 
 
# ─────────────────────────────────────────────────────────
# MESH STATE — connected WebSocket nodes
# ─────────────────────────────────────────────────────────
class MeshManager:
    def __init__(self):
        self.active: dict[str, WebSocket] = {}   # device_id → WebSocket
 
    async def connect(self, device_id: str, ws: WebSocket):
        await ws.accept()
        self.active[device_id] = ws
        print(f"[MESH] Node joined: {device_id} | Total: {len(self.active)}")
 
    def disconnect(self, device_id: str):
        self.active.pop(device_id, None)
        print(f"[MESH] Node left:  {device_id} | Total: {len(self.active)}")
 
    async def broadcast(self, message: dict, exclude: Optional[str] = None):
        """Send message to all connected nodes except sender."""
        dead = []
        for device_id, ws in self.active.items():
            if device_id != exclude:
                try:
                    await ws.send_json(message)
                except Exception:
                    dead.append(device_id)
        for d in dead:
            self.active.pop(d, None)
 
    async def send_to(self, device_id: str, message: dict):
        """Send message to one specific node."""
        ws = self.active.get(device_id)
        if ws:
            try:
                await ws.send_json(message)
            except Exception:
                self.active.pop(device_id, None)
 
    @property
    def count(self):
        return len(self.active)
 
    @property
    def device_ids(self):
        return list(self.active.keys())
 
 
mesh = MeshManager()
 
 
# ─────────────────────────────────────────────────────────
# PYDANTIC MODELS (request bodies)
# ─────────────────────────────────────────────────────────
class ResourceCreate(BaseModel):
    have: Optional[str] = ""
    need: Optional[str] = ""
    sender: str
    sender_name: Optional[str] = "Anonymous"
    lat: Optional[float] = 0.0
    lng: Optional[float] = 0.0
 
class TranslateRequest(BaseModel):
    text: str
    target_lang: str = "English"
 
class TriageRequest(BaseModel):
    symptoms: str
 
class BroadcastRequest(BaseModel):
    content: str
    sender: Optional[str] = "Authority"
 
 
# ─────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────
def save_message(data: dict, db: Session):
    """Persist a message to SQLite, ignore duplicates by ID."""
    existing = db.query(Message).filter(Message.id == data.get("id")).first()
    if existing:
        return existing
 
    msg = Message(
        id         = data.get("id", str(uuid.uuid4())),
        type       = data.get("type", "general"),
        priority   = data.get("priority", 4),
        content    = data.get("content", ""),
        sender     = data.get("sender", "unknown"),
        sender_name= data.get("sender_name", "Anonymous"),
        lat        = data.get("lat", 0.0),
        lng        = data.get("lng", 0.0),
        relay_path = data.get("relay_path", ""),
        timestamp  = datetime.utcnow()
    )
    db.add(msg)
    db.commit()
    return msg
 
 
def upsert_node(device_id: str, data: dict, online: bool, db: Session):
    """Update or create a node record."""
    node = db.query(Node).filter(Node.device_id == device_id).first()
    if node:
        node.last_seen = datetime.utcnow()  # type: ignore
        node.is_online = 1 if online else 0  # type: ignore
        if data.get("lat"): 
            node.lat = data["lat"]  # type: ignore
        if data.get("lng"): 
            node.lng = data["lng"]  # type: ignore
    else:
        node = Node(
            device_id = device_id,
            name      = data.get("sender_name", device_id),
            lat       = data.get("lat", 0.0),
            lng       = data.get("lng", 0.0),
            is_online = 1
        )
        db.add(node)
    db.commit()
 
 
# ─────────────────────────────────────────────────────────
# WEBSOCKET ENDPOINT — the mesh
# ─────────────────────────────────────────────────────────
@app.websocket("/ws/{device_id}")
async def websocket_endpoint(ws: WebSocket, device_id: str):
    db = SessionLocal()
 
    await mesh.connect(device_id, ws)
    upsert_node(device_id, {}, True, db)
 
    # Tell ALL nodes: someone joined
    await mesh.broadcast({
        "event"    : "node_joined",
        "device_id": device_id,
        "count"    : mesh.count,
        "devices"  : mesh.device_ids
    })
 
    # Send this new node all recent messages (catch-up sync)
    recent = (db.query(Message)
                .filter(Message.is_expired == 0)
                .order_by(Message.priority, Message.timestamp.desc())
                .limit(50)
                .all())
    for msg in recent:
        try:
            await ws.send_json({
                "event"      : "sync",
                "id"         : msg.id,
                "type"       : msg.type,
                "priority"   : msg.priority,
                "content"    : msg.content,
                "sender"     : msg.sender,
                "sender_name": msg.sender_name,
                "lat"        : msg.lat,
                "lng"        : msg.lng,
                "relay_path" : msg.relay_path,
                "timestamp"  : msg.timestamp.isoformat()
            })
        except Exception:
            break
 
    try:
        while True:
            raw  = await ws.receive_text()
            data = json.loads(raw)
 
            # Stamp with server-side ID if missing
            if not data.get("id"):
                data["id"] = str(uuid.uuid4())
 
            # Append this node to relay path
            existing_path = data.get("relay_path", "")
            data["relay_path"] = (
                existing_path + f" → {device_id}"
                if existing_path else device_id
            )
 
            # Persist to DB (deduplication by ID)
            save_message(data, db)
 
            # Update node location if provided
            upsert_node(device_id, data, True, db)
 
            # Relay to ALL other connected nodes
            await mesh.broadcast(data, exclude=device_id)
 
    except WebSocketDisconnect:
        mesh.disconnect(device_id)
        upsert_node(device_id, {}, False, db)
        await mesh.broadcast({
            "event"    : "node_left",
            "device_id": device_id,
            "count"    : mesh.count,
            "devices"  : mesh.device_ids
        })
    finally:
        db.close()
 
 
# ─────────────────────────────────────────────────────────
# REST ENDPOINTS
# ─────────────────────────────────────────────────────────
 
@app.get("/")
def root():
    return {
        "status"      : "RescueMesh server running",
        "mesh_nodes"  : mesh.count,
        "connected"   : mesh.device_ids,
        "docs"        : "/docs"
    }
 
 
# ── Messages ──────────────────────────────────────────────
@app.get("/messages")
def get_messages(db: Session = Depends(get_db)):
    """Get all active messages sorted by priority."""
    msgs = (db.query(Message)
              .filter(Message.is_expired == 0)
              .order_by(Message.priority, Message.timestamp.desc())
              .limit(100)
              .all())
    return [{
        "id"         : m.id,
        "type"       : m.type,
        "priority"   : m.priority,
        "content"    : m.content,
        "sender"     : m.sender,
        "sender_name": m.sender_name,
        "lat"        : m.lat,
        "lng"        : m.lng,
        "relay_path" : m.relay_path,
        "timestamp"  : m.timestamp.isoformat()
    } for m in msgs]
 
 
@app.get("/messages/sos")
def get_sos_messages(db: Session = Depends(get_db)):
    """Get only SOS / critical messages for the map."""
    msgs = (db.query(Message)
              .filter(Message.type.in_(["sos", "medical", "rescue"]))
              .filter(Message.is_expired == 0)
              .order_by(Message.timestamp.desc())
              .all())
    return [{"id": m.id, "type": m.type, "priority": m.priority,
             "content": m.content, "sender_name": m.sender_name,
             "lat": m.lat, "lng": m.lng} for m in msgs]
 
 
# ── Nodes / Mesh status ───────────────────────────────────
@app.get("/mesh/status")
def mesh_status(db: Session = Depends(get_db)):
    """Live mesh status — survivor count, connected devices."""
    online_nodes = db.query(Node).filter(Node.is_online == 1).all()
    return {
        "connected_count": mesh.count,
        "device_ids"     : mesh.device_ids,
        "nodes"          : [{
            "device_id": n.device_id,
            "name"     : n.name,
            "lat"      : n.lat,
            "lng"      : n.lng,
            "battery"  : n.battery,
            "last_seen": n.last_seen.isoformat()
        } for n in online_nodes]
    }
 
 
# ── Resources ─────────────────────────────────────────────
@app.get("/resources")
def get_resources(db: Session = Depends(get_db)):
    resources = db.query(Resource).order_by(Resource.timestamp.desc()).all()
    return [{
        "id"         : r.id,
        "have"       : r.have,
        "need"       : r.need,
        "sender"     : r.sender,
        "sender_name": r.sender_name,
        "lat"        : r.lat,
        "lng"        : r.lng,
        "timestamp"  : r.timestamp.isoformat()
    } for r in resources]
 
 
@app.post("/resources")
async def post_resource(body: ResourceCreate, db: Session = Depends(get_db)):
    """Post a resource (have or need). Broadcast to mesh."""
    resource = Resource(
        id          = str(uuid.uuid4()),
        have        = body.have,
        need        = body.need,
        sender      = body.sender,
        sender_name = body.sender_name,
        lat         = body.lat,
        lng         = body.lng
    )
    db.add(resource)
    db.commit()
 
    # Broadcast resource post to entire mesh
    await mesh.broadcast({
        "id"         : resource.id,
        "type"       : "resource",
        "priority"   : 3,
        "content"    : f"HAS: {body.have} | NEEDS: {body.need}",
        "sender"     : body.sender,
        "sender_name": body.sender_name,
        "lat"        : body.lat,
        "lng"        : body.lng,
        "relay_path" : "server"
    })
    return {"status": "posted", "id": resource.id}
 
 
# ── Authority Broadcast ───────────────────────────────────
@app.post("/broadcast/authority")
async def authority_broadcast(body: BroadcastRequest, db: Session = Depends(get_db)):
    """
    Send a full-screen emergency alert to ALL connected devices.
    Used by rescue coordinators / authorities.
    """
    msg_id = str(uuid.uuid4())
    save_message({
        "id"         : msg_id,
        "type"       : "broadcast",
        "priority"   : 1,
        "content"    : body.content,
        "sender"     : body.sender,
        "sender_name": "⚠️ AUTHORITY",
        "relay_path" : "authority"
    }, db)
 
    await mesh.broadcast({
        "event"      : "authority_alert",
        "id"         : msg_id,
        "type"       : "broadcast",
        "priority"   : 1,
        "content"    : body.content,
        "sender_name": "⚠️ AUTHORITY",
        "timestamp"  : datetime.utcnow().isoformat()
    })
    return {"status": "broadcast sent", "recipients": mesh.count}
 
 
# ── Wayanad Simulation (DEMO MODE) ────────────────────────
@app.post("/demo/simulate-wayanad")
async def simulate_wayanad(db: Session = Depends(get_db)):
    """
    Pre-seeds the mesh with realistic Wayanad disaster scenario.
    Call this during the demo to show a real disaster simulation.
    """
    # Wayanad landslide zone coordinates
    WAYANAD_LAT = 11.6854
    WAYANAD_LNG = 76.1320
 
    demo_messages = [
        {"type": "sos",      "priority": 1, "content": "Medical emergency — landslide survivor, broken leg, need immediate help",
         "sender": "node_wayanad_01", "sender_name": "Raju (Plantation Worker)", "lat": WAYANAD_LAT + 0.002, "lng": WAYANAD_LNG + 0.001},
        {"type": "sos",      "priority": 1, "content": "4 people trapped under debris near Mundakkai village. Need rescue team urgently",
         "sender": "node_wayanad_02", "sender_name": "Priya Nair", "lat": WAYANAD_LAT - 0.003, "lng": WAYANAD_LNG + 0.002},
        {"type": "resource", "priority": 3, "content": "HAS: First aid kit, bottled water (20L) | NEEDS: nothing",
         "sender": "node_wayanad_03", "sender_name": "Rescue Volunteer", "lat": WAYANAD_LAT + 0.005, "lng": WAYANAD_LNG - 0.001},
        {"type": "sos",      "priority": 2, "content": "Family of 5 stranded on rooftop. Children need food and water.",
         "sender": "node_wayanad_04", "sender_name": "Anand Kumar", "lat": WAYANAD_LAT - 0.001, "lng": WAYANAD_LNG + 0.004},
        {"type": "general",  "priority": 4, "content": "Main bridge to Chooralmala is destroyed. Use forest road via Attamala.",
         "sender": "node_wayanad_05", "sender_name": "Local Guide", "lat": WAYANAD_LAT, "lng": WAYANAD_LNG},
    ]
 
    for demo_msg in demo_messages:
        demo_msg["id"] = str(uuid.uuid4())
        demo_msg["relay_path"] = f"{demo_msg['sender']} → mesh_relay"
        save_message(demo_msg, db)
        await mesh.broadcast(demo_msg)
        await asyncio.sleep(0.8)   # slight delay for dramatic effect
 
    # Also post demo resources
    demo_resources = [
        Resource(id=str(uuid.uuid4()), need="insulin", sender="node_wayanad_01",
                 sender_name="Raju (Plantation Worker)", lat=WAYANAD_LAT + 0.002, lng=WAYANAD_LNG + 0.001),
        Resource(id=str(uuid.uuid4()), have="insulin (2 doses)", sender="node_wayanad_03",
                 sender_name="Rescue Volunteer", lat=WAYANAD_LAT + 0.005, lng=WAYANAD_LNG - 0.001),
    ]
    for r in demo_resources:
        db.add(r)
    db.commit()
 
    return {
        "status"  : "Wayanad simulation loaded",
        "messages": len(demo_messages),
        "tip"     : "Now call /ai/match to see the insulin match!"
    }
 
 
# ── AI Endpoints ──────────────────────────────────────────
@app.get("/ai/match")
async def ai_match(db: Session = Depends(get_db)):
    """Match people who need resources with people who have them."""
    resources = db.query(Resource).all()
    needs = [r for r in resources if r.need is not None and r.need.strip()]
    have  = [r for r in resources if r.have is not None and r.have.strip()]
 
    result = match_resources(needs, have)
 
    # Broadcast the AI match to all nodes as a priority message
    if "MATCH" in result:
        match_msg = {
            "id"         : str(uuid.uuid4()),
            "type"       : "ai_match",
            "priority"   : 1,
            "content"    : f"🤖 AI MATCH FOUND:\n{result}",
            "sender"     : "RescueMesh AI",
            "sender_name": "🤖 RescueMesh AI",
            "relay_path" : "server"
        }
        save_message(match_msg, db)
        await mesh.broadcast(match_msg)
 
    return {"result": result, "needs_count": len(needs), "have_count": len(have)}
 
 
@app.post("/ai/triage")
def ai_triage(body: TriageRequest):
    """First-aid guidance for described symptoms."""
    advice = triage_symptoms(body.symptoms)
    return {"advice": advice}
 
 
@app.post("/ai/translate")
def ai_translate(body: TranslateRequest):
    """Translate a message into the target language."""
    translated = translate_message(body.text, body.target_lang)
    return {"original": body.text, "translated": translated, "language": body.target_lang}
 
 
@app.get("/ai/situation")
def ai_situation(db: Session = Depends(get_db)):
    """Generate a situation brief for rescue teams."""
    messages  = (db.query(Message)
                   .filter(Message.is_expired == 0)
                   .order_by(Message.priority)
                   .limit(20)
                   .all())
    resources = db.query(Resource).all()
    brief = summarize_situation(messages, resources)
    critical_count = 0
    for m in messages:
        if m.priority == 1:  # type: ignore
            critical_count += 1
    return {
        "brief"          : brief,
        "total_messages" : len(messages),
        "critical_count" : critical_count
    }
 
 
# ── Utility ───────────────────────────────────────────────
@app.delete("/admin/clear")
def clear_all(db: Session = Depends(get_db)):
    """Clear all messages and resources. Use for demo reset."""
    db.query(Message).delete()
    db.query(Resource).delete()
    db.query(Node).delete()
    db.commit()
    return {"status": "All data cleared. Ready for demo."}
 