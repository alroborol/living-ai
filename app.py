import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import uvicorn
import random

from agent import *

app = FastAPI()

panel_texts = {
    "memory": "memory",
    "speak": "speak",
    "wm": "wm"
}

clients = set()  # Connected WebSocket clients

async def data_updater():
    while True:
        read_and_delete()
        # Update panel texts here however you want
        panel_texts['memory'] = f"Value: {random.randint(0, 100)} Memory: {get_working_memory().replace("\n", "<br>")}"
        panel_texts['speak'] = f"Value: {random.randint(0, 100)} Speaking: {print_speak()}"
        panel_texts['wm'] = f"Value: {random.randint(0, 100)} Working Memory: {print_speak()}"

        # Broadcast updated data to all clients
        disconnected = []
        for client in clients:
            try:
                await client.send_json(panel_texts)
            except Exception:
                disconnected.append(client)

        # Remove disconnected clients
        for d in disconnected:
            clients.remove(d)

        await asyncio.sleep(1)

@app.on_event("startup")
async def startup_event():
    # Start the background updater task when the app starts
    asyncio.create_task(data_updater())

@app.get("/")
async def get():
    return HTMLResponse(html)

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    try:
        while True:
            # Keep connection alive by receiving data (optional)
            await websocket.receive_text()
    except WebSocketDisconnect:
        clients.remove(websocket)

html = """
<!DOCTYPE html>
<html>
<head>
    <title>Live Panels</title>
    <style>
        .panel { border: 1px solid #ccc; padding: 1em; margin: 1em; font-size: 1.2em; }
    </style>
</head>
<body>
    <div id="memory" class="panel">Loading...</div>
    <div id="speak" class="panel">Loading...</div>
    <div id="wm" class="panel">Loading...</div>

    <script>
        const ws = new WebSocket("ws://localhost:8000/ws");
        ws.onmessage = function(event) {
            const data = JSON.parse(event.data);
            for (const key in data) {
                document.getElementById(key).innerHTML = data[key];
            }
        };
        ws.onopen = function() {
            // Send a ping to keep connection alive if needed
            setInterval(() => ws.send("ping"), 5000);
        };
    </script>
</body>
</html>
"""

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
