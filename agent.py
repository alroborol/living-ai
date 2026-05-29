import os
import random
import re
import json
import requests
import time
from bs4 import BeautifulSoup
from googlesearch import search
from dotenv import load_dotenv
from typing import TypedDict, List, Dict, Any, Optional, Sequence

# LangChain and LangGraph imports
from langchain_core.messages import BaseMessage, SystemMessage, HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

# Load environment variables
load_dotenv()

# Predefined Google Gemini models
GOOGLE_MODELS = [
    "gemini-2.0-flash",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-1.5-flash",
    "gemini-1.5-pro"
]

# State globals
current_model_name = "gemini-2.0-flash"
gemini_api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

memory_storage = []
working_memory_storage = []
skipped_rounds = 0
tool_call_stats = {}
no_tool_call_rounds = 0

# Speak output tracker
last_speak_output = ""

# API key rate limit cooldown and idle throttling globals
rate_limit_cooldown_until = 0.0
last_run_time = 0.0
IDLE_INTERVAL = 30.0  # seconds to wait between agent thoughts when idle

# Compatibility layers for model selection
def list_ollama_models():
    return GOOGLE_MODELS

def set_ollama_model(model_name):
    global current_model_name
    current_model_name = model_name
    print(f"Model changed to: {current_model_name}")
    return current_model_name

def set_gemini_api_key(api_key):
    global gemini_api_key
    gemini_api_key = api_key
    # Also save to environment to ensure standard lookups work
    os.environ["GEMINI_API_KEY"] = api_key
    print("Gemini API key updated dynamically.")

def get_gemini_api_key():
    global gemini_api_key
    return gemini_api_key

# Tool Statistics Helpers
def reset_tool_stats():
    global tool_call_stats, no_tool_call_rounds
    tool_call_stats = {}
    no_tool_call_rounds = 0

def get_tool_stats():
    global tool_call_stats
    return tool_call_stats.copy()

def get_no_tool_rounds():
    global no_tool_call_rounds
    return no_tool_call_rounds

# Standalone LLM Query (replacement for query_gemma2)
def query_gemma2(text):
    global current_model_name, gemini_api_key
    if not gemini_api_key:
        return "API Key not configured. Please set the Gemini API Key in the UI or in .env."
    try:
        llm = ChatGoogleGenerativeAI(
            model=current_model_name,
            google_api_key=gemini_api_key,
            temperature=0.0
        )
        response = llm.invoke(text)
        return response.content
    except Exception as e:
        return f"Error querying Gemini: {str(e)}"

# Long-term Memory helper
def print_memory():
    global memory_storage
    print(f'''=========Memory=========\n{memory_storage}\n======================''')
    return memory_storage

def store_memory_directly(text):
    global memory_storage
    memory_storage.append(text)
    print_memory()

def store_memory_summarized(text):
    global memory_storage
    result = query_gemma2(f"Summarize the logs of an AI assistant. Don't call any tool. Keep the key points only. Don't add anything by yourself: {text}")
    print(f'Saving memory: {result}')
    memory_storage.append(result)
    print_memory()

def get_working_memory():
    global working_memory_storage
    return '\n\n--------------------\n'.join(working_memory_storage)

# Speak Helpers
def speak_output_fn(text, filename='output.txt'):
    global last_speak_output
    print(f'''\n=========Speaking=========\n{text}\n======================''')
    last_speak_output = text
    try:
        with open(filename, 'w') as file:
            file.write(f"{text}\n")
    except Exception as e:
        print(f"Error writing speak output: {e}")
    return "Waiting for user's response"

def print_speak(filename='output.txt'):
    try:
        with open(filename, "r") as f:
            content = f.read()
        return content
    except FileNotFoundError:
        return last_speak_output

# Define tools using LangChain @tool
@tool
def speak(text: str) -> str:
    """Speak to the user. Use this to reply to user questions, express thoughts, or give status updates."""
    return speak_output_fn(text)

@tool
def store_memory(text: str) -> str:
    """Store important facts or info in long-term memory. Use this to remember things for future turns."""
    global memory_storage
    memory_storage.append(text)
    print(f"Saved memory: {text}")
    # Consolidate if memory exceeds 20 items
    if len(memory_storage) > 20:
        consolidate_memories()
    return f"Stored memory: {text}"

@tool
def get_memory() -> str:
    """Recall and reflect on random past memories. Pulls 5 random items from memory storage for inspection."""
    global memory_storage
    MEMORY_COUNT = 5
    if not memory_storage:
        return "No memories stored in long-term memory yet."
    
    count = min(len(memory_storage), MEMORY_COUNT)
    random_strings = random.sample(memory_storage, count)
    for item in random_strings:
        try:
            memory_storage.remove(item)
        except ValueError:
            pass
            
    merged_string = '\n'.join(random_strings)
    return f"Retrieved memories:\n{merged_string}\n\nThink about these memories and formulate a response or follow-up action."

@tool
def get_info_from_internet(query: str) -> str:
    """Search Google to fetch info from the internet. Use this to search web pages, look up facts, or get live data."""
    try:
        info = ''
        results = list(search(query, num_results=1, unique=True))
        if not results:
            return "No search results found."
        
        result_url = results[0]
        print(f"Searching: {query} -> {result_url}")
        response = requests.get(result_url, timeout=5)
        soup = BeautifulSoup(response.text, 'html.parser')
        text = soup.get_text()
        text = re.sub(r'\s+', ' ', text).strip()
        return text[:200] if text else "No text content found on the page."
    except Exception as e:
        return f"Error searching internet: {str(e)}"

@tool
def do_nothing() -> str:
    """Do nothing and rest for this round."""
    global skipped_rounds
    skipped_rounds += 1
    print(f"Doing nothing. Skipped rounds: {skipped_rounds}")
    return "Did nothing."

# Memory Consolidation helper
def consolidate_memories():
    global memory_storage, current_model_name, gemini_api_key
    if not gemini_api_key:
        print("API Key not configured, skipping memory consolidation.")
        return
    try:
        llm = ChatGoogleGenerativeAI(
            model=current_model_name,
            google_api_key=gemini_api_key,
            temperature=0.2
        )
        memories_text = "\n".join(memory_storage)
        prompt = f"Summarize the following memories of an AI assistant. Keep only the key points and facts. Do not make up anything. Keep it very concise:\n\n{memories_text}"
        response = llm.invoke(prompt)
        summary = response.content.strip()
        print(f"Consolidated memory summary: {summary}")
        memory_storage.clear()
        memory_storage.append(summary)
    except Exception as e:
        print(f"Error during memory consolidation: {e}")

# Define LangGraph state
class AgentState(TypedDict):
    messages: List[BaseMessage]
    working_memory: List[str]
    long_term_memory: List[str]
    skipped_rounds: int
    tool_stats: Dict[str, int]
    no_tool_rounds: int
    current_input: str
    speak_output: str

# Define nodes for the LangGraph state machine
def call_model(state: AgentState):
    global current_model_name, gemini_api_key
    
    if not gemini_api_key:
        # Gracefully handle missing API key by speaking a warning message
        warning_msg = "Google Gemini API key is missing. Please set GEMINI_API_KEY in .env or update it via the Web Dashboard."
        speak_output_fn(warning_msg)
        # Create a dummy response to return
        ai_msg = AIMessage(content=warning_msg)
        return {"messages": [ai_msg]}

    system_prompt = '''You are an autonomous AI agent with a dual memory system:
1. Working Memory: A short-term log of the last 5 interactions to keep track of the immediate context.
2. Long-term Memory: A repository of important facts and past summaries.

You can speak to the user, remember facts, search the web, reflect on memories, or rest.
If you decide to call a function/tool, call it. You can let your thoughts fly and skip calling functions sometimes.
If you do not need to call any function, return a normal assistant reply (plain text) to express your thoughts.

Available tools:
- speak: call to talk to the user.
- store_memory: call to save important information to long-term memory.
- get_memory: call to think about recent memories.
- get_info_from_internet: call to perform a Google search.
- do_nothing: call to rest and do nothing.

You must call speak tool to reply to user if there is a message that requires a reply. Take the past actions into consideration.
PAST ACTION (working memory) stores the recent items in chronological order.'''

    wm_context = "\n".join(state.get("working_memory", []))
    full_prompt = f"{system_prompt}\n\nPAST ACTION (WORKING MEMORY):\n{wm_context}\n"
    
    current_input = state.get("current_input", "")
    skipped_rounds = state.get("skipped_rounds", 0)
    
    if current_input:
        user_query = f"User input: {current_input}"
    else:
        if skipped_rounds < 2:
            user_query = "User didn't say anything. You can do whatever you want."
        else:
            user_query = "User didn't say anything. You have been doing nothing for some time. You feel bored. You need to choose what to do."
            
    messages = [
        SystemMessage(content=full_prompt),
        HumanMessage(content=user_query)
    ]
    
    try:
        llm = ChatGoogleGenerativeAI(
            model=current_model_name,
            google_api_key=gemini_api_key,
            temperature=0.6
        )
        llm_with_tools = llm.bind_tools([speak, store_memory, get_memory, get_info_from_internet, do_nothing])
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}
    except Exception as e:
        error_str = str(e)
        if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
            global rate_limit_cooldown_until
            rate_limit_cooldown_until = time.time() + 60.0
            error_msg = "Gemini API rate limit exceeded. Pausing agent activities for 60 seconds. Please check your plan or try again later."
        else:
            error_msg = f"Error calling Gemini: {error_str}"
            
        speak_output_fn(error_msg)
        return {"messages": [AIMessage(content=error_msg)]}

def post_process_node(state: AgentState):
    global working_memory_storage, tool_call_stats, no_tool_call_rounds, skipped_rounds
    
    messages = state["messages"]
    ai_message = None
    tool_messages = []
    
    # Extract the AI message and any tool messages from the turn
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and ai_message is None:
            ai_message = msg
        elif isinstance(msg, ToolMessage):
            tool_messages.append(msg)
            
    working_memory_item = ""
    current_input = state.get("current_input", "").strip()
    
    new_tool_stats = dict(state.get("tool_stats", {}))
    new_no_tool_rounds = state.get("no_tool_rounds", 0)
    new_skipped_rounds = state.get("skipped_rounds", 0)
    
    if ai_message and ai_message.tool_calls:
        # Process tool calls
        consequence_parts = []
        for tc in ai_message.tool_calls:
            name = tc["name"]
            args = tc["args"]
            
            tool_result = ""
            for tm in tool_messages:
                if tm.tool_call_id == tc["id"]:
                    tool_result = tm.content
                    break
                    
            new_tool_stats[name] = new_tool_stats.get(name, 0) + 1
            consequence_parts.append(f"ACTION: {name}({args})\nCONSEQUENCE: {tool_result}")
            
            if name == "do_nothing":
                # Increment skipped_rounds (global do_nothing already handles this, but we update state as well)
                new_skipped_rounds = skipped_rounds
                
        if current_input:
            working_memory_item += f"USER INPUT:{current_input}\n"
        working_memory_item += "\n".join(consequence_parts)
    else:
        # No tool called
        new_no_tool_rounds += 1
        content = ai_message.content if ai_message else ""
        
        if current_input:
            working_memory_item = f"USER INPUT:{current_input}\nYOUR REPLY:{content}"
        else:
            working_memory_item = f"YOUR THOUGHT:{content}"
            
    new_wm = list(state.get("working_memory", []))
    new_wm.append(working_memory_item)
    if len(new_wm) > 5:
        new_wm.pop(0)
        
    # Synchronize back to global variables
    working_memory_storage = new_wm
    tool_call_stats = new_tool_stats
    no_tool_call_rounds = new_no_tool_rounds
    
    return {
        "working_memory": new_wm,
        "tool_stats": new_tool_stats,
        "no_tool_rounds": new_no_tool_rounds,
        "skipped_rounds": skipped_rounds
    }

# Build LangGraph State Graph
workflow = StateGraph(AgentState)

# Add nodes
workflow.add_node("agent", call_model)
workflow.add_node("tools", ToolNode([speak, store_memory, get_memory, get_info_from_internet, do_nothing]))
workflow.add_node("post_process", post_process_node)

# Routing edges
def route_agent(state: AgentState):
    messages = state["messages"]
    last_message = messages[-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        return "tools"
    return "post_process"

workflow.set_entry_point("agent")
workflow.add_conditional_edges("agent", route_agent)
workflow.add_edge("tools", "post_process")
workflow.add_edge("post_process", END)

# Compile LangGraph app
app_graph = workflow.compile()

# Main processing loop
def read_and_delete():
    global skipped_rounds, working_memory_storage, memory_storage, tool_call_stats, no_tool_call_rounds
    global rate_limit_cooldown_until, last_run_time, IDLE_INTERVAL
    
    current_time = time.time()
    if current_time < rate_limit_cooldown_until:
        return
        
    # Read input question
    try:
        with open('questions.txt', 'r') as file:
            text = file.read().strip()
    except FileNotFoundError:
        text = ""
        
    # Throttling idle thought rounds
    if not text:
        if current_time - last_run_time < IDLE_INTERVAL:
            return
            
    # Process the active round
    last_run_time = current_time
    
    # Set query and manage skipped rounds
    if text:
        print(f'Read Question: {text}')
        # Clear questions.txt
        with open('questions.txt', 'w') as file:
            file.truncate()
    elif skipped_rounds < 2:
        print(f'Skipping... Skipped rounds: {skipped_rounds}')
    else:
        print(f'Forced to do something. Skipped rounds: {skipped_rounds}')
        skipped_rounds = 0

    # Build initial LangGraph State
    initial_state = {
        "messages": [],
        "working_memory": list(working_memory_storage),
        "long_term_memory": list(memory_storage),
        "skipped_rounds": skipped_rounds,
        "tool_stats": dict(tool_call_stats),
        "no_tool_rounds": no_tool_call_rounds,
        "current_input": text,
        "speak_output": last_speak_output
    }
    
    # Run the graph
    try:
        output_state = app_graph.invoke(initial_state)
        
        # Synchronize globals with the updated graph state
        working_memory_storage = output_state.get("working_memory", working_memory_storage)
        memory_storage = output_state.get("long_term_memory", memory_storage)
        skipped_rounds = output_state.get("skipped_rounds", skipped_rounds)
        tool_call_stats = output_state.get("tool_stats", tool_call_stats)
        no_tool_call_rounds = output_state.get("no_tool_rounds", no_tool_call_rounds)
    except Exception as e:
        print(f"Error running LangGraph graph: {e}")

if __name__ == "__main__":
    while True:
        import time
        read_and_delete()
        time.sleep(1)
