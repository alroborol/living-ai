import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Form
from fastapi.responses import HTMLResponse
import uvicorn
import random
import os

from agent import *

# Track selected model in memory
selected_model = current_model_name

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
            # Process agent logic in a background thread to avoid blocking the event loop
            await asyncio.to_thread(read_and_delete)
            
            # Update panel texts with current agent state
            try:
                memory = memory_storage  # Direct access to global memory
                if memory:
                    items_html = ""
                    for m in memory:
                        items_html += f"""
                        <div class="memory-item">
                            <div class="memory-bullet"></div>
                            <div class="memory-content">{m}</div>
                        </div>
                        """
                    panel_texts['memory'] = items_html
                else:
                    panel_texts['memory'] = '<div class="empty-state">No long-term memories stored yet. Ask the agent questions or give it facts to remember!</div>'
            except Exception as e:
                panel_texts['memory'] = f'<div class="error-state">Error loading memory: {str(e)}</div>'
            
            try:
                speak_content = print_speak()
                if speak_content and speak_content.strip():
                    formatted = speak_content.replace('\n', '<br>')
                    panel_texts['speak'] = f"""
                    <div class="speak-bubble">
                        <div class="speak-avatar">🤖</div>
                        <div class="speak-text">{formatted}</div>
                    </div>
                    """
                else:
                    panel_texts['speak'] = '<div class="empty-state">Agent has not spoken yet.</div>'
            except Exception as e:
                panel_texts['speak'] = f'<div class="error-state">Error: {str(e)}</div>'
            
            try:
                wm = working_memory_storage  # Direct access to working memory
                if wm:
                    wm_html = ""
                    for item in reversed(wm):  # Show newest first
                        lines = item.split('\n')
                        formatted_lines = []
                        for line in lines:
                            if line.startswith("USER INPUT:"):
                                text = line.replace("USER INPUT:", "").strip()
                                formatted_lines.append(f'<div class="wm-line wm-user"><span class="badge badge-user">User</span> {text}</div>')
                            elif line.startswith("YOUR REPLY:"):
                                text = line.replace("YOUR REPLY:", "").strip()
                                formatted_lines.append(f'<div class="wm-line wm-agent"><span class="badge badge-agent">Agent</span> {text}</div>')
                            elif line.startswith("YOUR THOUGHT:"):
                                text = line.replace("YOUR THOUGHT:", "").strip()
                                formatted_lines.append(f'<div class="wm-line wm-thought"><span class="badge badge-thought">Thought</span> <i>{text}</i></div>')
                            elif line.startswith("ACTION:"):
                                text = line.replace("ACTION:", "").strip()
                                formatted_lines.append(f'<div class="wm-line wm-action"><span class="badge badge-action">Action</span> <code>{text}</code></div>')
                            elif line.startswith("CONSEQUENCE:"):
                                text = line.replace("CONSEQUENCE:", "").strip()
                                formatted_lines.append(f'<div class="wm-line wm-consequence"><span class="badge badge-consequence">Result</span> <pre>{text}</pre></div>')
                            elif line.strip():
                                formatted_lines.append(f'<div class="wm-line wm-text">{line}</div>')
                        
                        wm_html += f'<div class="wm-card">{"".join(formatted_lines)}</div>'
                    panel_texts['wm'] = wm_html
                else:
                    panel_texts['wm'] = '<div class="empty-state">Working memory is currently empty.</div>'
            except Exception as e:
                panel_texts['wm'] = f'<div class="error-state">Error loading working memory: {str(e)}</div>'
            
            # Update tool call statistics
            try:
                stats = get_tool_stats()
                no_tool_rounds = get_no_tool_rounds()
                if stats or no_tool_rounds:
                    total_calls = sum(stats.values())
                    max_calls = max(stats.values()) if stats else 1
                    
                    stats_html = f"""
                    <div class="stats-summary">
                        <div class="stat-box"><span class="stat-num">{total_calls}</span><span class="stat-label">Tool Calls</span></div>
                        <div class="stat-box"><span class="stat-num">{no_tool_rounds}</span><span class="stat-label">Thinking Rounds</span></div>
                    </div>
                    <div class="stats-bars">
                    """
                    for name, count in sorted(stats.items(), key=lambda x: x[1], reverse=True):
                        pct = (count / max_calls) * 100
                        stats_html += f"""
                        <div class="stat-bar-row">
                            <div class="stat-bar-info">
                                <span class="stat-bar-name"><code>{name}</code></span>
                                <span class="stat-bar-count">{count}</span>
                            </div>
                            <div class="stat-bar-bg">
                                <div class="stat-bar-fill" style="width: {pct}%"></div>
                            </div>
                        </div>
                        """
                    stats_html += "</div>"
                    panel_texts['stats'] = stats_html
                else:
                    panel_texts['stats'] = '<div class="empty-state">No tool metrics gathered yet.</div>'
            except Exception as e:
                panel_texts['stats'] = f'<div class="error-state">Error: {str(e)}</div>'
            
            # Broadcast updated data to all clients
            import time
            import agent
            key_status = "Configured" if get_gemini_api_key() else "Missing"
            cooldown_rem = max(0, int(agent.rate_limit_cooldown_until - time.time()))
            
            payload = panel_texts.copy()
            payload["api_key_status"] = key_status
            payload["current_model"] = current_model_name
            payload["cooldown_seconds"] = cooldown_rem
            
            disconnected = []
            for client in clients:
                try:
                    await client.send_json(payload)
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
        # Send initial data immediately
        import time
        import agent
        key_status = "Configured" if get_gemini_api_key() else "Missing"
        cooldown_rem = max(0, int(agent.rate_limit_cooldown_until - time.time()))
        initial_payload = panel_texts.copy()
        initial_payload["api_key_status"] = key_status
        initial_payload["current_model"] = current_model_name
        initial_payload["cooldown_seconds"] = cooldown_rem
        await websocket.send_json(initial_payload)
        
        while True:
            # Keep connection alive by receiving data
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

@app.post("/set_api_key")
async def set_api_key_endpoint(api_key: str = Form(...)):
    set_gemini_api_key(api_key)
    
    # Persist the API key to .env file
    try:
        # Load existing .env contents
        env_lines = []
        if os.path.exists(".env"):
            with open(".env", "r") as f:
                env_lines = f.readlines()
        
        # Replace or add GEMINI_API_KEY
        key_found = False
        new_lines = []
        for line in env_lines:
            if line.strip().startswith("GEMINI_API_KEY="):
                new_lines.append(f"GEMINI_API_KEY={api_key}\n")
                key_found = True
            else:
                new_lines.append(line)
        
        if not key_found:
            new_lines.append(f"GEMINI_API_KEY={api_key}\n")
            
        with open(".env", "w") as f:
            f.writelines(new_lines)
    except Exception as e:
        print(f"Error saving API key to .env: {e}")
        
    return {"status": "ok", "api_key_status": "Configured"}

@app.post("/ask_question")
async def ask_question(question: str = Form(...)):
    # Reset tool statistics when user asks a new question
    reset_tool_stats()
    
    # Write question to questions.txt for agent to process
    with open('questions.txt', 'w') as file:
        file.write(question)
    return {"status": "ok"}

def get_model_options_html(selected_model=None):
    models = list_ollama_models()
    options = "".join([
        f'<option value="{m}"' + (" selected" if m == selected_model else "") + f'>{m}</option>' for m in models
    ])
    return options

def get_main_html(selected_model=None):
    current_model_display = selected_model if selected_model else "gemini-2.0-flash"
    api_key_configured = "Configured" if get_gemini_api_key() else "Missing"
    
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Living AI Dashboard</title>
    <!-- Modern Premium Typography -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
    <style>
        :root {{
            --bg-color: #07080a;
            --surface-color: rgba(18, 20, 26, 0.75);
            --surface-border: rgba(255, 255, 255, 0.08);
            --text-color: #f3f4f6;
            --text-muted: #9ca3af;
            --primary-gradient: linear-gradient(135deg, #4f46e5, #8b5cf6, #ec4899);
            --primary-color: #8b5cf6;
            --accent-pink: #ec4899;
            --accent-blue: #3b82f6;
            --success-color: #10b981;
            --danger-color: #ef4444;
            --card-radius: 16px;
            --transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        }}

        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}

        body {{
            background-color: var(--bg-color);
            background-image: 
                radial-gradient(circle at 10% 20%, rgba(79, 70, 229, 0.15) 0%, transparent 40%),
                radial-gradient(circle at 90% 80%, rgba(236, 72, 153, 0.15) 0%, transparent 40%);
            background-attachment: fixed;
            color: var(--text-color);
            font-family: 'Outfit', sans-serif;
            min-height: 100vh;
            padding: 2rem;
            line-height: 1.5;
        }}

        /* Header */
        header {{
            max-width: 1400px;
            margin: 0 auto 2rem auto;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 1.5rem;
        }}

        .logo-section {{
            display: flex;
            flex-direction: column;
        }}

        .logo-text {{
            font-size: 2.2rem;
            font-weight: 700;
            letter-spacing: -0.05em;
            background: var(--primary-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 0.2rem;
        }}

        .subtitle {{
            font-size: 0.95rem;
            color: var(--text-muted);
            font-weight: 400;
            text-transform: uppercase;
            letter-spacing: 0.15em;
        }}

        /* Status Pill Bar */
        .status-bar {{
            background: var(--surface-color);
            backdrop-filter: blur(12px);
            border: 1px solid var(--surface-border);
            padding: 0.6rem 1.2rem;
            border-radius: 50px;
            display: flex;
            align-items: center;
            gap: 1.5rem;
            box-shadow: 0 4px 20px rgba(0,0,0,0.2);
        }}

        .status-pill {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            font-size: 0.85rem;
            font-weight: 500;
        }}

        .status-indicator {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: var(--success-color);
            box-shadow: 0 0 10px var(--success-color);
            animation: pulse 2s infinite;
        }}

        .status-key-indicator {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: var(--danger-color);
        }}

        .status-key-indicator.active {{
            background-color: var(--success-color);
            box-shadow: 0 0 10px var(--success-color);
        }}

        @keyframes pulse {{
            0% {{ transform: scale(0.95); opacity: 0.5; }}
            50% {{ transform: scale(1.1); opacity: 1; }}
            100% {{ transform: scale(0.95); opacity: 0.5; }}
        }}

        /* Dashboard Grid Layout */
        .dashboard-container {{
            max-width: 1400px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 1.5rem;
        }}

        /* Controls Block */
        .controls-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 1.5rem;
        }}

        @media (max-width: 900px) {{
            .controls-grid {{
                grid-template-columns: 1fr;
            }}
            body {{
                padding: 1rem;
            }}
        }}

        .card {{
            background: var(--surface-color);
            backdrop-filter: blur(12px);
            border: 1px solid var(--surface-border);
            border-radius: var(--card-radius);
            padding: 1.5rem;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.25);
            transition: var(--transition);
        }}

        .card:hover {{
            border-color: rgba(139, 92, 246, 0.25);
            box-shadow: 0 12px 40px rgba(139, 92, 246, 0.05);
        }}

        .card-title {{
            font-size: 1.2rem;
            font-weight: 600;
            margin-bottom: 1rem;
            letter-spacing: -0.02em;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }}

        .card-title svg {{
            width: 1.25rem;
            height: 1.25rem;
            fill: var(--primary-color);
        }}

        /* Forms Styling */
        .form-row {{
            display: flex;
            gap: 0.8rem;
            margin-bottom: 1rem;
            align-items: flex-end;
        }}

        .form-row:last-child {{
            margin-bottom: 0;
        }}

        .form-group {{
            display: flex;
            flex-direction: column;
            gap: 0.4rem;
            flex-grow: 1;
        }}

        label {{
            font-size: 0.8rem;
            font-weight: 500;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-muted);
        }}

        select, input[type="text"], input[type="password"] {{
            background: rgba(30, 41, 59, 0.4);
            border: 1px solid var(--surface-border);
            border-radius: 8px;
            color: var(--text-color);
            padding: 0.75rem 1rem;
            font-family: inherit;
            font-size: 0.95rem;
            outline: none;
            width: 100%;
            transition: var(--transition);
        }}

        select:focus, input[type="text"]:focus, input[type="password"]:focus {{
            border-color: var(--primary-color);
            box-shadow: 0 0 0 3px rgba(139, 92, 246, 0.2);
            background: rgba(30, 41, 59, 0.7);
        }}

        button {{
            background: var(--primary-gradient);
            border: none;
            border-radius: 8px;
            color: #fff;
            cursor: pointer;
            font-weight: 600;
            font-size: 0.95rem;
            padding: 0.75rem 1.5rem;
            transition: var(--transition);
            white-space: nowrap;
        }}

        button:hover {{
            opacity: 0.9;
            transform: translateY(-1px);
            box-shadow: 0 4px 15px rgba(139, 92, 246, 0.4);
        }}

        button:active {{
            transform: translateY(0);
        }}

        /* Panels Grid */
        .panels-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            grid-template-rows: auto auto;
            gap: 1.5rem;
        }}

        @media (max-width: 1024px) {{
            .panels-grid {{
                grid-template-columns: 1fr;
                grid-template-rows: auto;
            }}
        }}

        .panel-card {{
            min-height: 380px;
            max-height: 480px;
            display: flex;
            flex-direction: column;
        }}

        .panel-content {{
            flex-grow: 1;
            overflow-y: auto;
            padding-right: 0.5rem;
            margin-top: 0.5rem;
            font-size: 0.95rem;
        }}

        /* Scrollbars */
        .panel-content::-webkit-scrollbar {{
            width: 6px;
        }}

        .panel-content::-webkit-scrollbar-track {{
            background: rgba(0,0,0,0.1);
        }}

        .panel-content::-webkit-scrollbar-thumb {{
            background: rgba(255,255,255,0.1);
            border-radius: 10px;
        }}

        .panel-content::-webkit-scrollbar-thumb:hover {{
            background: rgba(255,255,255,0.25);
        }}

        /* Component Styling */
        .empty-state {{
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100%;
            color: var(--text-muted);
            text-align: center;
            font-size: 0.95rem;
            padding: 2rem;
            border: 1px dashed rgba(255,255,255,0.05);
            border-radius: 8px;
        }}

        .error-state {{
            color: var(--danger-color);
            padding: 1rem;
            border-radius: 8px;
            background: rgba(239, 68, 68, 0.1);
            border: 1px solid rgba(239, 68, 68, 0.2);
            font-size: 0.9rem;
        }}

        /* Speak styling */
        .speak-bubble {{
            display: flex;
            gap: 1rem;
            background: rgba(139, 92, 246, 0.08);
            border: 1px solid rgba(139, 92, 246, 0.15);
            border-radius: 12px;
            padding: 1.2rem;
            margin-bottom: 1rem;
            align-items: flex-start;
            animation: fadeIn 0.4s ease-out;
        }}

        .speak-avatar {{
            font-size: 1.5rem;
            background: var(--primary-gradient);
            width: 40px;
            height: 40px;
            display: flex;
            align-items: center;
            justify-content: center;
            border-radius: 50%;
            box-shadow: 0 4px 12px rgba(139, 92, 246, 0.3);
            flex-shrink: 0;
        }}

        .speak-text {{
            font-size: 1.05rem;
            line-height: 1.6;
            color: #f3f4f6;
            word-break: break-word;
        }}

        /* Memory styling */
        .memory-item {{
            display: flex;
            gap: 0.8rem;
            padding: 0.8rem 1rem;
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid rgba(255,255,255,0.03);
            border-radius: 8px;
            margin-bottom: 0.6rem;
            align-items: center;
            transition: var(--transition);
            animation: slideIn 0.3s ease-out;
        }}

        .memory-item:hover {{
            background: rgba(255, 255, 255, 0.04);
            transform: translateX(3px);
            border-color: rgba(255, 255, 255, 0.06);
        }}

        .memory-bullet {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--primary-gradient);
            flex-shrink: 0;
        }}

        .memory-content {{
            font-size: 0.95rem;
            color: #d1d5db;
        }}

        /* Working Memory styling */
        .wm-card {{
            background: rgba(15, 23, 42, 0.4);
            border: 1px solid rgba(255, 255, 255, 0.04);
            border-radius: 10px;
            padding: 1rem;
            margin-bottom: 1rem;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            animation: fadeIn 0.4s ease-out;
        }}

        .wm-line {{
            margin-bottom: 0.8rem;
            line-height: 1.5;
        }}

        .wm-line:last-child {{
            margin-bottom: 0;
        }}

        .badge {{
            display: inline-block;
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-right: 0.5rem;
            vertical-align: middle;
        }}

        .badge-user {{ background: rgba(59, 130, 246, 0.15); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.3); }}
        .badge-agent {{ background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }}
        .badge-thought {{ background: rgba(245, 158, 11, 0.15); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.3); }}
        .badge-action {{ background: rgba(139, 92, 246, 0.15); color: #a78bfa; border: 1px solid rgba(139, 92, 246, 0.3); }}
        .badge-consequence {{ background: rgba(236, 72, 153, 0.15); color: #f472b6; border: 1px solid rgba(236, 72, 153, 0.3); }}

        .wm-line pre {{
            font-family: 'JetBrains Mono', monospace;
            background: rgba(0, 0, 0, 0.3);
            padding: 0.6rem 0.8rem;
            border-radius: 6px;
            font-size: 0.85rem;
            margin-top: 0.4rem;
            overflow-x: auto;
            border: 1px solid rgba(255, 255, 255, 0.03);
            white-space: pre-wrap;
            color: #d1d5db;
        }}

        .wm-line code {{
            font-family: 'JetBrains Mono', monospace;
            background: rgba(139, 92, 246, 0.1);
            color: #c084fc;
            padding: 0.15rem 0.4rem;
            border-radius: 4px;
            font-size: 0.85rem;
        }}

        /* Stats styling */
        .stats-summary {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 1rem;
            margin-bottom: 1.5rem;
        }}

        .stat-box {{
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid rgba(255,255,255,0.03);
            padding: 1rem;
            border-radius: 8px;
            text-align: center;
            display: flex;
            flex-direction: column;
            gap: 0.2rem;
        }}

        .stat-num {{
            font-size: 1.8rem;
            font-weight: 700;
            color: var(--primary-color);
            background: var(--primary-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}

        .stat-label {{
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: var(--text-muted);
        }}

        .stats-bars {{
            display: flex;
            flex-direction: column;
            gap: 0.8rem;
        }}

        .stat-bar-row {{
            display: flex;
            flex-direction: column;
            gap: 0.3rem;
        }}

        .stat-bar-info {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.9rem;
        }}

        .stat-bar-name code {{
            font-family: 'JetBrains Mono', monospace;
            color: var(--text-color);
        }}

        .stat-bar-count {{
            font-weight: 600;
            color: var(--text-muted);
        }}

        .stat-bar-bg {{
            height: 6px;
            background: rgba(255, 255, 255, 0.05);
            border-radius: 10px;
            overflow: hidden;
            width: 100%;
        }}

        .stat-bar-fill {{
            height: 100%;
            background: var(--primary-gradient);
            border-radius: 10px;
            transition: width 0.6s cubic-bezier(0.4, 0, 0.2, 1);
        }}

        /* Animations */
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(6px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}

        @keyframes slideIn {{
            from {{ opacity: 0; transform: translateX(-6px); }}
            to {{ opacity: 1; transform: translateX(0); }}
        }}
    </style>
</head>
<body>
    <header>
        <div class="logo-section">
            <div class="logo-text">LIVING AI</div>
            <div class="subtitle">LangGraph + Gemini Autonomous Agent</div>
        </div>
        <div class="status-bar">
            <div class="status-pill">
                <div id="agent-status-indicator" class="status-indicator"></div>
                <span id="agent-status-text">Agent Status: Active</span>
            </div>
            <div class="status-pill">
                <span style="color: var(--text-muted)">Model:</span>
                <span id="header-model-badge" style="color: var(--primary-color); font-weight: 600;">{current_model_display}</span>
            </div>
            <div class="status-pill">
                <span style="color: var(--text-muted)">API Key:</span>
                <div id="key-status-dot" class="status-key-indicator {"active" if api_key_configured == "Configured" else ""}"></div>
                <span id="key-status-text" style="font-weight: 600;">{api_key_configured}</span>
            </div>
        </div>
    </header>

    <div class="dashboard-container">
        <!-- Configuration Card Grid -->
        <div class="controls-grid">
            <div class="card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M19.14,12.94c0.04-0.3,0.06-0.61,0.06-0.94c0-0.32-0.02-0.64-0.07-0.94l2.03-1.58c0.18-0.14,0.23-0.41,0.12-0.61 l-1.92-3.32c-0.12-0.22-0.37-0.29-0.59-0.22l-2.39,0.96c-0.5-0.38-1.03-0.7-1.62-0.94L14.4,2.81c-0.04-0.24-0.24-0.41-0.48-0.41 h-3.84c-0.24,0-0.43,0.17-0.47,0.41L9.25,5.35C8.66,5.59,8.13,5.92,7.63,6.29L5.24,5.33c-0.22-0.08-0.47,0-0.59,0.22L2.74,8.87 C2.62,9.08,2.66,9.34,2.86,9.48l2.03,1.58C4.84,11.36,4.8,11.69,4.8,12s0.04,0.64,0.07,0.94l-2.03,1.58 c-0.18,0.14-0.23,0.41-0.12,0.61l1.92,3.32c0.12,0.22,0.37,0.29,0.59,0.22l2.39-0.96c0.5,0.38,1.03,0.7,1.62,0.94l0.36,2.54 c0.05,0.24,0.24,0.41,0.48,0.41h3.84c0.24,0,0.44-0.17,0.47-0.41l0.36-2.54c0.59-0.24,1.13-0.56,1.62-0.94l2.39,0.96 c0.22,0.08,0.47,0,0.59-0.22l1.92-3.32c0.12-0.22,0.07-0.47-0.12-0.61L19.14,12.94z M12,15.6c-1.98,0-3.6-1.62-3.6-3.6 s1.62-3.6,3.6-3.6s3.6,1.62,3.6,3.6S13.98,15.6,12,15.6z"/></svg>
                    Settings & API Key
                </div>
                <form id="keyForm" style="margin-bottom: 1rem;" onsubmit="return setApiKey(event)">
                    <div class="form-row">
                        <div class="form-group">
                            <label for="apiKey">Gemini API Key</label>
                            <input type="password" name="apiKey" id="apiKey" placeholder="Paste your API key here..." required>
                        </div>
                        <button type="submit">Save Key</button>
                    </div>
                </form>
                <form method="post" action="/set_model">
                    <div class="form-row">
                        <div class="form-group">
                            <label for="model">Gemini Model Select</label>
                            <select name="model" id="model">
                                {get_model_options_html(selected_model)}
                            </select>
                        </div>
                        <button type="submit">Apply Model</button>
                    </div>
                </form>
            </div>

            <div class="card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M20,2H4C2.9,2,2,2.9,2,4v18l4-4h14c1.1,0,2-0.9,2-2V4C22,2.9,21.1,2,20,2z M20,16H5.2L4,17.2V4h16V16z M6,9h12v2H6V9z M6,5h12v2H6V5z M6,13h8v2H6V13z"/></svg>
                    Interact with Agent
                </div>
                <form id="questionForm" onsubmit="return askQuestion(event)">
                    <div class="form-row">
                        <div class="form-group">
                            <label for="question">Ask a question or issue commands</label>
                            <input type="text" name="question" id="question" placeholder="Ask agent to search, remember things, speak, etc..." required>
                        </div>
                        <button type="submit">Send Message</button>
                    </div>
                </form>
            </div>
        </div>

        <!-- 4 Dashboard Panels Grid -->
        <div class="panels-grid">
            <!-- Speaking Panel -->
            <div id="speak-card" class="card panel-card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M12,2A10,10,0,0,0,2,12a9.89,9.89,0,0,0,2.26,6.33l-2,2a1,1,0,0,0-.21,1.09A1,1,0,0,0,3,22h8a10,10,0,0,0,0-20Zm0,18H5.41l.71-.71a1,1,0,0,0,0-1.41A8,8,0,1,1,12,20Z"/></svg>
                    Speech Output
                </div>
                <div id="speak" class="panel-content">
                    <div class="empty-state">Loading speech...</div>
                </div>
            </div>

            <!-- Working Memory Panel -->
            <div id="wm-card" class="card panel-card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M19,3H5C3.9,3,3,3.9,3,5v14c0,1.1,0.9,2,2,2h14c1.1,0,2-0.9,2-2V5C21,3.9,20.1,3,19,3z M19,19H5V5h14V19z M7,10h2v7H7V10z M11,7h2v10h-2V7z M15,13h2v4h-2V13z"/></svg>
                    Short-Term Working Memory
                </div>
                <div id="wm" class="panel-content">
                    <div class="empty-state">Loading working memory...</div>
                </div>
            </div>

            <!-- Long-Term Memory Panel -->
            <div id="memory-card" class="card panel-card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/></svg>
                    Long-Term Memory Storage
                </div>
                <div id="memory" class="panel-content">
                    <div class="empty-state">Loading memories...</div>
                </div>
            </div>

            <!-- Performance Metrics Panel -->
            <div id="stats-card" class="card panel-card">
                <div class="card-title">
                    <svg viewBox="0 0 24 24"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-2 10h-4v4h-2v-4H7v-2h4V7h2v4h4v2z"/></svg>
                    Tool Execution Statistics
                </div>
                <div id="stats" class="panel-content">
                    <div class="empty-state">Loading metrics...</div>
                </div>
            </div>
        </div>
    </div>

    <script>
        // Setup Websocket connection
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const ws = new WebSocket(protocol + "//" + window.location.host + "/ws");
        
        ws.onmessage = function(event) {{
            const data = JSON.parse(event.data);
            
            // Render specific panel HTML values
            if (data.memory !== undefined) document.getElementById("memory").innerHTML = data.memory;
            if (data.speak !== undefined) document.getElementById("speak").innerHTML = data.speak;
            if (data.wm !== undefined) document.getElementById("wm").innerHTML = data.wm;
            if (data.stats !== undefined) document.getElementById("stats").innerHTML = data.stats;
            
            // Render state configurations
            if (data.current_model !== undefined) {{
                document.getElementById("header-model-badge").innerText = data.current_model;
            }}
            if (data.api_key_status !== undefined) {{
                const dot = document.getElementById("key-status-dot");
                const label = document.getElementById("key-status-text");
                label.innerText = data.api_key_status;
                if (data.api_key_status === "Configured") {{
                    dot.classList.add("active");
                }} else {{
                    dot.classList.remove("active");
                }}
            }}
            
            if (data.cooldown_seconds !== undefined && data.cooldown_seconds > 0) {{
                document.getElementById("agent-status-text").innerText = "Agent Status: Cooldown (" + data.cooldown_seconds + "s)";
                document.getElementById("agent-status-indicator").style.backgroundColor = "var(--danger-color)";
                document.getElementById("agent-status-indicator").style.boxShadow = "0 0 10px var(--danger-color)";
            }} else {{
                document.getElementById("agent-status-text").innerText = "Agent Status: Active";
                document.getElementById("agent-status-indicator").style.backgroundColor = "var(--success-color)";
                document.getElementById("agent-status-indicator").style.boxShadow = "0 0 10px var(--success-color)";
            }}
        }};
        
        ws.onopen = function() {{
            setInterval(() => ws.send("ping"), 5000);
        }};
        
        ws.onclose = function() {{
            console.log("WebSocket connection closed. Reconnecting in 3 seconds...");
            setTimeout(() => {{
                window.location.reload();
            }}, 3000);
        }};

        function setApiKey(event) {{
            event.preventDefault();
            const apiKey = document.getElementById('apiKey').value;
            
            fetch('/set_api_key', {{
                method: 'POST',
                headers: {{
                    'Content-Type': 'application/x-www-form-urlencoded',
                }},
                body: 'api_key=' + encodeURIComponent(apiKey)
            }})
            .then(response => response.json())
            .then(data => {{
                if (data.status === "ok") {{
                    document.getElementById('apiKey').value = '';
                    const dot = document.getElementById("key-status-dot");
                    const label = document.getElementById("key-status-text");
                    dot.classList.add("active");
                    label.innerText = "Configured";
                    alert("API Key updated and stored successfully!");
                }}
            }})
            .catch(error => {{
                console.error('Error setting API key:', error);
                alert("Failed to update API key.");
            }});
            
            return false;
        }}
        
        function askQuestion(event) {{
            event.preventDefault();
            const question = document.getElementById('question').value;
            
            fetch('/ask_question', {{
                method: 'POST',
                headers: {{
                    'Content-Type': 'application/x-www-form-urlencoded',
                }},
                body: 'question=' + encodeURIComponent(question)
            }})
            .then(response => {{
                if (response.ok) {{
                    document.getElementById('question').value = '';
                }}
            }})
            .catch(error => console.error('Error asking question:', error));
            
            return false;
        }}
    </script>
</body>
</html>
"""

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
