import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Form
from fastapi.responses import HTMLResponse
import uvicorn
import random


from agent import *

# Track selected model in memory (must be defined before usage)
selected_model = current_model_name  # Initialize with the current model from agent

app = FastAPI()

panel_texts = {
    "memory": "memory",
    "speak": "speak",
    "wm": "wm",
    "stats": "stats"
}

clients = set()  # Connected WebSocket clients

async def data_updater():
    while True:
        try:
            # Process agent logic
            read_and_delete()
            
            # Update panel texts with current agent state
            try:
                memory = memory_storage  # Direct access to global memory
                if memory:
                    memory_str = '<br><br>'.join([str(m).replace('\n', '<br>') for m in memory])
                    panel_texts['memory'] = f"<b>Memory ({len(memory)} items):</b><br>{memory_str}"
                else:
                    panel_texts['memory'] = "<b>Memory:</b><br>No memory yet"
            except Exception as e:
                panel_texts['memory'] = f"<b>Memory:</b> Error - {str(e)}"
            
            try:
                speak_content = print_speak()
                panel_texts['speak'] = f"<b>Speaking:</b><br>{speak_content.replace(chr(10), '<br>')}"
            except Exception as e:
                panel_texts['speak'] = f"<b>Speaking:</b><br>{str(e)}"
            
            try:
                wm = working_memory_storage  # Direct access to working memory
                if wm:
                    wm_str = '<br><br>---<br><br>'.join([str(item).replace('\n', '<br>') for item in wm])
                    panel_texts['wm'] = f"<b>Working Memory ({len(wm)} items):</b><br>{wm_str}"
                else:
                    panel_texts['wm'] = "<b>Working Memory:</b><br>Empty"
            except Exception as e:
                panel_texts['wm'] = f"<b>Working Memory:</b> Error - {str(e)}"
            
            # Update tool call statistics
            try:
                stats = get_tool_stats()
                no_tool_rounds = get_no_tool_rounds()
                if stats:
                    stats_str = '<br>'.join([f"{name}: {count}" for name, count in sorted(stats.items(), key=lambda x: x[1], reverse=True)])
                    total_calls = sum(stats.values())
                    panel_texts['stats'] = f"<b>Tool Calls ({total_calls} total):</b><br>{stats_str}<br><br><b>Rounds with no tool calls:</b> {no_tool_rounds}"
                else:
                    panel_texts['stats'] = f"<b>Tool Calls:</b><br>No calls yet<br><br><b>Rounds with no tool calls:</b> {no_tool_rounds}"
            except Exception as e:
                panel_texts['stats'] = f"<b>Tool Calls:</b> Error - {str(e)}"
            
            # Broadcast updated data to all clients
            disconnected = []
            for client in clients:
                try:
                    await client.send_json(panel_texts)
                except Exception:
                    disconnected.append(client)
            for d in disconnected:
                clients.remove(d)
                
        except Exception as e:
            print(f"Error in data_updater: {e}")
            
        await asyncio.sleep(1)

@app.on_event("startup")
async def startup_event():
    # Start the background updater task when the app starts
    asyncio.create_task(data_updater())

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

@app.get("/")
async def get():
    global selected_model
    return HTMLResponse(get_main_html(selected_model))

@app.post("/set_model")
async def set_model(model: str = Form(...)):
    global selected_model
    set_ollama_model(model)
    selected_model = model
    
    # Clear all internal state
    global memory_storage, working_memory_storage, skipped_rounds
    memory_storage.clear()
    working_memory_storage.clear()
    skipped_rounds = 0
    
    # Reset tool call statistics
    reset_tool_stats()
    
    # Clear output file
    try:
        with open('output.txt', 'w') as file:
            file.write("")
    except:
        pass
    
    # Clear questions file
    try:
        with open('questions.txt', 'w') as file:
            file.write("")
    except:
        pass
    
    return HTMLResponse(get_main_html(selected_model))

@app.post("/ask_question")
async def ask_question(question: str = Form(...)):
    # Reset tool statistics when user asks a new question
    reset_tool_stats()
    
    # Write question to questions.txt for agent to process
    with open('questions.txt', 'w') as file:
        file.write(question)
    return {"status": "ok"}  # Return JSON instead of full HTML

def get_model_options_html(selected_model=None):
    models = list_ollama_models()
    options = "".join([
        f'<option value="{m}"' + (" selected" if m == selected_model else "") + f'>{m}</option>' for m in models
    ])
    return options

def get_main_html(selected_model=None):
    current_model_display = selected_model if selected_model else "None"
    return f"""
<!DOCTYPE html>
<html>
<head>
    <title>Live Panels</title>
    <style>
        .panel {{ border: 1px solid #ccc; padding: 1em; margin: 1em; font-size: 1.2em; }}
        .controls {{ margin: 1em; padding: 1em; border: 1px solid #ddd; background: #f9f9f9; }}
        .controls form {{ margin: 0.5em 0; }}
        .controls input[type="text"] {{ width: 60%; padding: 0.5em; }}
        .controls button {{ padding: 0.5em 1em; }}
        .current-model {{ font-weight: bold; color: #2563eb; margin-bottom: 1em; }}
    </style>
</head>
<body>
    <div class="controls">
        <div class="current-model">Current Model: {current_model_display}</div>
        <form method='post' action='/set_model'>
            <label for='model'>Select Ollama Model:</label>
            <select name='model' id='model'>
                {get_model_options_html(selected_model)}
            </select>
            <button type='submit'>Set Model</button>
        </form>
        
        <form id='questionForm' onsubmit='return askQuestion(event)'>
            <label for='question'>Ask a question:</label><br>
            <input type='text' name='question' id='question' placeholder='Type your question here...' required>
            <button type='submit'>Ask</button>
        </form>
    </div>
    
    <div id="memory" class="panel">Loading...</div>
    <div id="speak" class="panel">Loading...</div>
    <div id="wm" class="panel">Loading...</div>
    <div id="stats" class="panel">Loading...</div>

    <script>
        const ws = new WebSocket("ws://localhost:8000/ws");
        ws.onmessage = function(event) {{
            const data = JSON.parse(event.data);
            for (const key in data) {{
                document.getElementById(key).innerHTML = data[key];
            }}
        }};
        ws.onopen = function() {{
            setInterval(() => ws.send("ping"), 5000);
        }};
        
        function askQuestion(event) {{
            event.preventDefault();
            const question = document.getElementById('question').value;
            
            // Send question via fetch API
            fetch('/ask_question', {{
                method: 'POST',
                headers: {{
                    'Content-Type': 'application/x-www-form-urlencoded',
                }},
                body: 'question=' + encodeURIComponent(question)
            }})
            .then(response => {{
                if (response.ok) {{
                    document.getElementById('question').value = '';  // Clear input
                }}
            }})
            .catch(error => console.error('Error:', error));
            
            return false;
        }}
    </script>
</body>
</html>
"""

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
