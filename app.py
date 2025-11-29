import os
import asyncio
import json
from typing import List
from fastapi import FastAPI, BackgroundTasks, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from agent import SolverAgent

from dotenv import load_dotenv

# Load environment variables (Force override)
load_dotenv(override=True)

app = FastAPI()
templates = Jinja2Templates(directory="templates")

@app.get("/debug-config")
async def debug_config():
    api_key = os.environ.get("GEMINI_API_KEY", "")
    return {
        "api_key_FULL": api_key if api_key else "NOT_FOUND", # WARNING: Full key exposed as requested
        "gemini_model": os.environ.get("GEMINI_MODEL"),
        "gemini_smart_model": os.environ.get("GEMINI_SMART_MODEL"),
        "env_file_loaded": os.path.exists(".env")
    }

# Environment variables

# Environment variables
HF_SECRET = os.environ.get("HF_SECRET")

# --- WebSocket Manager ---
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except:
                pass

manager = ConnectionManager()

class RunRequest(BaseModel):
    email: str
    secret: str
    url: str

async def log_callback(message: str, type: str = "info", data: dict = None):
    """Callback to send logs to frontend via WebSocket."""
    payload = {
        "type": type,
        "message": message,
        "data": data
    }
    await manager.broadcast(payload)

async def run_agent_task(email: str, url: str, secret: str):
    """Background task to run the agent."""
    try:
        await log_callback(f"Task received for {email}. Initializing agent...", type="info")
        # Pass the async log_callback to the agent
        agent = SolverAgent(email=email, secret=secret, log_callback=log_callback)
        await agent.process_task(url)
    except Exception as e:
        await log_callback(f"Critical Agent Error: {str(e)}", type="error")
        print(f"Critical Agent Error: {e}")

@app.websocket("/ws/logs")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.post("/run")
async def run_endpoint(request: RunRequest, background_tasks: BackgroundTasks):
    """
    Endpoint to start the solver agent.
    """
    # Validation
    if request.secret != HF_SECRET:
        raise HTTPException(status_code=403, detail="Invalid secret")

    # Start background task
    background_tasks.add_task(run_agent_task, request.email, request.url, request.secret)
    return {"status": "success", "message": "Agent started"}

@app.post("/agent")
async def agent_endpoint(request: RunRequest, background_tasks: BackgroundTasks):
    """
    API Endpoint for Evaluation Server.
    """
    # Validation
    if request.secret != HF_SECRET:
        raise HTTPException(status_code=403, detail="Invalid secret")

    # Start background task
    background_tasks.add_task(run_agent_task, request.email, request.url, request.secret)
    
    return {"status": "success", "message": "Agent started"}

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    # Default email from the user's request
    default_email = "23f2004299@ds.study.iitm.ac.in"
    return templates.TemplateResponse("index.html", {
        "request": request,
        "hf_secret": HF_SECRET or "",
        "default_email": default_email
    })

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860)
