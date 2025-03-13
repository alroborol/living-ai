import ollama
import json
import io, sys
import subprocess

LLM_MODEL_NAME = 'mistral-nemo'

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
    print(f'''=========Memory=========\n{memory_storage}i\n======================''')

def store_memory(text):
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


# Speak
def speak(text, filename='output.txt'):
    try:
        with open(filename, 'a') as file:
            file.write(text + '\n')
    except FileNotFoundError:
        with open(filename, 'w') as file:
            file.write(text + '\n')

skipped_rounds = 0
# Do nothing
def do_nothing():
    global skipped_rounds
    skipped_rounds += 1

# Search Google
def get_info_from_internet(query: str) -> str:
    import requests
    from bs4 import BeautifulSoup

    def fetch_content(url):
        try:
            response = requests.get(url)
            response.raise_for_status()
        except requests.exceptions.HTTPError as errh:
            return 'HTTP Error: ' + str(errh)
        except requests.exceptions.ConnectionError as errc:
            return 'Error Connecting: ' + str(errc)
        except requests.exceptions.Timeout as errt:
            return 'Timeout Error: ' + str(errt)
        except requests.exceptions.RequestException as err:
            return 'OOps: Something Else ' + str(err)

        soup = BeautifulSoup(response.text, 'html.parser')
        return soup.get_text()

    urls = ['https://www.google.com/search?q=' + query]
    content = fetch_content(urls[0])
    return content


# Wrapper function that processes the JSON and calls the specified function
def execute_function_call(json_input):
    # Extract function details from the JSON
    try:
        json_input = json_input['tool_calls']
    except KeyError:
        return
    for json_input_item in json_input:
        print(f'Executing: {json_input}')
        function_call = json_input_item.get('function')
        if not function_call:
            return "Invalid JSON format: 'function' key not found."
        
        function_name = function_call.get('name')
        arguments = function_call.get('arguments', {})

        # Check if the function exists in the current module and call it
        if function_name in globals():
            func = globals()[function_name]
            try:
                # Execute the function with the given arguments and return the result
                result = func(**arguments)
                return result
            except TypeError as e:
                return f"Error executing function '{function_name}': {str(e)}"
        else:
            return f"Function '{function_name}' is not defined."
    print(f'Execution ended')


def handle_task(message):
    options = ollama.Options(
        temperature=0.6,
        top_p=0.9,
        num_thread=21# Adjust based on your system's CPU capabilities
    )
    response = ollama.chat(
        model='mistral-nemo',
        messages=[{'role': 'user', 'content':
            message}],
    
    		# provide a weather checking tool to the model
        tools=[{
          'type': 'function',
          'function': {
            'name': 'speak',
            'description': 'Speak the given text. Share it to the user.',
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
            'description': 'Save current thought into memory',
            'parameters': {
              'type': 'object',
              'properties': {
                'text': {
                  'type': 'string',
                  'description': 'the python code to run',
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
      options = options,
    )
    return response

def read_and_delete():
    global skipped_rounds
    text = ''
    # Read the question from the file
    try:
        with open('questions.txt', 'r') as file:
            text = file.read().strip()
    except FileNotFoundError:
        print("File 'questions.txt' not found.")

    # Process the question
    if text:
        print(f'Read Question: {text}')
        query = f'''User said this to you: {text}. I can respond to it if I want.'''
        with open('questions.txt', 'w') as file:
            file.truncate() 
    elif skipped_rounds < 2:
        print(f'Skipping... Skipped rounds: {skipped_rounds}')
        query = f'''User didn't say anything. I can do whatever I want. I can also try to start a conversation.'''
    else:
        print(f'Forced to do something. Skipped rounds: {skipped_rounds}')
        skipped_rounds = 0
        query = f'''User didn't say anything. I have been doing nothing for some time.
        I feel bored. I must pick some random stuff to do instead of calling do_nothing. I can also try to start a conversation.'''
    result = handle_task(query)['message']
    print(result)
    execution_result = execute_function_call(result)
    store_memory(f'''{query}.\n{result}\n{execution_result}''')

while True:
    read_and_delete()
