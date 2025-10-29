# Living AI - Interactive Agent System

An autonomous AI agent system with memory, web search capabilities, and a real-time web interface. The agent can interact with users, maintain both short-term and long-term memory, and perform various tasks independently.

## Features

- 🤖 **Autonomous AI Agent**: Powered by Ollama models (Mistral, Gemma2, Granite3.1, etc.)
- 🧠 **Dual Memory System**: 
  - Working memory for recent interactions (last 5 items)
  - Long-term memory storage with intelligent summarization
- 🔍 **Web Search**: Google search integration for gathering information
- 💬 **Real-time Web UI**: FastAPI-based dashboard with WebSocket updates
- 📊 **Tool Usage Statistics**: Track which tools the agent uses most
- 🔄 **Model Switching**: Switch between different Ollama models on the fly
- 🎯 **Function Calling**: Agent can call various tools to accomplish tasks

## Architecture

### Core Components

1. **agent.py** - Main agent logic with:
   - Memory management (working memory & long-term storage)
   - Function calling system
   - Tool execution (speak, search, memory operations)
   - Integration with Ollama LLM models

2. **app.py** - FastAPI web application featuring:
   - Real-time WebSocket dashboard
   - Model selection interface
   - Question input system
   - Live monitoring of agent state

3. **st.py** - Streamlit demo interface (alternative UI)

## Installation

### Prerequisites

- Python 3.8+
- [Ollama](https://ollama.ai/) installed and running
- At least one Ollama model pulled (e.g., `ollama pull mistral-nemo`)

### Setup

1. Clone the repository:
```bash
git clone <repository-url>
cd living-ai
```

2. Install dependencies:
```bash
pip install fastapi uvicorn ollama beautifulsoup4 googlesearch-python requests streamlit
```

3. Ensure Ollama is running:
```bash
ollama serve
```

4. Pull required models:
```bash
ollama pull mistral-nemo
ollama pull gemma2:2b
```

## Usage

### Web Interface (Recommended)

Start the FastAPI web application:

```bash
python app.py
```

Then open your browser to: `http://localhost:8000`

The web interface provides:
- **Model Selection**: Choose which Ollama model to use
- **Question Input**: Ask the agent questions
- **Real-time Panels**:
  - Memory: View long-term memory storage
  - Speaking: See agent's responses
  - Working Memory: Recent interactions and thoughts
  - Stats: Tool usage statistics

### Command Line

Run the agent in standalone mode:

```bash
python agent.py
```

The agent will continuously:
1. Check `questions.txt` for user input
2. Process questions or think independently
3. Write responses to `output.txt`

### Streamlit Demo

For a simpler demo interface:

```bash
streamlit run st.py
```

## Agent Capabilities

### Available Tools

1. **speak(text)**: Communicate with the user
2. **store_memory(text)**: Save important information to long-term memory
3. **get_memory()**: Retrieve and reflect on random memory items
4. **get_info_from_internet(query)**: Search Google for information
5. **do_nothing()**: Idle when there's nothing to do

### Memory System

**Working Memory (Short-term)**:
- Stores last 5 interactions
- Includes user inputs, agent thoughts, and action results
- Used for context in decision-making

**Long-term Memory**:
- Unlimited storage with automatic summarization
- Randomly sampled for reflection
- Prevents memory overflow

### Autonomous Behavior

When no user input is provided, the agent can:
- Reflect on past memories
- Take initiative based on previous context
- Engage in self-directed activities
- Avoid excessive idle time (forced action after 2 idle rounds)

## Configuration

### Default Model

Edit `agent.py` to change the default model:

```python
LLM_MODEL_NAME = 'mistral-nemo'  # or any other Ollama model
```

### Model Parameters

Adjust in `agent.py`:

```python
options = ollama.Options(
    temperature=0.6,  # Creativity level (0.0 - 1.0)
    top_p=0.9,        # Nucleus sampling
    num_thread=21     # CPU threads
)
```

### Memory Limits

Modify in `agent.py`:

```python
WORKING_MEMORY_COUNT = 5  # Working memory items
MEMORY_COUNT = 5          # Items per memory consolidation
```

## File Structure

```
living-ai/
├── agent.py          # Core agent logic and tools
├── app.py            # FastAPI web application
├── st.py             # Streamlit demo interface
├── questions.txt     # User input file (auto-created)
├── output.txt        # Agent output file (auto-created)
└── README.md         # This file
```

## How It Works

1. **User Interaction**: Questions submitted via web UI or `questions.txt`
2. **Agent Processing**: 
   - Analyzes user input + working memory context
   - Uses LLM to generate response with function calls
   - Executes appropriate tools
3. **Memory Management**:
   - Stores interaction in working memory
   - Periodically consolidates into long-term memory
   - Randomly retrieves memories for reflection
4. **Output**: Responses displayed in UI or written to `output.txt`

## Example Interactions

**User**: "What's the weather like in Tokyo?"

**Agent**: 
1. Calls `get_info_from_internet("weather Tokyo")`
2. Processes search results
3. Calls `speak("Based on current information, Tokyo is...")`
4. Stores interaction in working memory

**User**: "Remember that I like coffee"

**Agent**:
1. Calls `store_memory("User likes coffee")`
2. Calls `speak("I'll remember that you like coffee!")`

## Troubleshooting

### Agent not responding
- Check if Ollama is running: `ollama list`
- Verify model is available: `ollama pull <model-name>`
- Check console for error messages

### WebSocket connection issues
- Ensure port 8000 is not in use
- Try restarting the application
- Check browser console for errors

### Memory errors
- Clear memory by restarting and selecting a new model
- Manually delete memory files if corrupted

## Development

### Adding New Tools

1. Define function in `agent.py`:
```python
def my_new_tool(param: str) -> str:
    # Your implementation
    return result
```

2. Add tool definition in `handle_task()`:
```python
{
    'type': 'function',
    'function': {
        'name': 'my_new_tool',
        'description': 'What this tool does',
        'parameters': {
            'type': 'object',
            'properties': {
                'param': {
                    'type': 'string',
                    'description': 'Parameter description',
                },
            },
            'required': ['param'],
        },
    },
}
```

## License

BSD-3

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## Acknowledgments

- Powered by [Ollama](https://ollama.ai/)
- Built with [FastAPI](https://fastapi.tiangolo.com/)
