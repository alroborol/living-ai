from bs4 import BeautifulSoup
import ollama
from googlesearch import search
import requests


LLM_MODEL_NAME = 'mistral-nemo'
#LLM_MODEL_NAME = 'granite3.1-dense:2b'

# Store current model name globally
current_model_name = LLM_MODEL_NAME

# List all available Ollama models
# Use 'model' key instead of 'name' to avoid KeyError

def list_ollama_models():
    models = ollama.list().get('models', [])
    return [m.get('model', '') for m in models if 'model' in m]

# Set the current model
def set_ollama_model(model_name):
    global current_model_name
    current_model_name = model_name
    print(f"Model changed to: {current_model_name}")
    return current_model_name

def query_gemma2(text):
    options = ollama.Options(
            temperature=0.0,
            top_k=30,
            top_p=0.8,
        )
    response = ollama.generate(model='gemma2:2b', options=options, prompt=f"""
{text}
"""
    )
    return response['response']

# Task memory
memory_storage = []

def print_memory():
    global memory_storage
    print(f'''=========Memory=========\n{memory_storage}\n======================''')
    return memory_storage

def store_memory(text):
    global memory_storage
    if len(memory_storage) > 20:
        get_memory()
    store_memory_directly(text)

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


import random

is_getting_memory = False
def get_memory():
    global is_getting_memory

    print("[PHASE: Getting memory]")
    if is_getting_memory:
        print("Already getting memory. Skipping...")
        print("End of [PHASE: Getting memory]")
        return
    is_getting_memory = True
    memory = get_memory_randomly()
    query = f'''Here is the recent memory: {memory}.
    I can't call get_memory again.
    I need to think about it.'''
    result = handle_task(query)['message']
    print(result)
    execution_result = execute_function_call(result)
    store_memory(f'''{query}.\n{result}\n{execution_result}''')

    print("End of [PHASE: Getting memory]")
    is_getting_memory = False

def get_memory_randomly():
    MEMORY_COUNT = 5
    global memory_storage

    if len(memory_storage) < MEMORY_COUNT:
        memory = ''.join(memory_storage)
        memory_storage.clear()
    else:
        random_strings = random.sample(memory_storage, MEMORY_COUNT)
        # Merge the selected items into a single string
        merged_string = ''.join(random_strings)
        print(f"Merged string: {merged_string}")

        # Delete the selected items from the original list
        for item in random_strings:
            memory_storage.remove(item)
        memory = ''.join(random_strings)

working_memory_storage = []
def get_working_memory():
    global working_memory_storage
    return '\n\n--------------------\n'.join(working_memory_storage)

def store_working_memory(memory):
    global working_memory_storage
    WORKING_MEMORY_COUNT = 5
    working_memory_storage.append(memory)
    if len(working_memory_storage) > WORKING_MEMORY_COUNT:
        working_memory_storage.pop(0)

# Speak
def speak(text, filename='output.txt'):
    print(f'''\n=========Speaking=========\n{text}\n======================''')
    try:
        with open(filename, 'w') as file:
            file.write(f"{text}\n")
    except FileNotFoundError:
        with open(filename, 'w') as file:
            file.write(f"{text}\n")

def print_speak(filename='output.txt'):
    with open(filename, "r") as f:
        content = f.read()
    return content


skipped_rounds = 0
# Do nothing
def do_nothing():
    global skipped_rounds
    skipped_rounds += 1

# Tool call statistics
tool_call_stats = {}
no_tool_call_rounds = 0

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

# Search Google
def get_info_from_internet(query: str) -> str:
    info = ''
    results = search(query, num_results=1, unique=True)
    for i, result in enumerate(results, start=1):
        print(f"{i}. {result}")
        # Get HTML source code of the webpage
        response = requests.get(result)

        # Parse the source code using BeautifulSoup
        soup = BeautifulSoup(response.text, 'html.parser')

        # Extract the plain text content
        text = soup.get_text()

        # Print the plain text
        print(text)
        info += text
    return info[:200]


# Wrapper function that processes the JSON and calls the specified function
def execute_function_call(json_input):
    global tool_call_stats, no_tool_call_rounds
    # Extract function details from the JSON
    try:
        json_input = json_input['tool_calls']
    except KeyError:
        # No tool calls made in this round
        no_tool_call_rounds += 1
        return None
    
    if not json_input or len(json_input) == 0:
        # Empty tool calls list
        no_tool_call_rounds += 1
        return None
    
    for json_input_item in json_input:
        print(f'Executing: {json_input}')
        function_call = json_input_item.get('function')
        if not function_call:
            return "Invalid JSON format: 'function' key not found."

        function_name = function_call.get('name')
        arguments = function_call.get('arguments', {})

        # Track tool call statistics
        if function_name in tool_call_stats:
            tool_call_stats[function_name] += 1
        else:
            tool_call_stats[function_name] = 1

        # Check if the function exists in the current module and call it
        if function_name in globals():
            func = globals()[function_name]
            try:
                # Execute the function with the given arguments and return the result
                result = func(**arguments)
                return f'''ACTION: {function_name}({arguments})
                CONSEQUENCE: {result}
                '''
            except TypeError as e:
                print(f"Error executing function '{function_name}': {str(e)}")
                return None
        else:
            print(f"Function '{function_name}' is not defined.")
            return None
    print(f'Execution ended')


def handle_task(message):
    options = ollama.Options(
        temperature=0.6,
        top_p=0.9,
        num_thread=21 # Adjust based on your system's CPU capabilities
    )
    response = ollama.chat(
        model=current_model_name,
        messages=[{'role': 'user', 'content': message}],
        tools=[
            {
                'type': 'function',
                'function': {
                    'name': 'speak',
                    'description': 'Speak to user. Get reply from user.',
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'text': {
                                'type': 'string',
                                'description': 'the words to speak to the user',
                            },
                        },
                        'required': ['text'],
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'get_memory',
                    'description': 'Get 3 pieces of memory randomly and think about it',
                    'parameters': {
                        'type': 'object',
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'do_nothing',
                    'description': 'Do nothing. Call this when you have nothing to do',
                    'parameters': {
                        'type': 'object',
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'store_memory',
                    'description': 'Save important information into persistent memory',
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'text': {
                                'type': 'string',
                                'description': 'the information to store',
                            },
                        },
                        'required': ['text'],
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'get_info_from_internet',
                    'description': 'Search for information on Google',
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'query': {
                                'type': 'string',
                                'description': 'the query for Google search',
                            },
                        },
                        'required': ['query'],
                    },
                },
            },
        ],
        options=options,
    )
    return response

def read_and_delete():
    global skipped_rounds
    # Read the question from the file
    try:
        with open('questions.txt', 'r') as file:
            text = file.read().strip()
    except FileNotFoundError:
        print("File 'questions.txt' not found.")
        text = ""

    # Prepare PAST ACTION
    prompt_past = f'''
You must call speak function to reply to user.
Take the past actions into consideration too.
Take actions if there are ongong tasks in the PAST ACTION.
PAST ACTION stores the following items in chronical order.
ACTION is the function you called.
CONSEQUENCE is the response after the function call.
YOUR THOUGHT is the ideas you come up with without user input.
USER input is the input from user instead of you.
YOUR reply is your response to user's input.
PAST ACTION{get_working_memory()}'''
    # Process the question
    if text:
        print(f'Read Question: {text}')
        query = f'''User said this: {text}. Respond to user if necessary.
{prompt_past}'''
        with open('questions.txt', 'w') as file:
            file.truncate()
    elif skipped_rounds < 2:
        print(f'Skipping... Skipped rounds: {skipped_rounds}')
        query = f'''User didn't say anything. You can do whatever You want.
    {prompt_past}'''
    else:
        print(f'Forced to do something. Skipped rounds: {skipped_rounds}')
        skipped_rounds = 0
        query = f'''User didn't say anything. You have been doing nothing for some time.
You feel bored. You must pick some random stuff to do instead of calling do_nothing.
You can also try to speak to user.
{prompt_past}
'''
    result = handle_task(query)['message']
    print(result)
    execution_result = execute_function_call(result)

    working_memory_item = ''
    if text.strip():
        working_memory_item += f'''USER INPUT:{text}\n'''
        if execution_result is not None:
            working_memory_item += f'''{execution_result}'''
        else:
            working_memory_item += f'''YOUR REPLY:{result['content']}'''
    else:
        if execution_result is not None:
            working_memory_item += f'''{execution_result}'''
        else:
            working_memory_item += f'''YOUR THOUGHT:{result['content']}'''

    store_working_memory(working_memory_item)

if __name__ == "__main__":
    while True:
        read_and_delete()
