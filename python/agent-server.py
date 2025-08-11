import os
import requests
import json
import re
import subprocess
from sseclient import SSEClient
from requests import Response
from flask import Flask, request, jsonify

def parse_events(response: Response):
    """Takes a list of SSE events and puts them in an arry of events."""
    client = SSEClient(response)    
    events = []

    for event in client.events():
        try:
            parsed_data = json.loads(event.data)
        except json.JSONDecodeError:
            parsed_data = {"raw": event.data}

        combined = {
            "event": event.event,
            "data": parsed_data
        }

        events.append(combined)

    if not events:
        raise ValueError("Could not collect events")
    return events

def extract_context(events):      
    try:
        for event in events:
            if event["data"]["type"] == "ToolCallExecutionEvent":
                return event["data"]["content"][0]["content"]
    except Exception as e:
        print(f"Error extracting context from the list of SSE events: {e}")
    return None
        
def extract_response(events):        
    try:
        for event in events:
            if event["event"].strip() == "task_result":
                return event["data"]["task_result"]["messages"][-1]["content"]
    except Exception as e:
        print(f"Error extracting response from the list of SSE events: {e}")
    return None
        
def get_kagent_external_ip():
    try:
        # Use the environment's KUBECONFIG if defined from the Github secret
        # kubeconfig = os.environ.get("KUBECONFIG", "~/.kube/config")
        kubeconfig = os.environ.get("KUBECONFIG", os.path.expanduser("~/.kube/config"))
        output = subprocess.check_output([
            "kubectl", "--kubeconfig", kubeconfig,
            "get", "svc", "kagent",
            "-n", "kagent", "-o", "json"
        ], text=True)
        svc = json.loads(output)
        return svc["status"]["loadBalancer"]["ingress"][0]["ip"]
    except Exception as e:
        return f"Error: {e}"
    
def start_https_session(base_url):
    url = f"{base_url}/agents/agents/kagent/portal-agent/chat"
    headers = {
        "Content-Type": "text/plain;charset=UTF-8",
        "Next-Action": "40a817a057eeea0c8f32a12c7a123affc32dd90144  ",
        "Next-Router-State-Tree": "%5B%22%22%2C%7B%22children%22%3A%5B%22agents%22%2C%7B%22children%22%3A%5B%5B%22namespace%22%2C%22kagent%22%2C%22d%22%5D%2C%7B%22children%22%3A%5B%5B%22name%22%2C%22portal-agent%22%2C%22d%22%5D%2C%7B%22children%22%3A%5B%22chat%22%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2C%22%2Fagents%2Fkagent%2Fportal-agent%2Fchat%22%2C%22refresh%22%5D%7D%2Cnull%2Cnull%2Ctrue%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%2Ctrue%5D",
    }
    data = '[{"user_id":"admin@kagent.dev","agent_ref":"kagent/portal-agent","name":"test"}]'

    try:
        response = requests.post(url, headers=headers, data=data)
    except Exception as e:
        print(f'Error: {e}')
    
    try:
        # Find the session ID from the response text when opening a new session
        json_match = re.search(r'1:(\{.*\})', response.text)
        session_data = json.loads(json_match.group(1))
        session_id = session_data['data']['id']
    except Exception:
        raise RuntimeError("Session ID not found.")
    
    return session_id

def curl_agent(base_url, session_id, question): 
    """Make a question to the agent based on the session_id just opened."""
    url = f"{base_url}/stream/{session_id}"

    # Path to the Google Cloud credentials file
    gcloud_credentials_path = os.path.expanduser("~/.config/gcloud/application_default_credentials.json")
    with open(gcloud_credentials_path, "r") as f:
        gcloud_credentials = json.load(f)

    # Load custom prompt
    prompt_path = os.path.expanduser("~/krateo/agents/portal-agent/prompts/portal-agent-prompt.md")
    prompt = ""
    with open(prompt_path, "r",     encoding="utf-8") as file:
        prompt = file.read()

    team_config = {
        "provider": "autogen_agentchat.teams.RoundRobinGroupChat",
        "component_type": "team",
        "version": 1,
        "component_version": 0,
        "description": "portal agnet",
        "label": "kagent/portal-agent",
        "config": {
            "participants": [
                {
                    "component_type": "agent",
                    "component_version": 0,
                    "config": {
                        "description": "portal agnet",
                        "model_client": {
                            "component_type": "model",
                            "component_version": 0,
                            "config": {
                                "credentials": gcloud_credentials,
                                "location": "us-central1",
                                "max_output_tokens": 20000,
                                "model": "gemini-2.5-pro",
                                "project": "krateo-autopilot"
                            },
                            "description": "",
                            "label": "",
                            "provider": "kagent.models.vertexai.GeminiVertexAIChatCompletionClient",
                            "version": 1
                        },
                        "model_client_stream": True,
                        "model_context": {
                            "component_type": "chat_completion_context",
                            "component_version": 0,
                            "config": {},
                            "description": "An unbounded chat completion context that keeps a view of the all the messages.",
                            "label": "UnboundedChatCompletionContext",
                            "provider": "autogen_core.model_context.UnboundedChatCompletionContext",
                            "version": 1
                        },
                        "name": "kagent__NS__portal_agent",
                        "reflect_on_tool_use": False,
                        "system_message": prompt,
                        # "system_message": "no system message",
                        "tool_call_summary_format": "\nTool: \n{tool_name}\n\nArguments:\n\n{arguments}\n\nResult: \n{result}\n",
                        "tools": []
                    },
                    "description": "portal agnet",
                    "label": "",
                    "provider": "autogen_agentchat.agents.AssistantAgent",
                    "version": 1
                }
            ],
            "termination_condition": {
                "component_type": "termination",
                "component_version": 0,
                "config": {
                    "source": "kagent__NS__portal_agent"
                },
                "description": "",
                "label": "",
                "provider": "kagent.conditions.FinalTextMessageTermination",
                "version": 1
            }
        }
    }

    response = requests.post(
        url,
        headers={
            "Content-Type": "text/plain",
        },
        data=json.dumps({
            "task": question,
            "team_config": team_config
        })
    )
    
    return response

def answer(question: str) -> str:
    print("Starting query to the agent...")
    
    try:
        # base_url = "http://" + get_kagent_external_ip()
        # base_url = "http://9.235.10.101" 
        base_url = "http://localhost:8001" 
        session_id = start_https_session(base_url)
        
        # Make a curl request to the agent we opened the session with
        response = curl_agent(base_url, session_id, question)
        events = parse_events(response)
        
        # context = extract_context(events)
        answer = extract_response(events)
        
        return answer
    except Exception as e:
        print(f"Error processing question '{question}': {e}")
        return f"ERROR: {e}"
    

app = Flask(__name__)

@app.route("/answer", methods=["POST"])
def flask_answer():
    data = request.json
    question = data.get("question", "")

    try:
        response = answer(question)
    except Exception as e:
        print(f"Error processing question '{question}': {e}")
        return jsonify(error=str(e)
    )   
    
    return jsonify(answer=response)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050)